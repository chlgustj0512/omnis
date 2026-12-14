"""Reapply recorded choices to known sources. Model output can only choose a closed enum."""
import ast
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from test_build_names import (ROOT,OUT,FILES,STAGE,TOOL,EXAMPLE,PRIOR,ids,lights,revision,previous,digest,
                              expected,repeats,ok,rejected)
from trial_light_choices import TASKS,STYLES,MODELS,main as replay
from review_build_types import compare_builds,wire,Counts,sample

def py_src(size,center="기본",setting=60,typed=True):
    t=" -> list[int]" if typed else ""
    arg=": bool" if typed else ""
    main=" -> list[list[int]]" if typed else ""
    return f"""def 주함수(){main}:
    return [조명(야간=False), 조명(야간=True)]

def 조명(야간{arg}){t}:
    if 야간:
        기본 = 40
        권장 = 20
        return [기본, 기본, 기본]
    else:
        기본 = 80
        권장 = {setting}
        return [기본, {center}, 기본]
"""+ "".join(f"\ndef 조명{i}(){t}:\n    return 조명(야간=False)\n" for i in range(3,size+1))+"\nprint(주함수())\n"

def branch(src):
    f=[v for v in ast.parse(src).body if isinstance(v,ast.FunctionDef) and v.name=="조명"]
    fn,=f
    choice,=fn.body
    assert isinstance(choice,ast.If) and choice.test.id=="야간"
    return choice.orelse

def make_cases(root,c):
    cases={}; info={}
    for size in TASKS:
        pkg=lights(root,size); py=root/f"lights{size}.py"
        py.write_bytes(py_src(size).encode())
        assert json.loads(ok(sys.executable,"-I","-S",py))==expected()
        assert json.loads(ok(TOOL,"run",built(root,pkg)))==expected()
        cases[size]=pkg,py
        files={"python":py_src(size,typed=False),"pythonTyped":py_src(size),"omnis":pkg.with_suffix(".omni").read_text(encoding="utf8"),
               "package":pkg.read_text(encoding="utf8")}
        info[str(size)]={k:{"tokens":c(v),"bytes":len(v.encode()),"hash":sha256(v.encode()).hexdigest()} for k,v in files.items()}
    return cases,info

def built(root,pkg):
    obc=root/(pkg.stem+".obc"); ok(TOOL,"build",pkg,obc); return obc

def task(folder,case,row,lang,count):
    folder.mkdir()
    size,index,style,seed=row["key"]
    action=row["action"]
    pkg,py=case
    file=pkg if lang=="omnis" else py
    start=perf_counter()
    stamp=digest(file)
    events=[]; measures=[]
    def call(*args):
        rc,text,err,stats=sample(args)
        assert not rc and not err,(args,err)
        measures.append(stats)
        reply=text.decode().strip()
        events.append({"args":[Path(a).name if isinstance(a,Path) or a==sys.executable else a for a in args],"reply":reply})
        return reply
    if lang=="omnis":
        # A preselected statement, not a search task. The package and IDs
        # stay local; both tool messages and model data are charged below.
        old,new,stmt=ids(size)
        rev=revision(pkg)
        info=json.loads(call(TOOL,"impact",pkg,rev,stmt,"--read","1","--summary"))
        assert info["read"]["declaration"]["selected"]["id"]==old and info["read"]["readsHere"]==3
        nodes={n["id"]:n for n in json.loads(pkg.read_bytes())["nodes"]}
        assert [nodes[x]["attributes"]["value"] for x in (old,new)]==[["integer","80"],["integer","60"]]
        events.append({"session":[rev,stmt,1,old,new,60]})
    else:
        source=py.read_text(encoding="utf8")
        default,setting,ret=branch(source)
        assert [v.targets[0].id for v in (default,setting)]==["기본","권장"]
        assert [v.value.value for v in (default,setting)]==[80,60]
        assert [v.id for v in ret.value.elts]==["기본"]*3
        events.append({"args":["ast",py.name,stamp,"조명","else",1],"reply":[80,60,["기본"]*3]})
        events.append({"session":[stamp,"조명","else",1,"기본","권장",60]})
    events.append({"messages":row["messages"],"schema":row["schema"],"answer":row["response"]["answer"]})
    action_at=len(events)
    dest=folder/("candidate"+file.suffix)
    status="invalid" if action==-1 else "hold"
    if action in (0,1):
        if lang=="omnis":
            linked=action==0
            cmd,mode,val=("replace-ref","ref",new) if linked else ("replace-read-int","int","60")
            rev2=call(TOOL,cmd,pkg,rev,dest,stmt,"1",old,val)
            guard=json.loads(call(TOOL,"verify-read",pkg,rev,dest,stmt,"1",old,mode,val))
            assert guard=={"revision":rev2,"verified":mode}
            after=folder/"later.ons"
            call(TOOL,"patch",dest,rev2,after,new,"value","55")
            values=[]
            for f in (dest,after):
                img=f.with_suffix(".obc")
                call(TOOL,"build",f,img); call(TOOL,"check",img)
                values.append(json.loads(call(TOOL,"run",img)))
        else:
            element=ret.value.elts[1]
            replacement="권장" if action==0 else "60"
            lines=source.encode().splitlines(keepends=True)
            k=element.lineno-1
            assert lines[k][element.col_offset:element.end_col_offset]=="기본".encode()
            lines[k]=lines[k][:element.col_offset]+replacement.encode()+lines[k][element.end_col_offset:]
            assert digest(file)==stamp
            dest.write_bytes(b"".join(lines))
            events.append({"args":["replace",stamp,"조명","else",1,"기본",replacement],"reply":digest(dest)})
            # Separate template oracle for this generated family only.
            assert dest.read_bytes()==py_src(size,replacement).encode()
            events.append({"args":["compare",stamp,digest(dest),replacement],"reply":True})
            after=folder/"later.py"
            after.write_bytes(dest.read_bytes().replace("권장 = 60".encode(),"권장 = 55".encode(),1))
            assert after.read_bytes()==py_src(size,replacement,55).encode()
            events.append({"args":["patch",digest(dest),"권장",55],"reply":digest(after)})
            values=[json.loads(call(sys.executable,"-I","-S",f)) for f in (dest,after)]
        assert values==[expected(60),expected(55 if action==0 else 60)]
        status="edited"
    assert digest(file)==stamp and dest.exists()==(status=="edited")
    success=action==index
    events.append({"status":status,"correct":success})
    elapsed=(perf_counter()-start)*1000
    # Separate oracle experiment. Never charge this extra test to either
    # client. It knows the labelled intent independently of the model.
    guard_result=None
    if lang=="omnis":
        if index==2: guard_result="hold" if not dest.exists() else "blocked-by-hold"
        elif not dest.exists(): guard_result="missing"
        else:
            args=[TOOL,"verify-read",pkg,rev,dest,stmt,"1",old,*(("ref",new) if index==0 else ("int","60"))]
            if success:
                assert json.loads(ok(*args))["revision"]==revision(dest)
                guard_result="verified"
            else:
                rejected("E_EDIT_MISMATCH",*args)
                guard_result="wrong-edit"
    return {"events":events,"calls":measures,"status":status,"correct":success,"wire":count(wire(events)),
            "independentIntentTest":guard_result,
            "command":count(wire(events[action_at]["args"])) if status=="edited" else None,
            "attemptMs":round(elapsed+row["response"]["ms"],2),"candidate":digest(dest) if dest.exists() else None}

def summarize(rows):
    result={}
    for style in STYLES:
        group=[r for r in rows if r["key"][2]==style]
        n=sum(r["correct"] for r in group)
        def per(x): return round(x/n,2) if n else None
        data={"attempts":len(group),"correct":n,"edits":sum(r["correct"] and r["action"]<2 for r in group),
              "holds":sum(r["correct"] and r["action"]==2 for r in group),
              "errors":len(group)-n,"retries":0,"changedWhenHold":sum(r["key"][1]==2 and r["action"] in (0,1) for r in group),
              "modelTokens":sum(r["response"][k] for r in group for k in ("input","output"))}
        data["modelPerCorrect"]=per(data["modelTokens"])
        for lang in ("omnis","python"):
            clients=[r["clients"][lang] for r in group]
            data[lang]={"wirePerCorrect":{k:per(sum(r["wire"][k] for r in clients)) for k in clients[0]["wire"]},
                        "medianMs":round(median(r["attemptMs"] for r in clients),2),
                        "maxChildPeak":max((s["peakWorkingSet"] for r in clients for s in r["calls"]),default=None)}
        result[style]=data
    return result

def controls(root,cases,prior,c):
    # Same pinned original, requested edit and saved candidate. The previous
    # tool needs a fresh file and a local byte comparison for this check.
    result={}
    for size,(pkg,_) in cases.items():
        rev=revision(pkg)
        old,new,stmt=ids(size)
        dst=root/f"check{size}.ons"
        ok(TOOL,"replace-ref",pkg,rev,dst,stmt,"1",old,new)
        rows={"previous":[],"current":[]}
        for i in range(4):
            for mode in (rows if i%2==0 else reversed(rows)):
                start=perf_counter()
                if mode=="current":
                    args=[TOOL,"verify-read",pkg,rev,dst,stmt,"1",old,"ref",new]
                else:
                    copy=root/f"copy{i}-{size}.ons"
                    args=[prior,"replace-ref",pkg,rev,copy,stmt,"1",old,new]
                rc,text,err,s=sample(args)
                assert not rc and not err
                events=[{"args":[p.name if isinstance(p,Path) else p for p in args],"reply":text.decode().strip()}]
                if mode=="previous":
                    assert dst.read_bytes()==copy.read_bytes() and text.decode().strip()==revision(dst)
                    events.append({"args":["equal",dst.name,copy.name],"reply":True})
                else: assert json.loads(text)=={"verified":"ref","revision":revision(dst)}
                s.update(totalMs=round((perf_counter()-start)*1000,3),events=events,wire=c(wire(events)))
                rows[mode].append(s)
        result[str(size)]=rows
    return result

def main():
    replay(True)
    count=Counts()
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        root=Path(d)
        old=previous(root)
        cases,info=make_cases(root,count)
        bound=root/"same255.omni"; bound.write_bytes(repeats(255).encode())
        first=ROOT/"build/names-first"
        assert {n:digest(first/n) for n in FILES}==json.loads((OUT/"initial/cost.json").read_bytes())["toolSha256"]
        builds=compare_builds(root,old,EXAMPLE,(bound,),first/FILES[0])
        for report in builds.values():
            for col in ("samples","medians"): report[col]["initial"]=report[col].pop("double")
            report["orders"]=[["initial" if key=="double" else key for key in order] for order in report["orders"]]
        output={"toolSha256":{n:digest(STAGE/n) for n in FILES},"previous":digest(PRIOR),"inputs":info,
                "builds":builds,"verify":controls(root,cases,old,count),"models":{}}
        for model in MODELS:
            folder=OUT/"models"/model.replace(":","-")
            rows=list(map(json.loads,(folder/"trials.jsonl").read_bytes().splitlines()))
            for j,row in enumerate(rows):
                pair={}
                for lang in (("omnis","python") if j%2 else ("python","omnis")):
                    pair[lang]=task(root/(model.split(":")[0]+str(j)+lang),cases[row["key"][0]],row,lang,count)
                assert pair["omnis"]["correct"]==pair["python"]["correct"]
                row.update(clients=pair,correct=pair["omnis"]["correct"])
            summary=summarize(rows)
            print(model,summary,flush=True)
            (folder/"execution.jsonl").write_bytes(b"".join(wire(r).encode()+b"\n" for r in rows))
            output["models"][model]=summary
        (OUT/"cost.json").write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
