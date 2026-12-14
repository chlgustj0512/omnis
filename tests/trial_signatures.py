"""Matched index versus compiler-supplied signatures. Use --live only on the bundled examples."""
from signature_cases import EXE,BEFORE,PRIOR,ROOT,OUT,TASKS,checked,digest,key,wire,json,sys,Path,freeze
from test_signatures import get,save
import trial_type_table as base
import trial_type_shapes as shapes
from trial_type_table import MODELS,SEEDS,model_trials,server,infer,random,check,unique
from unittest.mock import patch
from functools import lru_cache

FROZEN="85f11cd4239567720e035b0e4750649f70b3ac79c5fa6406af3b3aafe7e40adb"
ARMS=["index","signatures"]
def prepare():
    r=get("frozen")
    assert digest(OUT/"frozen.json")==FROZEN and wire(r)==wire(freeze())
    assert r["models"]==list(MODELS) and r["seeds"]==list(SEEDS) and r["arms"]==ARMS
    assert r["temperature"]==model_trials.OPTIONS["temperature"]
    fixtures={}
    for name,expected in r["programs"].items():
        p=TASKS/(name+".omni")
        uid=expected["uid"]
        docs={}
        for arm in ARMS:
            a=["layout",p.name,"--"+arm,uid]
            doc=json.loads(checked(EXE,*a,cwd=TASKS).stdout)
            assert doc["session"]==expected["session"] and doc["target"]==uid and doc["kept"]
            assert doc["types"]==expected["types"] and doc["rows"]==len(expected["rows"])
            docs[arm]=dict(doc=doc,args=a)
        menu=docs["signatures"]["doc"]
        observed=[]
        for _,_,_,t,x,ins in expected["rows"]:
            if [t,*ins]not in observed:observed.append([t,*ins])
        assert menu==dict(docs["index"]["doc"],format="omnis-signatures/1",signatures=observed)
        fixtures[name]=docs
    return dict(binary=digest(EXE),frozen=FROZEN,fixtures=fixtures)
@lru_cache(None)
def source():return get("questions")["fixtures"]
@lru_cache(None)
def cases():return [tuple(q[:2])for q in get("frozen")["questions"]]
def mapping(menu):
    types=dict(menu["types"]);labels={}
    for t,*a in menu["signatures"]:
        label=("상수 "+types[t] if not a else ("단항 "if len(a)==1 else"이항 ")+
               ",".join(types[n]for n in a)+" → "+types[t])
        labels.setdefault(label,set()).add((t,*a))
    return {label:(t,inputs)for label,values in labels.items()if len(values)==1 for t,*inputs in values}
@lru_cache(None)
def options(i):return mapping(source()[cases()[i][0]]["signatures"]["doc"])
def job(i,arm,model,seed,raw=None):
    if arm=="index":
        with patch.multiple(base,CASES=cases(),source=source):
            return base.job(i,arm,model,seed,raw)
    assert arm=="signatures"
    with patch.multiple(shapes,CASES=cases(),shapes=options):
        return shapes.job(i,"shapes",model,seed,raw)
def parse(i,arm,raw):
    try:
        check(type(raw)is str and 0<len(raw)<=1024)
        obj=json.loads(raw,object_pairs_hook=unique)
        check(type(obj)is dict and "value"in obj)
        v=obj["value"]
        check(type(v)is str and len(v)<=128 and all(c.isprintable()for c in v))
        if arm=="index":
            check(set(obj)=={"result","inputs","value"})
            t,a=obj["result"],obj["inputs"]
            valid=dict(source()[cases()[i][0]][arm]["doc"]["types"])
            check(type(a)is list and len(a)<=2 and all(type(x)is int and x in valid for x in [t,*a]))
        else:
            check(set(obj)=={"shape","value"} and type(obj["shape"])is str and obj["shape"]in options(i))
            t,a=options(i)[obj["shape"]]
        return [t,v,a]
    except (ValueError,RecursionError):return None
def collect(live=False):
    assert prepare()==get("questions")
    order=[[i,a,s]for i in range(len(cases()))for a in ARMS for s in SEEDS]
    random.Random(220362).shuffle(order)
    rows=[]
    def run(model,tag=None):
        folder=OUT/"trials"/model.replace(":","-")
        prior=json.loads((PRIOR/"trials"/folder.name/"request.json").read_bytes())
        if live:
            assert prior["modelDigest"]==tag
            folder.mkdir(exist_ok=True,parents=True)
        manifest=dict(model=model,modelDigest=prior["modelDigest"],frozen=FROZEN,order=order,
           code=digest(Path(__file__)),fixtures=digest(OUT/"questions.json"),
           prompts=key(wire([job(i,a,model,s)for i,a,s in order])))
        config=folder/"request.json";log=folder/"answers.jsonl"
        if not config.exists():
            assert live and not log.exists()
            config.write_bytes(wire(manifest).encode())
        assert config.read_bytes()==wire(manifest).encode()
        saved=[json.loads(line)for line in log.read_bytes().splitlines()]if log.exists()else[]
        cursor=0
        for j,(i,arm,s)in enumerate(order):
            attempts=[];raw=None
            for retry in (0,1):
                req=job(i,arm,model,s,raw);sig=key(wire(req));k=[i,arm,s,retry]
                if cursor<len(saved):entry=saved[cursor]
                else:
                    assert live
                    entry=dict(key=k,request=sig,reply=infer(req["messages"],s,model,req["format"]))
                    with log.open("ab")as file:file.write(wire(entry).encode()+b"\n")
                assert entry["key"]==k and entry["request"]==sig
                assert 0<entry["reply"]["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
                attempts.append(entry);cursor+=1;raw=entry["reply"]["answer"]
                if parse(i,arm,raw)is not None:break
            rows.append(dict(model=model,index=i,arm=arm,seed=s,attempts=attempts))
            if live and (j+1)%10==0:print(model,j+1,cursor,flush=True)
        assert cursor>=len(saved)
    if live:
        with server()as tags:
            for model in MODELS:run(model,tags[model])
    else:
        for model in MODELS:run(model)
    return rows
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--prepare"in sys.argv:save("questions",prepare());print("PASS",len(cases()))
    else:print("PASS",len(collect("--live"in sys.argv)))
