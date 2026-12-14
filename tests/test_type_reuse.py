"""Replay sealed model replies through a per-session cache on single-source fixtures.
The cache never answers a location. Only --find on the current source can do that.
"""
from test_type_table import ROOT,OUT,EXE,checked,digest,get,save,json,sys,tempfile,Path
from typed_questions import TASKS,CASES
from test_native_find import args
from operand_lookup import wire,key,check
from review_restore import Counts
from review_type_table import summary
import trial_type_table as base
import trial_type_shapes as shapes
from collections import defaultdict


class Session:
    """Bound to one immutable binary, one test model, arm and seed."""
    def __init__(self):
        self.cache={}
        self.binary=digest(EXE)
    def prepare(self,path,mode,uid):
        check(self.binary==digest(EXE))
        check(path.suffix==".omni" and mode in ("operands","index"))
        route=(path.resolve(),mode,uid)
        identity=digest(path)
        prev=self.cache.get(route)
        if prev and prev[0]==identity:
            check(key(prev[1])==prev[2])
            return json.loads(prev[1]),[["reuse",prev[2]]],True
        a=["layout",path.name,"--"+mode,uid]
        doc=json.loads(checked(EXE,*a,cwd=path.parent).stdout)
        check(digest(path)==identity and doc["target"]==uid and "lockSha256"not in doc)
        if mode=="operands":check(doc["sourceTextSha256"]==identity)
        raw=wire(doc)
        self.cache[route]=(identity,raw,key(raw))
        return doc,[a,doc],False

def invalidate(w):
    info=base.source()["연산"];uid=info["index"]["doc"]["target"]
    source=TASKS/"연산.omni";p=w/source.name
    p.write_bytes(source.read_bytes());c=Session()
    a,_,hit=c.prepare(p,"operands",uid);assert not hit
    stamp=key(wire(a))
    b,_,hit=c.prepare(p,"operands",uid);assert hit and b==a
    b["rows"].clear()
    assert c.prepare(p,"operands",uid)[0]==a
    ix,_,hit=c.prepare(p,"index",uid);assert not hit and ix["session"]==stamp
    p.write_bytes(source.read_bytes().replace(b"(42 +",b"(43 +"))
    assert digest(p)!=digest(source)
    checked(EXE,"layout",p,"--find",uid,stamp,"1","[]","42",fail="E_SNAPSHOT")
    new,_,hit=c.prepare(p,"operands",uid);assert not hit and new!=a
    next_index,_,hit=c.prepare(p,"index",uid)
    assert not hit and key(wire(new))==next_index["session"]!=stamp
    assert json.loads(checked(EXE,"layout",p,"--find",uid,next_index["session"],"1","[]","43").stdout)["pc"]==6
    return dict(prior=stamp,current=next_index["session"],oldQuery="E_SNAPSHOT",currentPC=6)

def run(w):
    c=Counts();sessions={};audit=[];groups=defaultdict(list)
    logs=get("ai")["rows"]+get("shapes")["rows"]
    for r in logs:
        i,arm,model,seed=r["index"],r["arm"],r["model"],r["seed"]
        group=(model,arm,seed)
        if group not in sessions:sessions[group]=Session()
        impl=shapes if arm=="shapes"else base
        which="index"if arm=="index"else"operands"
        name=CASES[i][0];ref=base.source()[name];info=ref[which]
        source=TASKS/(name+".omni");uid=info["args"][-1]
        assert digest(source)==ref["file"]
        doc,hdr,hit=sessions[group].prepare(source,which,uid)
        assert doc==info["doc"]
        stamp=key(wire(doc))if which=="operands"else doc["session"]
        transcript=[];raw=None
        for rec in r["attempts"]:
            job=impl.job(i,arm,model,seed,raw)
            assert key(wire(job))==rec["request"]
            raw=rec["reply"]["answer"]
            transcript.extend([job,raw])
        q=impl.parse(i,raw)
        assert q==r["choice"]
        if q is not None:
            a=["layout",source.name,"--find",uid,stamp,*args(q)]
            result=json.loads(checked(EXE,*a,cwd=source.parent).stdout)
            transcript.append(a)
        else:result=dict(status="invalid")
        assert result==r["returned"]
        transcript.append(result)
        assert c(wire([info["args"],doc,*transcript]))==r["transport"]
        reduced=c(wire([*hdr,*transcript]))
        if not hit:assert reduced==r["transport"]
        groups[arm].append(dict(r,transport=reduced))
        audit.append(dict(index=i,model=model,arm=arm,seed=seed,hit=hit,receipt=key(wire(result)),transport=reduced))
    assert len(sessions)==12 and all(len(v.cache)==6 and v.binary==digest(EXE) for v in sessions.values())
    totals={}
    for arm,items in groups.items():
        a=summary(items)
        old=get("shapes" if arm=="shapes"else "ai")["summary"][arm]["both"]
        assert dict(a,transport=old["transport"])==old
        totals[arm]=a
    assert sum(r["hit"]for r in audit)==120
    return dict(binary=digest(EXE),sessions=len(sessions),trials=audit,summary=totals,
                hits=120,fresh=72,stale=invalidate(w),newModelCalls=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    if "--record"in sys.argv:save("reuse",r)
    assert r==get("reuse")
    for k,v in r["summary"].items():print(k,v["transport"]["o200k_base"])
