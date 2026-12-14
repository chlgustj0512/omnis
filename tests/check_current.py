"""Cross-check all conversion policies and compare complete programs across two compilers."""
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys,subprocess,os
from build_current import ROOT,BASE,BIN,DEST,INPUT,previous,PARENT,digest,execute,verify_predecessor
import check_frames as prior
from check_frames import independent,driver,read,wire,many,SAMPLE
from test_rv64 import program

EXAMPLE=ROOT/"tests/current/넘나들기.omni"
ENTRIES=[("음수","-1",False),("양수","255",False),("최솟값",str(-(1<<63)),False),
         ("경계안",str((1<<63)-1),False),("경계밖",str(1<<63),True),("최댓값",str(2**64-1),True),
         ("검사실패",'실패("E_RANGE")',False),("배열꺼내기","-7",False)]
NAMES=["bits","field","widen","negate","extend","wrap"]


def plans():
    def expected(kind,w,s):
        if kind=="widen":
            return [int(w==64 and not s)]
        if kind=="negate":
            return [0,6,0,5,0,5,0,0,0]
        if kind in ("bits","field"):
            reg=7 if kind=="bits" else 5
            shift=64-w
            return [0,reg,1,reg,shift,reg,5,reg,shift|(s<<10)] if shift else [0]
        prefix=[0,7,0,5,0]
        return prefix if kind=="wrap" else prefix+([10,5,5,1087] if s else [10,0,0,0])
    jobs=[([op,w,sign],"성공("+str(expected(op,w,sign))+")")
          for w in range(1,65) for sign in (0,1) for op in NAMES]
    good=len(jobs)
    for op in NAMES:
        for w,s,code in ((0,0,"WIDTH"),(65,1,"WIDTH"),(-1,1,"WIDTH"),(10**60,0,"WIDTH"),
                         (1,-1,"MODE"),(64,2,"MODE")):
            jobs.append(([op,w,s],f'실패("E_RV_{code}")'))
    for invalid in ["","reinterpret","bits ","foo"]:
        jobs.append(([invalid,64,1],'실패("E_RV_OP")'))
    for start in range(0,len(jobs),24):
        group=jobs[start:start+24]
        actual=many(DEST/"relocation.obc",[("주소::변환준비",list(map(wire,k))) for k,_ in group],exe=BIN)
        assert [x["value"] for x in actual]==[v for _,v in group],start
    return dict(accepted=good,rejected=len(jobs)-good,digest=sha256(wire(jobs).encode()).hexdigest())


def boundary_program(w):
    # Each path crosses a function boundary. No signed value is coerced to float.
    s=f"signed<{w}>"
    u=f"unsigned<{w}>"
    b=f"bits<{w}>"
    top=1<<(w-1)
    mask=2*top-1
    samples=sorted({0,1,top-1,top,mask-1,mask})
    text=f"""1 function signedValue
1-1 input raw type:{b}
1-2 output {s}
1-3 return {s}.reinterpret(raw)
2 function unsignedValue
2-1 input raw type:{b}
2-2 output {u}
2-3 return {u}.reinterpret(raw)
3 function roundTrip
3-1 input valueIn type:{s}
3-2 output {b}
3-3 return {b}.reinterpret(valueIn)
4 function main
4-1 output integer
"""
    checks=[]
    for x in samples:
        lit="0b"+format(x,f"0{w}b")
        y=x if x<top else x-2*top
        checks.extend([f"integer.widen(signedValue({lit})) = ({y})",
                       f"unsignedValue({lit}) = {u}.of({x})",
                       f"roundTrip(signedValue({lit})) = {lit}",
                       f"{s}.wrap(unsignedValue({lit})) = ({y})",
                       f"{u}.saturate(signedValue({lit})) = ({max(0,y)})"])
        if x<2**63:
            checks.append(f"integer.widen(unsignedValue({lit})) = {x}")
        if w<=32:
            checks.append(f"array.get(array<{s},2>.of({s}.of(0),signedValue({lit})),1) = ({y})")
            checks.append(f"array.get(array<{u},2>.of(unsignedValue({lit}),{u}.of(0)),0) = {u}.of({x})")
    for i,expr in enumerate(checks,2):
        text+=f"4-{i} if (not ({expr}))\n4-{i}-1 then\n4-{i}-1-1 return {i-1}\n4-{i}-2 else\n"
    return text+f"4-{len(checks)+2} return 0\n",len(checks)


def verify_case(work,path,name,answer,n,idx,refuse=False):
    images=[]
    for j,tool in enumerate((PARENT,BIN)):
        raw=work/f"out-{idx}-{j}.bin"
        execute(tool,"build",path,raw,"--rv64",name)
        images.append(raw.read_bytes())
    assert images[0]==images[1],idx
    assert execute(BIN,"run",path,name)==answer
    expected="E_RV_RANGE" if refuse else answer
    assert independent(images[1])[0]==expected,idx
    if refuse:
        execute(BIN,"run-rv64",raw,fail="E_RV_RANGE")
        result=subprocess.run([BIN,"verify-rv64",raw,path,name],capture_output=True,timeout=60,env=dict(os.environ,PATH=""))
        assert result.returncode and b"E_RV_RANGE" in result.stderr and b"1-3" in result.stderr,result.stderr
    else:
        assert execute(BIN,"run-rv64",raw)==answer
    return dict(file=digest(path),image=digest(raw),entry=name,ordinary=answer,board=expected,checks=n)


def integration(widths=range(1,65)):
    rows=[]
    with TemporaryDirectory(dir=ROOT/"tmp") as work:
        w=Path(work)
        for width in widths:
            p=w/"비트판정.omni"
            code,n=boundary_program(width)
            p.write_bytes(code.encode())
            rows.append(dict(width=width,**verify_case(w,p,"main","0",n,len(rows))))
        samples=[]
        for name,ordinary,fail in ENTRIES:
            samples.append(verify_case(w,EXAMPLE,name,ordinary,1,100+len(samples),fail))
    return dict(rows=rows,checks=sum(x["checks"] for x in rows),samples=samples)


def inherit(fn):
    with patch.multiple(prior,BIN=BIN,PARENT=PARENT,DEST=DEST,BASE=BASE,previous=previous):
        return fn()


def legacy():
    return inherit(prior.legacy)


def checked():
    data=inherit(prior.checked)
    data["conversions"]=dict(binary=digest(BIN),parent=digest(PARENT),plans=plans(),**integration())
    return data


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    verify_predecessor()
    BASE.mkdir(exist_ok=True)
    if "--smoke" in sys.argv:
        print(plans())
        print(integration([1,8,32,33,63,64])["checks"])
    else:
        data=legacy() if "--legacy" in sys.argv else checked()
        for key,result in data.items():
            path=BASE/(key+".json")
            if "--record" in sys.argv:
                driver.sealed(path,result)
            assert read(path)==result
            print("PASS",key,digest(path))
