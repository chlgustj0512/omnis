"""Python, Omnis surfaces, reversible table, and offline recomposition of unchanged model prompts."""
import ast,json,subprocess,sys,tempfile
from pathlib import Path
from hashlib import sha256
from difflib import unified_diff
from review_build_records import (ROOT,OUT,LAST,FILES,STAGE,DEPTH,MODES,Counts,wire,digest,fixture,SIZES,
                                  LABELS,uid,result,expand,TOOL,revision)
from review_use_controls import python_example,closure,native,legacy_view,execute
from trial_use_choices import TASKS,MODELS,summarize,prompt
from trial_history_choices import parse
from test_build_record_results import ok

def python_control(w,n,order,typed,count):
    src=python_example(order,n,typed)
    for i in order:
        body="";name="분"
        for j in range(DEPTH[n]):
            tmp=f"임시{i}_{j}"
            body+=f"    {tmp} = {name}\n";name=tmp
        src=src.replace(f"    {LABELS[i]} = 분\n",body+f"    {LABELS[i]} = {name}\n")
    lines=src.splitlines(True)
    tree=ast.parse(src)
    assert len(tree.body)==n and execute(src)==result()
    keep=closure({"main.py":src},"주함수")
    deps="".join(line for i,line in enumerate(lines,1) if i in keep)
    assert execute(deps)==result()
    # Only these generated, single-assignment straight-line fixtures.
    by_var={};targets={}
    for node in tree.body[0].body:
        if not isinstance(node,ast.Assign):continue
        target=node.targets[0].id
        if ast.unparse(node.value)=="준비(기본시간)": by_var[target]=node.lineno
        elif isinstance(node.value,ast.Name): by_var[target]=by_var[node.value.id]
        else:by_var.pop(target,None)
        if target in LABELS:targets[target]=by_var[target]
    assert list(targets)==[LABELS[i] for i in order]
    base=sha256(src.encode()).hexdigest()
    edits={}
    for label,line in targets.items():
        after=lines.copy()
        after[line-1]=after[line-1].replace("준비(기본시간)","준비(25)")
        delta="".join(unified_diff(lines,after,"a/main.py","b/main.py",n=0))
        p=w/"main.py";p.write_bytes(src.encode())
        assert digest(p)==base and delta
        subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],input=delta.encode(),
                       cwd=w,check=True,timeout=15,capture_output=True)
        assert p.read_bytes()=="".join(after).encode() and execute("".join(after))==result(LABELS.index(label))
        edits[label]=dict(patch=delta,patchTokens=count(delta),value=result(LABELS.index(label)),image=digest(p))
    return dict(text=src,tokens=count(src),sha256=base,dependencies=deps,dependencyTokens=count(deps),
                targets=targets,targetTokens=count(wire(targets)),edits=edits)

def controls(cost,count):
    sizes={}
    for n in SIZES:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            w=Path(d);p,text,tag,order,roots=fixture(w,n)
            case=cost["cases"][str(n)]
            assert case["options"]==roots and digest(p)==case["sha256"]
            plain,typed=[python_control(w,n,order,t,count) for t in (False,True)]
            for i,label in enumerate(LABELS):
                assert json.loads(case[str(i)]["copies"]["events"][-1]["reply"])==plain["edits"][label]["value"]==typed["edits"][label]["value"]
            views={"source":text}
            for mode in ("explicit","compact"):views[mode]=native("show",p,"--lang","ko","--"+mode)
            views["deps"]=native("show",p,uid("1",tag),"--deps","--lang","ko","--compact")
            assert "예비" not in views["deps"]
            views["minimal"]=legacy_view(p,native("show",p,"--lang","en","--explicit"),1,w)
            assert views["minimal"]
            # Check both the command and the restoration using the actual response.
            base=revision(p)
            output=ok(sys.executable,"-X","utf8",ROOT/"experiments/ai_view/copy_table.py",p,base,*roots.values())
            render=case["1"]["table"]["events"][1]["reply"]
            assert output.decode().strip()==render
            assert expand(json.loads(render),base)==json.loads(case["1"]["copies"]["events"][1]["reply"])
            sizes[str(n)]=dict(plain=plain,typed=typed,labels=list(roots),labelTokens=count(wire(list(roots))),
                          omnis={k:dict(text=v,tokens=count(v)) for k,v in views.items()})
    return sizes

def replay(cost,count):
    # Reuse a logged choice only when the exact text and schema are identical.
    # Do not submit graph records to a model or count them as billed inference.
    cases=cost["cases"];items=[];archives={}
    for model in MODELS:
        log=LAST/"models"/model.replace(":","-")/"trials.jsonl"
        archives[model]=digest(log)
        rows=[json.loads(line) for line in log.read_bytes().splitlines()]
        for row in rows:
            n,index,style,seed=row["key"]
            if style!="uses":continue
            case=cases[str(n)]
            labels=list(case["options"])
            info={"matches":[{"uses":[{"into":k}]} for k in labels]}
            prior={"1":{"uses":{"events":[{"reply":wire(info)}],"options":case["options"]}}}
            msgs,schema,choices,want=prompt(row["key"],prior)
            assert msgs==row["messages"] and schema==row["schema"] and want==row["expected"]
            choice=parse(row["answer"],choices)
            verified=want!="hold" and choice==want
            assert verified==row["verifiedEdit"] and choice==row["action"]
            message={k:row[k] for k in ("messages","schema","answer")}
            for route in MODES:
                data=case[str(index if index<3 else 0)][route]
                initial=data["events"][:data["queries"]]
                if verified:
                    suffix=data["events"][data["queries"]:]
                    assert suffix[0]["reviewed"]==case["options"][LABELS[index]]
                else:suffix=[{"status":"hold" if choice=="hold" else "rejected"}]
                items.append(dict(key=[n,index,route,seed],model=model,response=row["response"],
                      expected=want,action=choice,correct=choice==want,verifiedEdit=verified,
                      modelTokens=row["modelTokens"],transcript=count(wire([*initial,message,*suffix]))))
    assert len(items)==144
    summary=summarize(items)
    assert all(summary[m]["edit"]["correct"]==32 and summary[m]["correctHolds"]==0 for m in MODES)
    return dict(originals=archives,distinctAnswers=48,rows=items,summary=summary)

def main():
    cost=json.loads((OUT/"cost.json").read_bytes())
    count=Counts()
    data=dict(cost=digest(OUT/"cost.json"),toolSha256={k:digest(STAGE/k) for k in FILES},
              sizes=controls(cost,count),replay=replay(cost,count),newModelCalls=0)
    assert cost["toolSha256"]==data["toolSha256"]
    (OUT/"controls.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    for m,r in data["replay"]["summary"].items():print(m,r["edit"])
if __name__=="__main__":main()
