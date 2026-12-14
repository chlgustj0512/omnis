"""Lossless common signature projection over exact, complete, compiler-produced views."""
from test_typed_lookup import (ROOT,EXE,BEFORE,OUT,checked,get,save,read,Path,digest,wire,key,json,sys,
    tempfile,report,arguments,execute,negative,Counts,check)
from verify_layout import stable
from statistics import median
from hashlib import sha256
SOURCE=ROOT/"src/tools/정확한위치.omni"

def project(v,raw,require_repeat=True):
    argv,condition=arguments(v,raw)
    rows=[[pc,t,value,inputs]for pc,site,line,t,value,inputs in json.loads(v.raw)["rows"]]
    if not rows or (require_repeat and len(rows)==1):return argv,condition
    _,t,_,inputs=rows[0]
    if not all(row[1]==t and row[3]==inputs for row in rows):
        return argv,condition
    pcs=[row[0]for row in rows];tokens=[row[2]for row in rows]
    # No consecutive-index assumption. Each position travels exactly once.
    check([[pc,t,x,inputs]for pc,x in zip(pcs,tokens,strict=True)]==rows)
    new=["공통표","--arg",wire(v.stamp),"--arg",wire(pcs),"--arg",wire(tokens),
         "--arg",str(t),"--arg",wire(inputs),"--arg",argv[-1]]
    return (new if len(wire(new).encode())<len(wire(argv).encode())else argv),condition

def refuse(helper):
    rows=[]
    for stamp,pcs,tokens,kind,inputs,code in [
        ("other",[4],["x"],1,[],"E_SNAPSHOT"),("a",[],[],1,[],"E_ROW"),
        ("a",[4,5],["x"],1,[],"E_ROW"),("a",[4],["x","y"],1,[],"E_ROW"),
        ("a",[4,4],["x","x"],1,[],"E_ROW"),("a",[5,4],["x","y"],1,[],"E_ROW"),
        ("a",[4],["x"],0,[],"E_ROW"),("a",[4],["x"],1,[1,0],"E_ROW"),
        ("a",[4],["x"],1,[1,2,3],"E_ROW")]:
        args=[wire(stamp),wire(pcs),wire(tokens),str(kind),wire(inputs),'검색(stamp:"a",result:1,token:"x",inputs:[])']
        actual=checked(EXE,"run",helper,"공통표",*[w for a in args for w in ("--arg",a)]).stdout.decode().strip()
        assert actual=='실패("'+code+'")'
        rows.append(code)
    return rows
def aggregate(samples):
    groups={}
    for key in ("rows","auto"):
        items=[r for r in samples if r["path"]==key]
        assert len(items)==6 and [i["order"]for i in items].count(0)==3
        groups[key]=dict(ms=round(median(x["ms"]for x in items),3),maxBytes=max(x["peakWorkingSet"]for x in items))
    return groups
def by_size(v,raw):
    return project(v,raw,False)

def run(w,repeat=False,selector=project):
    helper=w/"정확한위치.obc";old=w/"prior.obc";plain=get("typed-lookup")
    checked(EXE,"build",SOURCE,helper);checked(BEFORE,"build",SOURCE,old)
    assert digest(helper)==digest(old) and negative(w,helper)==plain["negative"]
    cases=[];costs=Counts()
    for c in plain["cases"]:
        doc=get("operand-view")["views"][c["name"]];v=report(doc)
        cmd=wire([v.stamp,*c["query"]])
        assert c["stamp"]==v.stamp and c["request"]==costs(cmd)
        samples=[];arms={}
        for i in range(6 if repeat else 1):
            order=[("rows",arguments),("auto",selector)]
            if (i+c["index"])%2:order.reverse()
            for j,(name,route)in enumerate(order):
                receipt,perf,local=execute(v,cmd,helper,route)
                assert receipt==c["reply"]
                result=dict(call=local["request"][2],bytes=len(wire(local).encode()),internal=costs(wire(local)),
                            complete=costs(wire(dict(snapshot=doc,request=cmd,local=local,receipt=receipt))))
                assert result==arms.setdefault(name,result)
                samples.append(dict(round=i,path=name,order=j,**perf))
        assert arms["rows"]["complete"]==c["complete"] and arms["rows"]["internal"]==c["internalHandoff"]
        if repeat:arms.update(samples=samples,timing=aggregate(samples))
        cases.append(dict(index=c["index"],name=c["name"],**arms))
    assert any(r["auto"]["call"]=="공통표"for r in cases)
    return dict(binary=digest(EXE),source=digest(SOURCE),image=digest(helper),modelCalls=0,
                errors=refuse(helper),cases=cases)
def verify(w,name="repeated"):
    recorded=get(name)
    for c in recorded["cases"]:
        samples=c.pop("samples");assert aggregate(samples)==c.pop("timing")
    assert run(w,selector=by_size if name=="projected" else project)==recorded
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        if "--record"in sys.argv:
            result=run(Path(d),True);save("repeated",result)
            print("PASS",sum(c["auto"]["call"]=="공통표"for c in result["cases"]))
        else:verify(Path(d));print("PASS")
