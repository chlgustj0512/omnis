"""Direct scope and typed response checks, isolated from the held-out task population."""
from trial_targets import *
import subprocess
from itertools import chain

def direct(root,w):
    src=root/"사용처범위.omni"
    binary=root/"scope.obc"
    image=w/"copy.obc"
    checked(root/"omnis.exe","build",src.name,image,cwd=root)
    assert digest(binary)==digest(image)
    for name in ("사용처범위.omni","Review-OmnisUse.ps1","Review-OmnisItems.ps1","omnis_targets.py","omnis_review.py"):
        assert digest(root/name)==digest(ROOT/"src/tools"/name)
    def run(values,entry="조회"):
        flags=list(chain.from_iterable(("--arg",wire(v))for v in values))
        return checked(root/"omnis.exe","run",binary,"사용범위::"+entry,*flags).stdout.decode().strip()
    names=["first","First","세번째","unrelated"]
    graph=[["화면::주문","화면::합계"],["화면::주문","화면::취소","화면::합계"],["장부::주문"],[]]
    U,V,X,Y="화면::주문","화면::합계","화면::취소","장부::주문"
    samples=[]
    for req,keep in [([U],[]),([U],[X]),([U,V],[]),([U,V],[X]),([V],[U]),([X],[]),([U,Y],[]),([Y],[V])]:
        expected=[name for name,users in zip(names,graph)if set(req)<=set(users)and not set(keep)&set(users)]
        value=json.loads(run([names,graph,req,keep]))
        assert value==["OK",*expected]
        samples.append(dict(usedBy=req,keep=keep,choices=expected))
    assert run([names,graph,[U],[X]],"후보들")=='성공(["first"])'
    denied=[]
    for values,code in [
        ([names,graph,[],[]],"E_REQUIRE_USE"),([names,graph[:-1],[U],[]],"E_SHAPE"),
        ([names,graph,[U],[U]],"E_CONFLICT"),([names,graph,["주문"],[]],"E_UNKNOWN_USE"),
        ([names,graph,[U],["화면::없음"]],"E_UNKNOWN_KEEP"),([names,graph,[U,U],[]],"E_DUPLICATE_NAME"),
        ([names,graph,[U],[V,V]],"E_DUPLICATE_NAME"),([names,graph,[""],[]],"E_EMPTY_NAME"),
        ([names,[[V,V],*graph[1:]],[U],[]],"E_DUPLICATE_NAME"),
        ([["first",*names[0:3]],graph,[U],[]],"E_DUPLICATE_NAME")]:
        assert json.loads(run(values))==[code]
        denied.append(code)
    return dict(image=digest(binary),matches=samples,refused=denied)

def exercise(root,w):
    home=w/"example"
    shutil.copytree(root/"장터",home)
    before=files(home)
    p=subprocess.run([shutil.which("pwsh"),"-NonInteractive","-NoProfile","-File",ROOT/"tests/consumer_contract.ps1",
                      root,home],capture_output=True,timeout=80)
    assert not p.returncode and not p.stderr,p.stderr.decode()
    results=json.loads(p.stdout)
    assert len(results["rejected"])==12
    assert results["preview"]["proposal"]["ticket"]==prev.get("controls")["stdio"]["proposal"]["ticket"]
    assert all(digest(home/name)==value for name,value in before.items())and files(root/"장터")==before
    return results

def pages(w):
    # 129 providers in one package. Select a consumer whose only supplier is on page 2.
    src=w/"inputs.omni";lib=w/"inputs.ons";app=w/"display.omni";lock=w/"omnis.lock"
    text="\n".join(f"{i} 함수 양{i} 모듈:보관 범위:공개\n{i}-1 출력 목록<정수>\n{i}-2 반환 [7,14,7]"for i in range(1,130))
    src.write_bytes(prev.pin(text,"consumer-pages",1,True).encode())
    checked(EXE,"pack",lib,src);checked(EXE,"lock",lock,lib,"보관","물류")
    def choose(fn):
        app.write_bytes(f"1 함수 한곳 모듈:화면 범위:공개\n1-1 출력 목록<정수>\n1-2 반환 물류::{fn}()\n".encode())
    choose("양129")
    args=[app,"--lock",lock,"--library",lib]
    listing=json.loads(checked(EXE,"items",*args).stdout)
    last=listing["rows"][-1]["function"]
    choose(last)
    script="""$ErrorActionPreference='Stop'
$base=@{ Source='display.omni';Lock='omnis.lock';Library=@('inputs.ons');UsedBy='화면::한곳' }
$q=& $env:OMNIS_USE_SCRIPT @base | ConvertFrom-Json
$q | ConvertTo-Json -Compress
& $env:OMNIS_USE_SCRIPT @base -Session $q.session -Preview -Proposed $q.candidates[0] -Old '7' -New '9' -At '3'
"""
    import os
    before=files(w)
    p=subprocess.run([shutil.which("pwsh"),"-NonInteractive","-NoProfile","-Command",script],cwd=w,
        env={**os.environ,"OMNIS_USE_SCRIPT":str(OUT/"Review-OmnisUse.ps1")},capture_output=True,timeout=60)
    assert not p.returncode and not p.stderr,p.stderr.decode()
    query,plan=[json.loads(x)for x in p.stdout.splitlines()]
    assert query["total"]==129 and query["candidates"]==["물류::"+last]
    assert files(w)==before and plan["proposal"]["site"]==129 and not plan["saved"]
    return dict(query=query,preview=plan)

def cli(root):
    entry=[sys.executable,"-I","-X","utf8",root/"omnis_targets.py"]
    p=root/"장터";before=files(p)
    flags=["--source",p/"주문.omni","--lock",p/"omnis.lock","--library",p/"창고.ons","--library",p/"연습.ons",
        "--request","마지막 판매 수량만 17개로","--stdio"]
    reply=[dict(tool="list"),dict(tool="edit",target="판매::수량",old=13,new=17,at=3)]
    def talk(inputs):
        req=subprocess.run([*entry,*flags],input=("\n".join(map(wire,inputs))+"\n").encode(),capture_output=True,timeout=30)
        assert not req.returncode and not req.stderr,req.stderr
        return [json.loads(s)for s in req.stdout.splitlines()]
    a,b,proposal=talk(reply)
    assert a["format"]==review.SCHEMA
    targets=b["format"]["properties"]["target"]["enum"]
    assert targets==[x["target"]for x in json.loads(b["messages"][-1]["content"])]
    assert len(targets)==4 and "ask"in b["format"]["properties"]["tool"]["enum"]
    assert proposal["status"]=="review"and not proposal["saved"]
    assert proposal["proposal"]==prev.get("controls")["stdio"]["proposal"]
    a,b,c,stop=talk([reply[0],dict(reply[1],target="없는::수량"),dict(tool="ask")])
    assert stop["status"]=="ask"and not stop["saved"]and "error"in json.loads(c["messages"][-1]["content"])
    assert json.loads(subprocess.check_output([*entry,"--demo"],timeout=30))==proposal
    assert files(p)==before
    return dict(names=targets,refusal=stop["status"],demo=proposal)
def check(w):
    d=w/"pages";d.mkdir()
    return dict(scope=direct(OUT,w),contract=exercise(OUT,w),selector=cli(OUT),page2=pages(d))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=check(Path(d))
    if "--record"in sys.argv:save("scope",r)
    assert r==get("scope")
    print("PASS",len(r["contract"]["rejected"]),r["page2"]["query"]["total"])
