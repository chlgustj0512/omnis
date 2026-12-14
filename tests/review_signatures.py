"""Score raw replies, cross-check old transport without changing the prompt and
replay multiple independent queries for the same revision as a single transaction.
The optional list edits are deterministic tests on copies of known fixtures.
"""
from test_signatures import EXE,BEFORE,ROOT,OUT,get,save,Path,checked,digest,patch,json,sys,tempfile
from trial_signatures import (collect,cases,job,parse,ARMS,MODELS,SEEDS,source,options,mapping)
from signature_cases import EDIT,TASKS
from test_signature_queries import answer,batch,invoke,wire,key,Counts,args,fetch,median
from review_type_table import summary
import review_type_table as scoring
from collections import defaultdict
from verify_layout import stable
import operand_delta as delta
import ast,subprocess
def tally(rows,gold):
    with patch.object(scoring,"GOLD",gold):
        return {arm:{m:summary([r for r in rows if r["arm"]==arm and (m=="both"or r["model"]==m)])
                  for m in ("both",*MODELS)}for arm in ARMS}
def old_menu(full):
    shapes=[]
    for _,_,_,ty,_,a in full["rows"]:
        if [ty,*a]not in shapes:shapes.append([ty,*a])
    return mapping(dict(types=full["types"],signatures=shapes))
def condensed(rows,transcripts,count):
    # Same model, seed, strategy and immutable revision for each group.
    groups=defaultdict(list)
    for k,r in enumerate(rows):
        groups[r["arm"],r["model"],r["seed"],cases()[r["index"]][0]].append(k)
    totals=defaultdict(list)
    for (arm,model,seed,name),keys in groups.items():
        initial=source()[name][arm]
        a=initial["args"];uid=a[-1];s=initial["doc"]["session"]
        menu=invoke("layout",TASKS/a[1],"--"+arm,uid)
        assert menu==initial["doc"]
        journal=[a,menu];queries=[];answers=[];indices=[]
        for k in keys:
            r=rows[k]
            journal.extend(transcripts[k])
            if r["choice"]is not None:
                queries.append(r["choice"]);answers.append(r["returned"]);indices.append(r["index"])
            else:journal.append(r["returned"])
        cli=None
        if queries:
            send=["layout",a[1],"--find-many",uid,s,*batch(queries)]
            reply,cli=fetch(EXE,["layout",TASKS/a[1],*send[2:]])
            assert reply==dict(format="omnis-find-many/1",session=s,target=uid,results=answers)
            journal.extend([send,reply])
        totals[arm].append(dict(model=model,seed=seed,name=name,ordered=[rows[i]["index"] for i in keys],
                sent=indices,cli=cli,transport=count(wire(journal)),fingerprint=key(wire(journal))))
    return dict(totals)
def rollup(records,total,field="transport"):
    costs={}
    for tokenizer in ("o200k_base","cl100k_base","qwen"):
        n=sum(item[field][tokenizer]for item in records)
        costs[tokenizer]=dict(total=n,perCorrect=round(n/total,2)if total else None)
    return costs
def trial():
    raw=collect()
    assert len(raw)==len(ARMS)*len(MODELS)*len(SEEDS)*len(cases())==160
    assert len({(r["model"],r["index"],r["arm"],r["seed"])for r in raw})==160
    count=Counts();gold=[r[2:]for r in get("frozen")["questions"]]
    full={};rows=[];conversations=[]
    for entry in raw:
        i,arm,model,seed=[entry[k]for k in ("index","arm","model","seed")]
        name=cases()[i][0];info=source()[name][arm];a=info["args"];uid=a[-1]
        p=TASKS/a[1];head,initial=fetch(EXE,["layout",p,*a[2:]])
        assert head==info["doc"]
        if name not in full:full[name]=invoke("layout",p,"--operands",uid)
        doc=full[name]
        assert head["session"]==key(wire(doc))and old_menu(doc)==options(i)
        dialogue=[];last=None;tokens=0;ms=0
        for j,step in enumerate(entry["attempts"]):
            if j:assert j==1 and parse(i,arm,last)is None
            req=job(i,arm,model,seed,last);assert key(wire(req))==step["request"]
            reply=step["reply"];last=reply["answer"]
            dialogue.extend([req,last]);tokens+=reply["input"]+reply["output"];ms+=reply["ms"]
        conversations.append(dialogue)
        q=parse(i,arm,last);expected=gold[i][:3];truth=answer(doc,expected)
        assert truth.get("pc",truth.get("reason"))==gold[i][3]
        tail=[];query=[];perf=None
        if q is None:
            assert len(entry["attempts"])==2
            actual=dict(status="invalid");outcome="invalid"
        else:
            query=["layout",a[1],"--find",uid,head["session"],*args(q)]
            actual,perf=fetch(EXE,["layout",p,*query[2:]])
            assert answer(doc,q)==actual
            tail.append(query)
            if q==expected:
                assert truth==actual
                outcome="found"if"pc"in actual else"hold"
            else:outcome="wrong"if"pc"in actual else"wrongQuery"
        tail.append(actual)
        new=[a,head,*dialogue,*tail]
        # A direct counterfactual using precisely the same model transcript.
        old=[["layout",a[1],"--operands",uid],doc,*dialogue,*tail]if arm=="signatures"else new
        rows.append(dict(**entry,choice=q,returned=actual,outcome=outcome,modelTokens=tokens,modelMs=round(ms,2),
                 context=count(wire(head)),command=count(wire(query))if query else count(""),
                 transport=count(wire(new)),prior=count(wire(old)),initial=initial,search=perf))
    totals=tally(rows,gold)
    groups=condensed(rows,conversations,count)
    costs={}
    for arm in ARMS:
        selected=[r for r in rows if r["arm"]==arm]
        assert len(groups[arm])==32 and sum(len(v["ordered"])for v in groups[arm])==80
        ok=totals[arm]["both"]["correct"]
        costs[arm]=dict(previous=rollup(selected,ok,"prior"),direct=rollup(selected,ok),
                       grouped=rollup(groups[arm],ok),batchCommands=sum(bool(g["sent"])for g in groups[arm]))
    return dict(binary=digest(EXE),questions=digest(OUT/"questions.json"),rows=rows,summary=totals,groups=groups,costs=costs)

def change_tests(w,results):
    count=Counts();runs={}
    helper=w/"edit.obc";checked(EXE,"build",delta.SOURCE,helper)
    for name,(old,new) in EDIT.items():
        i,=[i for i,(tag,_)in enumerate(cases())if tag==name and get("frozen")["questions"][i][3]==str(old)]
        root=w/name;root.mkdir()
        src=TASKS/(name+".omni");pkg=root/"base.ons"
        checked(EXE,"pack",pkg,src);obj=json.loads(pkg.read_bytes());before=digest(pkg)
        values=json.loads(checked(EXE,"go",pkg,name).stdout)
        assert values.count(old)==1 and new not in values
        pos=values.index(old);expected=values.copy();expected[pos]=new
        # Plain and annotated Python. This is logic-level parity on the same
        # single edit, not a claim of type- or identity-equivalence.
        controls={}
        for anno in (""," -> list[int]"):
            text=f"def {name}(){anno}:\n    return {wire(values)}\n"
            module=ast.parse(text);ret=module.body[0].body[0].value
            assert [e.value for e in ret.elts]==values
            node,=[x for x in ret.elts if x.value==old]
            a,b=node.col_offset,node.end_col_offset
            lines=text.encode().splitlines(True)
            assert lines[1][a:b]==str(old).encode()
            lines[1]=lines[1][:a]+str(new).encode()+lines[1][b:]
            changed=b"".join(lines).decode()
            node.value=new
            assert ast.dump(ast.parse(changed))==ast.dump(module)
            for code,want in [(text,values),(changed,expected)]:
                p=root/"control.py";p.write_bytes((code+f"print({name}())\n").encode())
                assert json.loads(subprocess.check_output([sys.executable,"-I","-S","-X","utf8",p]))==want
            controls["typed"if anno else"plain"]=dict(full=count(text),literals=count(wire(values)),
                delta=count(wire(["replace",key(text),2,a,b,old,new])),source=text)
        runs[name]=dict(question=i,old=old,new=new,controls=controls,tests=[])
        for row in results["rows"]:
            if row["index"]!=i:continue
            r=row["returned"];picked=row["choice"]
            test=dict(model=row["model"],seed=row["seed"],arm=row["arm"],applied=False)
            if picked==[1,str(old),[]]and r.get("status")=="selected":
                # Neither a model-supplied path nor arbitrary program text can reach patch.
                assert r["session"]==get("frozen")["programs"][name]["session"]
                cmd=["one",obj["revision"],r["site"]["id"],str(old),str(new)]
                with patch.object(delta,"EXE",EXE):updated,receipt=delta.candidate(root,pkg,helper,wire(cmd))
                dest=root/("candidate"+str(len(runs[name]["tests"]))+".ons")
                with dest.open("xb")as f:f.write(updated)
                assert receipt["position"]==pos+1 and digest(pkg)==before
                assert json.loads(checked(EXE,"go",dest,name).stdout)==expected
                assert json.loads(checked(BEFORE,"go",dest,name).stdout)==expected
                test.update(applied=True,after=digest(dest),receipt=receipt,change=count(wire(cmd)),
                            changeRoundTrip=count(wire([cmd,receipt])))
            runs[name]["tests"].append(test)
        assert len(runs[name]["tests"])==8 and digest(pkg)==before
    return dict(binary=digest(EXE),runs=runs)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    a=trial()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:b=change_tests(Path(d),a)
    if "--record"in sys.argv:save("ai",a);save("changes",b)
    assert stable(a)==stable(get("ai")) and b==get("changes")
    for arm in ARMS:
        s=a["summary"][arm]["both"]
        print(arm,{k:s[k]for k in ("correct","hold","found","wrong","wrongQuery","invalid","retries","modelTokens")})
        print({k:v["o200k_base"]for k,v in a["costs"][arm].items() if type(v)is dict})
    print("PASS",sum(t["applied"]for row in b["runs"].values()for t in row["tests"]))
