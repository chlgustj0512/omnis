"""Independent enumeration of all OBC1 mode combinations plus adversarial checks."""
from itertools import product
from hashlib import sha256
from test_wire_profile import (EXE,OUT,ROOT,SOURCE,BEFORE,OLD_BUILD,Path,json,checked,base,digest,
                               tempfile,sys,save,read,view)
from source_fixture import pin
READER=EXE.parent/"profile.obc"
STREAM=EXE.parent/"stream.exe"
MODULE=SOURCE/"lower/실행규격.omni"
SINGLE=ROOT/"src/tools/첫계산.omni"
BATCH="""
942 함수 한꺼번에 모듈:실행규격 범위:공개
942-1 입력 rows 종류:목록<목록<정수>>
942-2 출력 목록<결과<머리정보,글자>>
942-3 변수 out 종류:목록<결과<머리정보,글자>> 값:[]
942-4 반복 방식:각각 모음:rows 이름:row
942-4-1 바꾸기 대상:out 값:목록.추가(out,머리읽기(bytes:row))
942-5 반환 out
"""
def truth(x):return "참"if x else"거짓"
def matrix(w):
    src=w/"reader.omni";image=w/"all.obc"
    src.write_bytes(MODULE.read_bytes()+BATCH.encode())
    checked(EXE,"build",src,image)
    cases={}
    for flags,arrays,replace,version,machine,scope in product(range(4),range(2),range(2),range(1,4),range(4),range(-1,8)):
        extra=[code for code,on in zip((19,18,17,16),(flags&2,flags&1,arrays,replace))if on]
        base=[8+scope,version,machine] if scope>=0 or machine>=2 else [version+3*machine]
        b=tuple(extra+base)
        assert b not in cases
        cases[b]=(f"성공(실행규격::머리정보(used: {len(b)}, version: {version}, machine: {machine}, "
                  f"tasks: {truth(scope>=0)}, scope: {max(0,scope)}, replaceable: {truth(replace)}, "
                  f"arrays: {truth(arrays)}, textFlags: {flags}))")
    assert len(cases)==1728
    bad={b[:i] for b in cases for i in range(len(b))}
    bad.update((i,) for i in range(-1,257) if i not in range(1,20))
    bad.update((a,b,1)for a,b in product(range(16,20),repeat=2)if a<=b)
    bad.update((a,b,c)for a,b,c in product(range(7,16),range(-1,6),range(-1,6))if (a,b,c)not in cases)
    assert not set(cases)&bad
    tests=list(cases.items())+[(k+(255,0),v)for k,v in cases.items()]+[(b,'실패("E_OBC")')for b in sorted(bad)]
    h=sha256()
    for j in range(0,len(tests),48):
        rows=tests[j:j+48]
        args=json.dumps([list(k)for k,_ in rows],separators=(",",":"))
        expected="["+", ".join(v for _,v in rows)+"]"
        reply=checked(EXE,"run",image,"실행규격::한꺼번에","--arg",args).stdout.decode().strip()
        assert expected==reply,(j,reply[:250])
        h.update((args+"\n"+reply+"\n").encode())
    return dict(module=digest(MODULE),valid=len(cases),withPayload=len(cases),invalid=len(bad),transcript=h.hexdigest())

def report(p):
    b=p.read_bytes()
    data=json.loads(checked(EXE,"profile",p).stdout)
    n=8
    for v in (19,18,17,16):
        if b[n]==v:n+=1
    head=b[8:n];code=b[n];n+=1
    if code>=7:version,machine=b[n:n+2];n+=2
    else:version=(code-1)%3+1;machine=(code-1)//3
    expected=dict(format="omnis-profile/1",sha256=digest(p),readerSha256=digest(READER),bytes=len(b),
        prefixBytes=n-8,version=version,fixed=bool(machine&1),bits=bool(machine&2),tasks=code>=8,
        scope=max(0,code-8),listReplace=16 in head,arrays=17 in head,textRead=18 in head,textBuild=19 in head)
    assert data==expected and all(type(data[k])==type(v)for k,v in expected.items())
    return data

def tamper(w):
    p=w/"good.obc";checked(EXE,"build",SINGLE,p)
    raw=p.read_bytes()
    assert raw[8]==1
    def seal(x):return x+sha256(x).hexdigest().encode()
    wrong=[b"",b"\x00",b"\x80\x00",b"\x81\x00",b"\x10\x10\x01",b"\x11\x12\x01",b"\x14",
           b"\x07\x01\x00",b"\x07\x01\x01",b"\x0f\x01\x04",b"\x0f\x04\x00",b"\x0f\x00\x01",
           b"\x10\x01",b"\x11\x01",b"\x12\x01",b"\x13\x01",b"\x04",b"\x08\x01\x00"]
    forged=[seal(raw[:8]+tag+raw[9:-64])for tag in wrong]
    forged+=[seal(raw[:8]+b) for b in (b"",b"\x13",b"\x0f",b"\x07\x03",b"\x01")]
    forged+=[seal(raw[:-65]),seal(raw[:-64]+b"\x00"),seal(b"?"+raw[1:-64]),raw[:-1]+b"X"]
    f=w/"invalid.obc";logs=[]
    for n,content in enumerate(forged):
        f.write_bytes(content)
        for cmd in ("run","profile","check"):
            p=checked(EXE,cmd,f,fail="E_OBC")
            assert not p.stdout
            if cmd!="profile":assert checked(BEFORE,cmd,f,fail="E_OBC").stderr==p.stderr
        logs.append(digest(f))
    for args in ([],[f,"other"]):checked(EXE,"profile",*args,fail="E_ARGUMENT")
    assert len(set(logs))==len(logs)
    return logs

def overrides(w):
    source=(EXE.parent/"contracts.omni").read_text("utf8")
    data={}
    for i,(a,b,code) in enumerate([
        ("941 함수 머리읽기","941 함수 다른이름","E_NAME"),
        ("used:used,version:tag","used:0,version:tag","E_OBC"),
        ("version:tag-3*fixedFlag","version:3","E_OBC"),
        ("machine:fixedFlag","machine:2","E_OBC"),
        ("tasks:거짓,scope:0,replaceable:replaceable","tasks:참,scope:0,replaceable:replaceable","E_OBC"),
        ("tasks:거짓,scope:0,replaceable:replaceable","tasks:거짓,scope:1,replaceable:replaceable","E_OBC"),
        ("scope:0,replaceable:replaceable","scope:0,replaceable:참","E_OBC"),
        ("arrays:arrays,textFlags:flags))\n941-8-4-2","arrays:참,textFlags:flags))\n941-8-4-2","E_OBC"),
        ("textFlags:flags))\n941-8-4-2","textFlags:3))\n941-8-4-2","E_OBC")]):
        assert source.count(a)==1,a
        src=w/"bad.omni";image=w/f"bad{i}.obc";dest=w/"must-not-exist.obc"
        src.write_bytes(source.replace(a,b).encode())
        checked(ROOT/"build/omnis.exe","build",src,image)
        fail=checked(EXE,"build",SINGLE,dest,"--checker",image,fail=code)
        assert not dest.exists() and not fail.stdout
        data[i]=dict(image=digest(image),code=code)
    prior=w/"prior.obc";old=w/"legacy.obc"
    checked(BEFORE,"build",SINGLE,prior)
    r=json.loads(checked(EXE,"build",SINGLE,old,"--using",OLD_BUILD.parent,"--stats").stdout)
    assert r["profileReader"]=="legacy" and r["directRows"]==0 and digest(old)==digest(prior)
    return dict(invalid=list(data.values()),legacy=digest(old))

def examples(w):
    data={}
    for key,path in (("simple",SINGLE),("bits",view.SAMPLE),("channel",ROOT/"examples/tasks/한칸전달.omni"),
                     ("file",ROOT/"examples/files/읽기인계.omni"),("list",ROOT/"src/tools/정수한칸.omni")):
        p=w/(key+".obc")
        checked(BEFORE,"build",path,p)
        data[key]=report(p)
        checked(EXE,"check",p)
    for k in ("generator","contracts","profile"):data[k]=report(EXE.parent/(k+".obc"))
    f=w/"error.omni";p=w/"error.obc"
    f.write_bytes(pin("1 함수 main\n1-1 출력 분수\n1-2 반환 1/0","trap",1,True).encode())
    checked(EXE,"build",f,p)
    data["trap"]=report(p)
    checked(EXE,"run",p,fail="E_ZERO_DIVIDE")
    return data

def run(w):
    return dict(binary=digest(EXE),matrix=matrix(w),examples=examples(w),forged=tamper(w),contracts=overrides(w))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    print("PASS",r["matrix"],len(r["forged"]),len(r["contracts"]["invalid"]))
    save("rules",r)
