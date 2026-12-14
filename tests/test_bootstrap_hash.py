"""Exercise Omnis SHA-256 and the OBC1 envelope independently of the host hash provider."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import shutil
import subprocess
import tempfile
from time import perf_counter

from source_fixture import pin
from test_files import ROOT


SOURCE = ROOT/"src/bootstrap/파일지문.omni"
LAST = ROOT/"output/file-order-0.23"
MAGIC = b"OBC1\r\n\x1a\n"
ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
TWO_BLOCK = b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"


def call(*args, code=0):
    p=subprocess.run(args,capture_output=True,timeout=90)
    assert p.returncode==code,(args,p.returncode,p.stdout[-400:],p.stderr[-400:])
    return p


def write(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")


def inspect(exe, program, entry, *files):
    flags=[arg for f in files for arg in ("--read-file",f)]
    root=json.loads(call(exe,"result-tree",program,*([entry if entry=="main" else "SHA256::"+entry] if entry else []),*flags).stdout)["root"]
    assert root["tag"]=="ok",root
    inner=root["payload"]
    if inner["tag"]=="err":
        return inner["payload"]
    a=inner["payload"]
    assert inner["tag"]=="ok" and a["type"]=="array<integer,8>" and len(a["array"])==8
    words=[int(n["value"]) for n in a["array"]]
    assert all(0<=n<2**32 for n in words)
    return b"".join(n.to_bytes(4,"big") for n in words).hex()


def check_error(value,expected):
    assert isinstance(value,dict) and value["tag"]=="execution_failed" and value["payload"]["value"]==expected,value


def suite(exe,work,out,probe):
    seed=sha256(exe.read_bytes()).hexdigest()
    rng=Random(810042)
    data=work/"input.bin"
    receipt=work/"expected.sha256"
    obc=work/"파일지문.obc"
    call(exe,"build",SOURCE,obc)
    rebuilt=work/"second.obc"
    call(exe,"build",SOURCE,rebuilt)
    assert rebuilt.read_bytes()==obc.read_bytes()
    pinned=work/"pinned.omni"
    pinned.write_text(pin(SOURCE.read_text(encoding="utf8"),"bootstrap/sha256",0,True),encoding="utf8")
    ons=work/"파일지문.ons"
    call(exe,"pack",ons,pinned)
    metadata=json.loads(ons.read_bytes())
    exports=json.loads(call(exe,"exports",ons,"SHA256").stdout)
    assert {e["name"] for e in exports}=={"파일지문","파일지문대조","실행파일지문검사"}
    app=work/"consumer.omni"
    app.write_text("1 함수 main\n1-1 입력 infile 종류:파일.읽기권한\n"
                   "1-2 출력 결과<결과<배열<정수,8>,작업사유<글자>>,작업.시작실패>\n"
                   "1-3 반환 검증::파일지문(infile)\n",encoding="utf8")
    lock=work/"sha256.lock"
    binding={"alias":"검증","module":"SHA256","packageId":metadata["packageId"],"revision":metadata["revision"]}
    lock.write_text(json.dumps({"formatVersion":1,"imports":[binding]},ensure_ascii=False,separators=(",",":")),encoding="utf8")
    linked=work/"linked.obc"
    call(exe,"link",linked,lock,app,ons)
    data.write_bytes(b"abc")
    assert inspect(exe,linked,None,data)==inspect(exe,obc,None,data)==ABC
    images=[SOURCE,ons,obc]
    vectors={"empty":(b"","e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
             "abc":(b"abc",ABC),"twoBlocks":(TWO_BLOCK,"248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1")}
    timings={}
    for name,(payload,want) in vectors.items():
        data.write_bytes(payload)
        assert sha256(payload).hexdigest()==want
        for form in images:
            assert inspect(exe,form,"파일지문",data)==want
    sizes=[1,2,7,8,31,54,55,56,57,63,64,65,119,120,127,128,129,511,512,513,575,576,577,4095,4096,4097]
    checks={}
    for n in sizes:
        payload=rng.randbytes(n)
        data.write_bytes(payload)
        t=perf_counter()
        observed=inspect(exe,obc,"파일지문",data)
        timings[n]=round((perf_counter()-t)*1000,3)
        assert observed==sha256(payload).hexdigest(),n
        checks[n]=observed
    data.write_bytes(b"abc")
    for ending in (b"",b"\n",b"\r\n"):
        receipt.write_bytes(ABC.encode()+ending)
        assert inspect(exe,obc,"파일지문대조",data,receipt)==ABC
    for bad,why in ((ABC[:-1],"E_SHA_TEXT_LENGTH"),(ABC+"\r","E_SHA_TEXT_LENGTH"),
                    (ABC+"\n\n","E_SHA_TEXT_LENGTH"),(ABC+"  extra","E_SHA_TEXT_LENGTH"),
                    ("0"*64,"E_SHA_MISMATCH"),("0"*63+"G","E_SHA_DIGIT"),(ABC.upper(),"E_SHA_DIGIT")):
        receipt.write_bytes(bad.encode())
        check_error(inspect(exe,obc,"파일지문대조",data,receipt),why)
    image=obc.read_bytes()
    self_hash=sha256(image[:-64]).hexdigest()
    assert image[-64:]==self_hash.encode()
    assert inspect(exe,obc,"실행파일지문검사",obc)==self_hash
    # This raw-file hash includes the trailer. It is not the body fingerprint.
    assert inspect(exe,obc,"파일지문",obc)==sha256(image).hexdigest()!=self_hash
    prev=ROOT/"output/file-effects-0.23/verified.obc"
    assert inspect(exe,obc,"실행파일지문검사",prev)==prev.read_bytes()[-64:].decode()
    for bad,why in ((image[:7],"E_OBC_HEADER"),(image[:71],"E_OBC_HEADER"),
                    (b"x"+image[1:],"E_OBC_HEADER"),(image[:-65]+bytes([image[-65]^1])+image[-64:],"E_SHA_MISMATCH"),
                    (image[:-1]+b"Z","E_SHA_DIGIT"),(image[:-64]+b"0"*64,"E_SHA_MISMATCH")):
        data.write_bytes(bad)
        check_error(inspect(exe,obc,"실행파일지문검사",data),why)
    # Lengths of the *body* around the 64-byte final buffer, including the
    # 55/56 split in SHA padding. A correct envelope can contain invalid VM code.
    for n in (8,55,56,63,64,65,119,120,127,128,129):
        body=MAGIC+rng.randbytes(n-8)
        wanted=sha256(body).hexdigest()
        data.write_bytes(body+wanted.encode())
        assert inspect(exe,obc,"실행파일지문검사",data)==wanted
    invalid=call(exe,"check",data,code=2)
    assert b"E_OBC" in invalid.stderr
    previous=json.loads((LAST/"markers-check.json").read_bytes())
    bound={}
    for filename,key in (("markers.ons","baseSha256"),("markers-reversed.ons","candidateSha256")):
        target=LAST/filename
        receipt.write_text(previous[key]+"\n",encoding="ascii")
        assert inspect(exe,obc,"파일지문대조",target,receipt)==previous[key]
        other=LAST/("markers-reversed.ons" if filename=="markers.ons" else "markers.ons")
        check_error(inspect(exe,obc,"파일지문대조",other,receipt),"E_SHA_MISMATCH")
        bound[filename]=previous[key]
        if out:
            (out/(filename+".sha256")).write_bytes(receipt.read_bytes())
    views={}
    for k in ("ko","en","both"):
        view=work/(k+".omni")
        back=work/(k+".ons")
        call(exe,"unpack",ons,view,"--lang",k,"--compact")
        call(exe,"pack",back,view)
        assert ons.read_bytes()==back.read_bytes()
        data.write_bytes(b"abc")
        assert inspect(exe,view,"파일지문",data)==ABC
        views[k]=sha256(view.read_bytes()).hexdigest()
    boundary={}
    if probe:
        # The probe denies opening the host's SHA provider. Normal loading of
        # bytecode must hit that denial; the source-mode hash of the same file must not.
        exe_probe=ROOT/"build/omnis-file-probe.exe"
        neg=call(exe_probe,"no-host-sha","check",obc,code=3)
        assert b"E_RESOURCE" in neg.stderr
        def audits(blob):
            return [json.loads(s) for s in blob.splitlines() if s.startswith(b"{")]
        assert audits(neg.stderr)[0]=={"hostShaAttempts":1}
        good=call(exe_probe,"no-host-sha","run",SOURCE,"SHA256::실행파일지문검사","--read-file",obc)
        assert good.stdout.decode().strip()==call(exe,"run",obc,"SHA256::실행파일지문검사","--read-file",obc).stdout.decode().strip()
        disabled,kernel=audits(good.stderr)
        assert disabled=={"hostShaAttempts":0} and kernel["remaining"]==0 and kernel["acquired"]==kernel["closed"]==1
        boundary={"deniedControl":audits(neg.stderr)[0],"omnisCheck":disabled,"kernel":kernel}
        # Nonempty short OS reads must advance only by actual bytes read.
        data.write_bytes(rng.randbytes(517))
        for mode in ("short-chunks","read-second","copy","close"):
            proc=call(exe_probe,mode,"result-tree",obc,"SHA256::파일지문","--read-file",data)
            root=json.loads(proc.stdout)["root"]["payload"]
            audit=audits(proc.stderr)[-1]
            if mode=="short-chunks":
                assert root["tag"]=="ok" and audit["reads"]==75
                assert b"".join(int(w["value"]).to_bytes(4,"big") for w in root["payload"]["array"]).hex()==sha256(data.read_bytes()).hexdigest()
            elif mode=="close":
                assert root["tag"]=="err" and root["payload"]["tag"]=="stopped"
                assert root["payload"]["payload"]["value"]=="하위작업실패" and audit["close_failures"]==1 and audit["remaining"]==1
            else:
                assert root["tag"]=="err" and root["payload"]["tag"]=="execution_failed"
                assert root["payload"]["payload"]["value"]=={"copy":"open_failed","read-second":"read_failed"}[mode]
            boundary[mode]={"kernel":audit,"outcome":root["tag"]}
            if root["tag"]=="err":
                boundary[mode]["reason"]=root["payload"]
    if out:
        for artifact in (obc,ons,lock,app,linked):
            shutil.copyfile(artifact,out/artifact.name)
        (out/"파일지문.obc.sha256").write_text(sha256(image).hexdigest()+"\n",encoding="ascii")
    return {"runtime":seed,"sourceSha256":sha256(SOURCE.read_bytes()).hexdigest(),"imageBytes":len(image),
            "imageSha256":sha256(image).hexdigest(),"bodySha256":self_hash,"canonicalPackage":json.loads(ons.read_bytes())["revision"],
            "nistVectors":{k:v[1] for k,v in vectors.items()},"sizes":checks,"processMs":timings,
            "boundArtifacts":bound,"projections":views,"hostProbe":boundary,"publicEntries":[e["name"] for e in exports],
            "linkedConsumerSha256":sha256(linked.read_bytes()).hexdigest()}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    p.add_argument("--out",type=Path)
    p.add_argument("--probe",action="store_true")
    args=p.parse_args()
    if args.out:
        args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=suite(args.exe.resolve(),Path(d),args.out,args.probe)
    if args.out:
        write(args.out/"verification.json",result)
    print("PASS Omnis SHA-256, OBC envelope, canonical projections and bound file-order inputs")
