"""Independent byte, revision, diagnostic and legacy compatibility checks."""
from hashlib import sha256
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import json,sys,subprocess
import trial_lookup as t
from trial_lookup import ROOT,OUT,seal,digest,read
import test_scalar,regress_scalar

EXE=OUT/"omnis.exe"
DEMO=t.prev.DEMO
BIG=ROOT/"output/binding-0.23/편집실측.ons"
STAGES=ROOT/"build/revision139"
ERROR=ROOT/"examples/05-오류-위치.omni"

def cli(*args,exe=EXE,error=None):
    return test_scalar.cli(*args,exe=exe,error=error)

def check():
    assert json.loads(cli("doctor","--json"))["ok"]
    help_text=cli("--help")
    for name in ["build-revision","verify-revision","value-sites"]:assert name in help_text
    for stage in ["first","second"]:
        main=(STAGES/stage/"compiler.c").read_text("utf8").split("int wmain(")[-1]
        assert main.index("om_startup(")<main.index("if(checked>=0)")<main.index("revision_command(")<main.index("scalar_command(")
    inputs={p:digest(p) for p in (DEMO,BIG,ERROR)}
    excluded={}
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="판본 대조 ") as tmp:
        w=Path(tmp)
        def build(src,dest):
            doc=read(src)
            rev=doc["revision"]
            meta=dict(format="omnis-build-revision/1",packageId=doc["packageId"],revision=rev,origin=rev+".ons")
            for cmd,action in [("build-revision","created"),("verify-revision","verified")]:
                result=json.loads(cli(cmd,src,rev,dest))
                assert result==dict(meta,imageSha256=digest(dest),bytes=dest.stat().st_size,action=action)
            return result
        def reject(name,cmd,src,ver,dest,code):
            before={x:x.read_bytes() for x in w.iterdir()}
            cli(cmd,src,ver,dest,error=code)
            assert before=={x:x.read_bytes() for x in w.iterdir()}
            excluded[name]=code
        rev=read(DEMO)["revision"]
        stable=w/"a.obc"
        meta=build(DEMO,stable)
        other=w/"이름만 변경.ons"
        other.write_bytes(DEMO.read_bytes())
        clone=w/"b.obc"
        assert build(other,clone)==meta and clone.read_bytes()==stable.read_bytes()
        alias=w/(rev+".ons")
        alias.write_bytes(other.read_bytes())
        legacy=[]
        for src in [DEMO,other,alias]:
            for i,tool in enumerate((t.EXE,EXE)):
                target=w/f"{len(legacy)}-{i}.obc"
                cli("build",src,target,exe=tool)
                if i==0:raw=target.read_bytes()
                else:assert raw==target.read_bytes()
                assert cli("run",target,exe=tool)==cli("run",stable,exe=tool)=='[["대기", "대기"], ["대기", "대기"]]'
            legacy.append(digest(target))
        assert len(set(legacy))==3 and legacy[-1]==digest(stable)
        new=w/"new.obc"
        corrupt=w/"bad.ons"
        corrupt.write_bytes(DEMO.read_bytes().replace("대기".encode(),"준비".encode(),1))
        for op,out in (("build-revision",new),("verify-revision",stable)):
            reject(op+" stale",op,DEMO,"0"*64,out,"E_REVISION")
            reject(op+" raw",op,ERROR,rev,out,"E_PACKAGE")
            reject(op+" content",op,corrupt,rev,out,"E_PACKAGE")
            cli(op,DEMO,rev,error="E_ARGUMENT")
        reject("no overwrite","build-revision",DEMO,rev,stable,"E_IO")
        reject("missing","verify-revision",DEMO,rev,new,"E_IO")
        assert not new.exists()
        def mismatch(name,dest,src=DEMO):
            reject(name,"verify-revision",src,read(src)["revision"],dest,"E_IMAGE_MISMATCH")
        mismatch("other origin",w/"0-0.obc")
        bad=w/"invalid.obc"
        raw=stable.read_bytes()
        assert raw[-64:]==sha256(raw[:-64]).hexdigest().encode()
        payload=raw[:-64].replace(rev.encode(),("1"*64).encode(),1)
        assert payload!=raw[:-64]
        for name,data in [("empty",b""),("short",raw[:-1]),("long",raw+b"\0"),
                          ("modified",bytes([raw[0]^1])+raw[1:]),
                          ("rehashed",payload+sha256(payload).hexdigest().encode())]:
            bad.write_bytes(data)
            mismatch(name,bad)
        sites=json.loads(cli("value-sites",DEMO,rev))["sites"]
        site,=[s for s in sites if s["owner"].get("module")=="새벽" and s["at"]==2]
        args=[site["statement"]["id"],2,"글자","대기","준비"]
        ticket=json.loads(cli("plan-value",DEMO,rev,*args))["ticket"]
        changed=w/"copy.ons"
        edit=[DEMO,rev,changed,ticket,*args]
        now=cli("edit-value",*edit)
        assert now!=rev and json.loads(cli("verify-value",*edit))["revision"]==now
        edited=build(changed,new)
        assert edited["packageId"]==meta["packageId"] and edited["imageSha256"]!=meta["imageSha256"]
        assert cli("run",new)==cli("run",new,exe=t.EXE)=='[["대기", "준비"], ["대기", "대기"]]'
        mismatch("later build",new)
        mismatch("earlier build",stable,changed)
        reject("stale on new","verify-revision",changed,rev,stable,"E_REVISION")
        large=w/"large.obc"
        large_meta=build(BIG,large)
        b=large.read_bytes()
        assert len(b)>8192
        bad.write_bytes(b[:8192]+bytes([b[8192]^1])+b[8193:])
        mismatch("after first block",bad,BIG)
        failing=w/"zero.ons"
        cli("pack",failing,ERROR)
        faulty=w/"zero.obc"
        origin=build(failing,faulty)["origin"]
        key,=[n["id"] for n in read(failing)["nodes"] if n["kind"]=="return"]
        for exe in (t.EXE,EXE):
            p=subprocess.run([exe,"run",faulty],capture_output=True,timeout=20)
            err=p.stderr.decode().strip()
            assert p.returncode and not p.stdout and err.startswith(origin+":4 [1-2] E_ZERO_DIVIDE:")
            assert err.endswith("[id="+key+"]")
        assert all(digest(f)==h for f,h in inputs.items())
    return dict(legacyOrigins=legacy,stable=meta,edited=edited,large=large_meta,excluded=excluded,
                builtButNotRun=True,diagnostic="E_ZERO_DIVIDE",protectedOriginals=True,
                confirmedStartupOrder=True,oldReader=True,renamedEqual=True)

def regression():
    with patch.object(test_scalar,"EXE",EXE),patch.object(regress_scalar,"EXE",EXE):
        doc=regress_scalar.execute_regressions()
    assert doc==read(t.prev.OUT/"regression.json")
    return doc

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    for name,fn in [("revision",check),("regression",regression)]:
        doc=fn()
        target=OUT/(name+".json")
        if "--record" in sys.argv and not target.exists():seal(target,doc)
        assert doc==read(target)
        print("PASS",name,flush=True)
