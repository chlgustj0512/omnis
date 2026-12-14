"""Identical language/model boundary, two Omnis back ends. New prompts run only
on disposable fixtures. No interpreted program, path or identifier comes from a model.
"""
import re,subprocess
from time import perf_counter
from collections import Counter
from statistics import median
from test_list_edit import EXE,BEFORE,PRIOR,ROOT,OUT,tempfile,Path,save,get,read,digest,patch,json,sys,checked
from verify_layout import stable
from list_history import context
from review_fold_file import sample
from operand_lookup import wire,key
from review_value_pairs import Counts,small
import review_value_pairs as pairs
import trial_list_edit as live

def command(folder,doc,values,name,choice,mode):
    p,rev,uid=doc;before=p.read_bytes()
    out=folder/"verified.ons";log=[];measures=[];receipt={};output=None;request=[]
    def call(args):
        rc,stdout,stderr,performance=sample([EXE,*args])
        measures.append(performance)
        response=(stdout or stderr).decode().strip().replace(str(p),p.name).replace(str(out),out.name)
        log.extend([[EXE.name,*small(args)],response])
        if rc:
            assert rc==2 and not stdout and not out.exists(),(rc,args,response)
            match=re.search(r"\] (E_[A-Z_]+):",response)
            assert match is not None and match[1] in ("E_MISSING","E_MULTIPLE","E_PRIOR","E_INDEX")
            return match[1]
        assert not stderr
        return json.loads(stdout)
    status="invalid" if choice is None else "hold"
    if choice:
        old,new,*at=choice
        assert type(old)is int and type(new)is int and old!=new and len(at)<=1
        args=[uid,str(old),str(new)]+(["--at",str(at[0])]if at else [])
        request=["one",rev,*args]
        assert not out.exists()
        if mode!="direct":
            result=call(["preview-item",p,rev,*args])
            assert not out.exists() and p.read_bytes()==before
        if mode=="direct" or (mode=="confirm"and type(result)is dict):
            guard=["--expect",result["revision"]]if mode=="confirm"else []
            committed=call(["replace-item",p,rev,out,*args,*guard])
            if guard:assert committed==result
            result=committed
        if at:
            i=at[0]-1
            goal="E_INDEX"if i>=len(values)else "E_PRIOR"if values[i]!=old else "applied"
        else:
            goal="E_MULTIPLE"if values.count(old)>1 else "applied"if old in values else "E_MISSING"
            i=values.index(old)if old in values else None
        if type(result)is str:
            status=result;assert status==goal
        else:
            status="applied";receipt=result
            assert goal==status and receipt["revision"]!=rev
            assert receipt==dict(revision=result["revision"],id=uid,position=i+1,old=str(old),new=str(new))
            expected=list(values);expected[i]=new
            if mode!="preview":
                changed=read(out);source=json.loads(before)
                source["revision"]=receipt["revision"]
                selected,=[n for n in source["nodes"]if n["id"]==uid]
                atom=["integer",str(abs(new))]
                selected["attributes"]["value"][2][i]=atom if new>=0 else ["unary","-",atom]
                assert changed==source
                output=call(["go",out,name]);assert output==expected
    assert p.read_bytes()==before and out.exists()==(status=="applied" and mode!="preview")
    return dict(selection=[["select",p.name,name],dict(revision=rev,id=uid)],request=request,
        receipt=dict(status=status,**receipt),internal=log,timings=measures,
        output=key(wire(output))if output is not None else None)

def messages(row,job):
    prior=None;trace=[];n=0
    for step in row["attempts"]:
        req=job(row["index"],row["model"],row["seed"],prior)
        prior=step["reply"]["answer"];trace.extend([req,prior])
        n+=step["reply"]["input"]+step["reply"]["output"]
    return trace,n

def elapsed(steps):
    return dict(ms=round(median(x["ms"]for x in steps),3),
          peakWorkingSet=max((t["peakWorkingSet"]for x in steps for t in x["timings"]),default=0),
          processes=sum(len(x["timings"])for x in steps))
def score(steps):
    return dict(**pairs.totals(steps),**elapsed(steps))
def run(w):
    reference=get("paired")
    assert stable(reference)==stable(dict(read(PRIOR/"paired.json"),binary=digest(EXE)))
    count=Counts();docs={}
    for name in ("소량","재고","장부"):
        folder=w/name;folder.mkdir()
        with context():records,values=pairs.prepare(folder,name,None)
        docs[name]=(records["omnis"],values)
    jobs=pairs.collect()
    fresh=live.collect()
    assert digest(OUT/"tasks.json")=="0523a2e1ef48d9a2bed992630c9a2eafed5ace53cac13635b3cf776e30d6ce53"
    assert len(jobs)==24 and len(fresh)==48
    rows=[];detail=[]
    previous=[v for v in reference["rows"]if v["lang"]=="omnis"]
    for j,entry in enumerate(jobs+fresh):
        trial=j>=len(jobs)
        i=entry["index"];choice=entry["choice"]
        if trial:
            name,_,target,goal=live.QUESTIONS[i]
            modes=["preview"]
        else:
            name,_,a,b=pairs.QUESTIONS[i];target=[a,b]
            goal=previous[j]["expected"]
            modes=["direct","confirm"] if j%2==0 else ["confirm","direct"]
        transcript,tokens=messages(entry,live.job if trial else pairs.job)
        for mode in modes:
            folder=w/f"case{j}-{mode}";folder.mkdir()
            start=perf_counter()
            r=command(folder,*docs[name],name,choice,mode)
            ms=round((perf_counter()-start)*1000,3)
            status=r["receipt"]["status"]
            correct=choice==(target or []) and status==goal
            common=[*r["selection"],*transcript,r["request"]]
            data=dict(index=i,model=entry["model"],seed=entry["seed"],choice=choice,mode=mode,
                correct=correct,expected=goal,ms=ms,attempts=len(entry["attempts"]),modelTokens=tokens,
                visible=count(wire([*common,r["receipt"]])),command=count(wire(r["request"]))if choice else count(""),
                transport=count(wire([*common,*r["internal"],r["receipt"]])),**r)
            if trial:
                data.update(proposed=status=="applied",wrongProposal=status=="applied" and not correct)
                detail.append(data)
            else:
                for k in ("index","model","seed","choice","correct","expected","attempts","modelTokens",
                          "command","visible","selection","request","receipt","output"):
                    assert data[k]==previous[j][k],(k,data[k],previous[j][k])
                rows.append(data)
    groups={lang:[r for r in reference["rows"]if r["lang"]==lang] for lang in pairs.LANGS}
    for mode in ("direct","confirm"):groups[mode]=[r for r in rows if r["mode"]==mode]
    def rollup(items):
        return dict(**score(items),proposals=sum(x["proposed"]for x in items),
            wrongProposals=sum(x["wrongProposal"]for x in items),
            calls=sum(x["attempts"]for x in items),invalid=sum(x["choice"]is None for x in items))
    return dict(binary=digest(EXE),rows=rows,fresh=detail,answers=digest(OUT/"paired.json"),
        comparison={k:score(v)for k,v in groups.items()},
        changes={k:score([r for r in v if r["expected"]=="applied"])for k,v in groups.items()},
        sizes={k:{name:score([r for r in v if r["selection"][0][2]==name])for name in docs}for k,v in groups.items()},
        trials={m:rollup([r for r in detail if m=="both"or r["model"]==m])for m in (*live.MODELS,"both")})
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    if "--record"in sys.argv:save("comparison",r)
    assert stable(get("comparison"))==stable(r)
    for group in ("comparison","changes","trials"):
        for k,v in r[group].items():
            print(group,k,v["correct"],v.get("wrongProposals"),v["processes"],
              v["includingSubprocess"]["o200k_base"]["perCorrect"],v["ms"],v["peakWorkingSet"])
