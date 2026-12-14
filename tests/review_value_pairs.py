"""Same model choices for every adapter. In temporary copies, allow only a single
nonnegative integer replacement. Count both abstract requests and CLI traffic.
"""
import ast,subprocess
from trial_value_pairs import QUESTIONS,collect,job,parse,MODELS,SEEDS
from test_signatures import EXE,BEFORE,ROOT,OUT,get,save,Path,checked,digest,patch,json,sys,tempfile
from signature_cases import TASKS,wire,key
from verify_layout import stable
from test_signature_queries import Counts,small
from review_fold_file import sample
from types import SimpleNamespace
from time import perf_counter
import operand_delta as delta
LANGS=("plain","typed","omnis")

def prepare(folder,name,helper):
    src=TASKS/(name+".omni")
    assert digest(src)==get("frozen")["programs"][name]["file"]
    data=folder/"base.ons"
    checked(EXE,"pack",data,src)
    orig=json.loads(data.read_bytes())
    site,=[d for d in orig["nodes"]if d["kind"]=="return"]
    values=json.loads(checked(EXE,"go",data,name).stdout)
    assert all(type(v)is int for v in values)
    docs={"omnis":(data,orig["revision"],site["id"])}
    for k in ("plain","typed"):
        text=f"def {name}(){' -> list[int]' if k=='typed'else ''}:\n    return {wire(values)}\n\nprint({name}())\n"
        p=folder/(k+".py");p.write_bytes(text.encode())
        assert json.loads(checked(Path(sys.executable),"-I","-S","-X","utf8",p).stdout)==values
        docs[k]=(p,digest(p),name)
    return docs,values
def act(folder,helper,doc,values,name,choice,lang):
    p,rev,uid=doc
    saved=digest(p);trace=[];timings=[];output=None
    def call(exe,*args):
        rc,out,err,perf=sample([exe,*args])
        assert rc==0 and not err,(args,err)
        trace.extend([[exe.name,*small(args)],out.decode().strip()])
        timings.append(perf)
        return SimpleNamespace(stdout=out)
    receipt={};status="invalid";request=[]
    if choice is not None:
        old,new=choice
        request=["one",rev,uid,str(old),str(new)]
        if lang=="omnis":
            with patch.multiple(delta,EXE=EXE,checked=call):
                try:
                    updated,receipt=delta.candidate(folder,p,helper,wire(request))
                except ValueError as err:
                    assert str(err)in ('실패("E_MISSING")','실패("E_MULTIPLE")'),str(err)
                    status=json.loads(str(err)[3:-1])
                else:
                    dest=folder/"verified.ons";dest.write_bytes(updated)
                    output=json.loads(call(EXE,"go",dest,name).stdout);status="applied"
        else:
            # Do the same check in memory using an actual Python AST and source span.
            raw=p.read_bytes();assert key(raw.decode())==rev
            tree=ast.parse(raw);fn=tree.body[0]
            assert fn.name==uid==name and len(fn.body)==1 and isinstance(fn.body[0],ast.Return)
            items=fn.body[0].value.elts
            assert [v.value for v in items]==values
            hits=[(i,x) for i,x in enumerate(items) if x.value==old]
            if len(hits)!=1:status="E_MULTIPLE" if hits else"E_MISSING"
            else:
                i,x=hits[0];line=raw.splitlines(True)[x.lineno-1]
                assert x.lineno==x.end_lineno and line[x.col_offset:x.end_col_offset]==str(old).encode()
                lines=raw.splitlines(True)
                lines[x.lineno-1]=line[:x.col_offset]+str(new).encode()+line[x.end_col_offset:]
                fresh=b"".join(lines);x.value=new
                assert ast.dump(ast.parse(fresh))==ast.dump(tree)
                dest=folder/"verified.py";dest.write_bytes(fresh)
                output=json.loads(call(Path(sys.executable),"-I","-S","-X","utf8",dest).stdout)
                status="applied"
                receipt=dict(revision=digest(dest),id=name,position=i+1,old=str(old),new=str(new))
        if values.count(old)==1:
            expected=list(values);pos=expected.index(old);expected[pos]=new
            assert status=="applied" and receipt["position"]==pos+1 and output==expected
        else:assert status==("E_MULTIPLE"if old in values else"E_MISSING")and output is None
    assert digest(p)==saved
    # The common tool boundary includes the exact revision, target address and receipt.
    # Keep the controlled internal subprocess calls separate.
    answer=dict(status=status,**receipt)
    return dict(selection=[["select",p.name,name],dict(revision=rev,id=uid)],request=request,
                receipt=answer,internal=trace,timings=timings,output=key(wire(output))if output is not None else None)
def totals(records):
    n=sum(v["correct"]for v in records)
    change=sum(v["correct"] and v["receipt"]["status"]=="applied"for v in records)
    def cost(k):
        t=sum(k(v)for v in records)
        return dict(total=t,perCorrect=round(t/n,2)if n else None)
    def split(k):
        return {codec:cost(lambda v:v[k][codec]) for codec in ("o200k_base","cl100k_base","qwen")}
    return dict(tasks=len(records),correct=n,changes=change,holds=n-change,
          retries=sum(v["attempts"]-1 for v in records),model=cost(lambda v:v["modelTokens"]),
          visible=split("visible"),includingSubprocess=split("transport"),command=split("command"))
def run(w):
    entries=collect();assert len(entries)==len(QUESTIONS)*len(SEEDS)*len(MODELS)==24
    setup={};helper=w/"helper.obc";checked(EXE,"build",delta.SOURCE,helper)
    count=Counts();rows=[]
    for name in dict.fromkeys(x[0]for x in QUESTIONS):
        folder=w/name;folder.mkdir();setup[name]=prepare(folder,name,helper)
    for j,r in enumerate(entries):
        i,model,seed,q=[r[k]for k in ("index","model","seed","choice")]
        name,prompt,a,b=QUESTIONS[i]
        docs,values=setup[name]
        goal="applied"if values.count(a)==1 else"E_MULTIPLE"if a in values else"E_MISSING"
        messages=[];last=None;tokens=0
        for n,step in enumerate(r["attempts"]):
            assert n==0 or parse(last)is None
            req=job(i,model,seed,last);last=step["reply"]["answer"]
            messages.extend([req,last]);tokens+=step["reply"]["input"]+step["reply"]["output"]
        comparison=[]
        for lang in LANGS[j%3:]+LANGS[:j%3]:
            dest=w/f"{j}-{lang}";dest.mkdir()
            start=perf_counter();result=act(dest,helper,docs[lang],values,name,q,lang)
            ms=round((perf_counter()-start)*1000,3)
            reply=result["receipt"];hit=q==[a,b] and reply["status"]==goal
            comparison.append((hit,reply["status"],result["output"]))
            common=[*result["selection"],*messages,result["request"]]
            rows.append(dict(index=i,seed=seed,model=model,lang=lang,choice=q,attempts=len(r["attempts"]),
               correct=hit,expected=goal,modelTokens=tokens,ms=ms,visible=count(wire([*common,reply])),
               command=count(wire(result["request"]))if q is not None else count(""),
               transport=count(wire([*common,*result["internal"],reply])),**result))
        assert len(set(comparison))==1
    def group(k):return [r for r in rows if r["lang"]==k]
    return dict(binary=digest(EXE),modelCalls=sum(len(r["attempts"])for r in entries),rows=rows,
        summary={k:totals(group(k))for k in LANGS},
        changesOnly={k:totals([v for v in group(k)if v["expected"]=="applied"])for k in LANGS})
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    if "--record"in sys.argv:save("paired",r)
    assert stable(r)==stable(get("paired"))
    print("PASS",r["modelCalls"])
    for group in ("summary","changesOnly"):
        for lang,v in r[group].items():print(lang,v["correct"],v["tasks"],v["retries"],v["model"],v["visible"]["o200k_base"],v["includingSubprocess"]["o200k_base"])
