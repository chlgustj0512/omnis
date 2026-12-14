"""Development fixtures only. No model requests or new evaluation data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from random import Random
import json,sys
import trial_aim as t
from trial_aim import ROOT,EXE,LIB,WITNESS,read,digest,seal
from native_echo import command,run,rows_args
from test_aim import ROOM
from where_review import WhereReview, Reject, public_settings, locate, IMAGE

OUT=ROOT/"output/where-0.23"
RULE=ROOT/"src/stdlib/filters/조건선택.omni"
FILTER=OUT/"조건선택.obc"
def verify_native():
    assert digest(FILTER)==IMAGE
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        dest=Path(tmp)/"조건선택.obc"
        run("build",RULE,dest)
        assert dest.read_bytes()==FILTER.read_bytes()
    ops=[("=","같음","eq"),("!=","다름","ne"),(">=","이상","ge"),(">","초과","gt"),("<=","이하","le"),("<","미만","lt")]
    rng=Random(148)
    batch=[];n=0
    def flush():
        if not batch:return
        doc=json.loads(run("run-many",FILTER,*rows_args([call for call,wanted in batch])))
        assert doc["imageSha256"]==IMAGE
        for ((entry,args),want),r in zip(batch,doc["results"],strict=True):
            assert (r["entry"],r["args"],r["value"])==(entry,args,want), (entry,args,want,r)
        batch.clear()
    def send(op,v,b,want):
        nonlocal n
        args=[json.dumps(v,separators=(",",":")),json.dumps(op,ensure_ascii=False),str(b)]
        for entry in ("조건선택::위치","조건선택::indicesWhere"):
            batch.append(((entry,args),want));n+=1
            if len(batch)>=16 or sum(len(x)for (_,a),_ in batch for x in a)>7500:flush()
    huge=10**130
    params=[([],0),([0],0),([1,1,1],0),([4,1,3,1,-2],1),
            ([huge-1,huge,huge+1],huge),([-huge,-huge-1,-huge+1],-huge),
            (list(range(-64,64)),0)]
    params.extend(([rng.randrange(-9,9)for _ in range(29)],rng.randrange(-9,9))for _ in range(4))
    for i,names in enumerate(ops):
        for v,b in params:
            expected=[k for k,x in enumerate(v,1) if (x==b,x!=b,x>=b,x>b,x<=b,x<b)[i]]
            for op in names:send(op,v,b,f"성공({expected})")
    for op in ("", "=>", "unknown", "이상 "):send(op,[1,2],1,'실패("E_FILTER_OPERATOR")')
    flush()
    return n

def create(home,i,by=True):
    directory=t.BASE/str(i)
    p=directory/"app.ons" if i>=0 else ROOM
    x=directory/"public.examples" if i>=0 else ROOM.with_suffix(".examples")
    return WhereReview(EXE,LIB,WITNESS,*command(p,x),home,image=FILTER,
                       by_condition=by,writable=public_settings(p))

def check():
    calls=verify_native()
    denials=[]
    def reject(code,fn):
        try:fn()
        except Reject as err:assert str(err)==code,(code,str(err))
        else:raise AssertionError(code)
        denials.append(code)
    copies=[]
    for index,goals,rows in [
        (0,[("동쪽정류장환급",">","0","200")],[[3,5]]),
        (1,[("화원씨앗봉지",">=","3","4"),("온실씨앗봉지",">=","1","2")],[[5],[4,6]]),
        (2,[("황혼해설안내","!=","0","손전등 지참")],[[4,6]]),
        (3,[("인화실추가창",">","2","true")],[[5]])]:
        pair=[]
        for by in (True,False):
            with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
                h=create(tmp,index,by)
                h.act(dict(tool="list"))
                expanded=[dict(cases=ids,value=g[3])for ids,g in zip(rows,goals,strict=True)]
                query=[dict(entry=e,op=o,bound=b,value=v)for e,o,b,v in goals] if by else expanded
                answer=h.act(dict(tool="seek",goals=query))
                assert answer["선택예시"]==rows and h.expansions==[expanded]
                assert not h.destination.exists()
                h.act(dict(tool="apply",candidate=answer["후보"][-1]["candidate"]))
                p=read(t.PROJECTS)["projects"][index]
                c=read(t.SUITE)["cases"][index]
                assert t.judge.grade(h.engine,h.destination,p,c)["complete"]
                h.engine.current()
                pair.append(dict(proof=digest(h.destination),offer=answer,proposals=h.native))
        assert pair[0]==pair[1]
        copies.append(dict(proof=pair[0]["proof"],matches=len(pair[0]["offer"]["후보"])))
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        def session(i=0):
            h=create(tmp,i)
            h.act(dict(tool="list"))
            return h
        def request(h,goals):
            return h.act(dict(tool="seek",goals=goals))
        def goal(**kw):
            return dict(dict(entry="동쪽정류장환급",op=">=",bound="1",value="200"),**kw)
        h=session()
        reject("E_FILTER_POLICY",lambda:WhereReview(EXE,LIB,WITNESS,*command(ROOM,ROOM.with_suffix(".examples")),
            tmp,image=FILTER,by_condition=True,writable=["not-a-function"]))
        reject("E_FILTER_EMPTY",lambda:request(h,[goal(bound="4")]))
        reject("E_DUPLICATE_CASE",lambda:request(h,[goal(),goal(op="=")]))
        h=session()
        reject("E_INTEGER",lambda:request(h,[goal(bound="1+2")]))
        reject("E_TOOL",lambda:request(h,[goal(entry="환급")]))
        reject("E_TOOL",lambda:request(h,[goal(op="<>")]))
        h=session(-1)
        reject("E_FILTER_TYPE",lambda:request(h,[goal(entry="조명")]))
        h=session()
        h.image=LIB
        reject("E_FILTER_IMAGE",lambda:request(h,[goal()]))
        h=session()
        with patch.object(h.engine,"run",return_value="성공([1])"):
            reject("E_FILTER_RESULT",lambda:request(h,[goal()]))
        h=session()
        ticket=request(h,[goal()])["후보"][0]
        protected=next(item for item in h.act(dict(tool="list"))["위치"] if not item[-1])
        change=dict(site=protected[0],old=protected[5],new="9")
        reject("E_FILTER_PROTECTED",lambda:h.act(dict(tool="edit",changes=[change])))
        reject("E_TOOL",lambda:h.act(dict(tool="apply",candidate=ticket["candidate"])))
        assert not h.destination.exists()
    return dict(compiler=digest(EXE),source=digest(RULE),image=digest(FILTER),differential=calls,
                copies=copies,rejections=denials,modelCalls=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    out=check()
    file=OUT/"checks.json"
    if "--record" in sys.argv:seal(file,out)
    assert read(file)==out
    print(out)
