"""Local candidate only. Only fixed toy fixtures here are actually executed."""
from test_operand_view import ROOT,EXE,BEFORE,checked,digest,get,save,Path,tempfile,sys,json,pin,fixed_id,wire
from operand_lookup import check,unique
from review_restore import Counts
from review_fold_file import sample
import re
SOURCE=ROOT/"src/tools/정수한칸.omni"
def natural(text):
    check(type(text)is str and re.fullmatch(r"0|[1-9][0-9]{0,140}",text))
    return int(text)
def candidate(folder,source,helper,raw):
    """Use immutable input bytes; never treat an OBC instruction offset as a source ID."""
    check(type(raw)is str and len(raw)<=1024)
    cmd=json.loads(raw,object_pairs_hook=unique)
    check(type(cmd)is list and len(cmd)==5 and cmd[0]=="one")
    _,revision,uid,old,new=cmd
    a,b=natural(old),natural(new)
    original=source.read_bytes()
    doc=json.loads(original,object_pairs_hook=unique)
    check(doc["revision"]==revision)
    found=[n for n in doc["nodes"]if n["id"]==uid]
    check(len(found)==1 and found[0]["kind"]=="return")
    value=found[0]["attributes"]["value"]
    check(value[:2]==["list","list<integer>"]and len(value)==3)
    check(type(value[2])is list and 0<len(value[2])<=128)
    items=[]
    for x in value[2]:
        check(type(x)is list and len(x)==2 and x[0]=="integer")
        items.append(natural(x[1]))
    argv=["run",helper,"한곳","--arg",wire(items),"--arg",old,"--arg",new]
    reply=checked(EXE,*argv).stdout.decode().strip()
    if not reply.startswith("성공("):
        check(reply in ('실패("E_MISSING")','실패("E_MULTIPLE")','실패("E_SAME")'))
        raise ValueError(reply)
    values=json.loads(reply[3:-1])
    check(items.count(a)==1 and a!=b and type(values)is list and all(type(x)is int for x in values))
    at=items.index(a)
    check(values==items[:at]+[b]+items[at+1:])
    value[2][at]=["integer",new]
    with tempfile.TemporaryDirectory(dir=folder)as tmp:
        src=Path(tmp)/"base.ons";src.write_bytes(original)
        dest=Path(tmp)/"candidate.ons"
        # The installed patch path validates revision, package, types, and all references.
        ops=["patch",src,revision,dest,uid,"value",wire(values)]
        fresh=checked(EXE,*ops).stdout.decode().strip()
        result=dest.read_bytes()
        check(fresh!=revision)
        doc["revision"]=fresh
        check(json.loads(result,object_pairs_hook=unique)==doc and original==src.read_bytes()==source.read_bytes())
        checked(EXE,"build",dest,Path(tmp)/"candidate.obc")
    return result,dict(revision=fresh,id=uid,position=at+1,old=old,new=new)
def run(w):
    helper=w/"helper.obc";prior=w/"prior.obc"
    checked(EXE,"build",SOURCE,helper)
    checked(BEFORE,"build",SOURCE,prior)
    assert prior.read_bytes()==helper.read_bytes()
    tests=[("한곳",["[]","0","1"],'실패("E_MISSING")'),
        ("한곳",["[1,2,1]","1","7"],'실패("E_MULTIPLE")'),
        ("한곳",["[1,2,1]","2","2"],'실패("E_SAME")'),
        ("고른곳",["[1,2,1]","2","1","9"],'실패("E_PRIOR")'),
        ("고른곳",["[1,2,1]","0","1","9"],'실패("E_INDEX")'),
        ("고른곳",["[1,2,1]","4","1","9"],'실패("E_INDEX")'),
        ("고른곳",["[1,2,1]","3","1","9"],'성공([1, 2, 9])'),
        ("한곳",["[0,-2,1]","-2",str(10**80)],f'성공([0, {10**80}, 1])')]
    for name,args,expect in tests:
        for tool in (BEFORE,EXE):
            r=checked(tool,"run",helper,name,*[s for arg in args for s in ("--arg",arg)])
            assert r.stdout.decode().strip()==expect
    cases={};cost=Counts()
    for tag,p in get("controls")["cases"].items():
        path=w/(tag+".omni");src=w/(tag+".ons");out=w/(tag+"-candidate.ons")
        path.write_bytes(pin(p["source"],tag,1,True).encode());checked(EXE,"pack",src,path)
        assert digest(src)==p["omnis"]["before"]
        rev=json.loads(src.read_bytes())["revision"];uid=fixed_id(tag+"/1/1-2")
        cmd=["one",rev,uid,str(p["original"]),str(p["replacement"])]
        result,receipt=candidate(w,src,helper,wire(cmd))
        out.write_bytes(result)
        assert digest(out)==p["omnis"]["after"] and receipt["position"]==p["index"]+1
        assert checked(EXE,"go",out,"조사").stdout==checked(BEFORE,"go",out,"조사").stdout
        bad=[[0,"write"],[1,"0"*64],[2,fixed_id(tag+"/1/1")],[2,fixed_id(tag+"/1/1-1")],
             [3,"777"],[3,"1000"],[3,True],[3,777],[3,"01"],[3,"+1"],[4,cmd[3]],[4,"1+1"],[4,"9"*142]]
        for index,val in bad:
            row=cmd.copy();row[index]=val
            try:candidate(w,src,helper,wire(row))
            except ValueError:pass
            else:raise AssertionError(row)
        assert digest(src)==p["omnis"]["before"]
        cases[tag]=dict(command=cmd,receipt=receipt,before=digest(src),after=digest(out),
            request=cost(wire(cmd)),roundTrip=cost(wire([cmd,receipt])),refused=len(bad))
    return dict(binary=digest(EXE),program=digest(SOURCE),helper=digest(helper),examples=len(tests),cases=cases)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("delta",r)
    print("PASS",[(tag,c["request"])for tag,c in r["cases"].items()])
