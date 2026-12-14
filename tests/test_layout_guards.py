"""Negative and upper-bound tests against real compiler images and previously valid libraries."""
from test_layout_trace import (ROOT,EXE,BEFORE,OUT,SEED,Path,sys,read,checked,stats,digest,
                               example,tempfile,json,save,query)
from source_fixture import fixed_id

def faults(w):
    sample=ROOT/"src/tools/첫계산.omni"
    checker=(EXE.parent/"contracts.omni").read_text("utf8")
    changes=[
       ("root","911-6 반환 order","911-6 반환 []",False),
       ("hidden","item.unit=0 또는 (item.imported 그리고 item.exposed)","참",True),
       ("removed","목록.추가(calls,0)","목록.추가(calls,1)",True),
       ("function","목록.추가(calls,live)","목록.추가(calls,live-1)",False),
       ("origin","값:site.original\n","값:1\n",False),
       ("linked","대상:slot 값:cursor","대상:slot 값:site.original+1",True),
       ("row","917-7 반환 성공(resultRows)","917-7 반환 성공([])",False),
       ("label","[row.first,nameRef,row.second]","[row.first,extraRef,row.second]",False),
       ("identifier","[nameRef,extraRef,row.first,row.second]","[extraRef,nameRef,row.first,row.second]",True),
       ("field","[nameRef,row.first]","[nameRef,0]",True),
       ("module","목록.추가(data,row.visibility+1)","목록.추가(data,0)",True),
       ("types","[row.family,row.first,row.second]","[row.family,row.second,row.first]",False),
       ("signature","목록.추가(data,row.commands)","목록.추가(data,row.commands+1)",False),
       ("unknownCode","916-4 상수 nameRef 값:-1","916-4 상수 nameRef 값:-3",False),
       ("repeatedCode","[row.first,nameRef,row.second]","[row.first,nameRef,nameRef,row.second]",False),
       ("extra","916-23 반환 성공(data)","916-23 반환 성공(목록.추가(data,0))",False),
       ("refuse","917-7 반환 성공(resultRows)",'917-7 반환 실패("E_BAD")',False)]
    refused={}
    for key,old,new,linked in changes:
        assert checker.count(old)==1,(key,checker.count(old))
        src=w/(key+".omni");img=w/(key+".obc");dest=w/"never.obc"
        src.write_bytes(checker.replace(old,new).encode())
        checked(SEED,"build",src,img)
        path,*opts=example()if linked else [sample]
        err=base_run(path,dest,*opts,"--checker",img)
        assert err in ("E_LAYOUT","E_OBC"),(key,err)
        assert not dest.exists() and not list(w.glob("*.omnis-*"))
        refused[key]=dict(error=err,compiler=digest(img))
    return refused

def base_run(src,dest,*args):
    from test_layout import base
    import re
    p=base.execute(EXE,"build",src,dest,*args)
    assert p.returncode==2 and not p.stdout,(src,args,p.stdout,p.stderr)
    return re.search(rb"\bE_[A-Z_]+\b",p.stderr).group().decode()

def limits(w):
    # 4096 nodes exactly. Nested statements are repeated siblings.
    f=w/"경계.omni"
    raw=["1 함수 주함수","1-1 출력 정수","1-2 상수 x 값:99"]
    for j in range(3,1367):
        raw.extend([f"1-{j} 조건 값:거짓",f"1-{j}-1 참일때",f"1-{j}-2 거짓일때"])
    raw.append("1-1367 반환 x")
    assert len(raw)==4096
    def check(n):
        old=w/f"before{n}.obc";new=w/f"after{n}.obc"
        checked(BEFORE,"build",f,old)
        result=stats(EXE,f,new)
        assert digest(old)==digest(new)==query(f,"--summary")["artifactSha256"]
        assert result["keptLocations"]==n
        assert checked(EXE,"run",new).stdout.strip()==b"99"
        return dict(stats=result,source=digest(f),image=digest(new))
    f.write_bytes(("\n".join(raw)+"\n").encode())
    max_nodes=check(4096)
    with f.open("ab")as file:file.write("1-1368 반환 x\n".encode())
    for tool in (BEFORE,EXE):
        checked(tool,"build",f,w/"never.obc",fail="E_RESOURCE")
        assert not(w/"never.obc").exists()
    raw=["1 함수 주함수","1-1 출력 정수"]+[f"1-{j+2} 상수 x{j} 값:{j}"for j in range(256)]+["1-258 반환 x99"]
    f.write_bytes(("\n".join(raw)+"\n").encode())
    return dict(nodes=max_nodes,locals=check(259),over=4097)

def run(w):
    return dict(binary=digest(EXE),refused=faults(w),limits=limits(w))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:r=run(Path(tmp))
    save("guards",r)
    print("PASS",len(r["refused"]),r["limits"]["nodes"]["stats"])
