"""Different hosts, same three labels. Fixed local fixtures only.
Replay the same model answers when the messages and schema match exactly.
No model text is passed to git, the interpreter, or a process argument."""
import ast
from difflib import unified_diff
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

from review_build_results import OUT, ROOT, Counts, SIZES, fixture, uid, digest, values, NAMES, wire
from benchmark import legacy_view,native
from review_case_controls import execute
from trial_history_choices import MODELS,prompt

def source(n,order,typed):
    hint='from typing import Literal\n결과 = tuple[Literal["성공"],int] | tuple[Literal["실패"],str]\n\n' if typed else ""
    main="() -> list[list[int]]" if typed else "()"
    fn="(준비: 결과) -> list[int]" if typed else "(준비)"
    setter="(밝기: int) -> int" if typed else "(밝기)"
    filler="() -> int" if typed else "()"
    head=f'''def 주함수{main}:
    return [공연(("성공",10)),공연(("실패","공연 취소"))]

def 공연{fn}:
    match 준비:
        case ("실패",사유):
            return []
        case ("성공",기본밝기):
            오프닝 = 80
            독주 = 50
            피날레 = 100
            조명 = 0
            기록 = []
'''
    body="".join(f"""            조명 = {NAMES[i]}
            기록.append(조명)
            조명 = 설정(기본밝기)
            기록.append(조명)
""" for i in order)
    tail=f"""            return 기록
        case _:
            raise ValueError(준비)

def 설정{setter}:
    return 밝기
"""
    return hint+head+body+tail+"".join(f"\ndef 예비{i}{filler}:\n    return {i}\n" for i in range(4,n+1))

def inspect_fixed(text,n):
    # Applicable only to this closed example: no rebinding of functions,
    # aliases, dynamic calls, user-defined containers or extra flow edges.
    tree=ast.parse(text)
    funcs={f.name:f for f in tree.body if isinstance(f,ast.FunctionDef)}
    assert len(funcs)==n
    reached=set()
    todo=["주함수"]
    while todo:
        key=todo.pop()
        if key in reached: continue
        reached.add(key)
        todo.extend(v.id for v in ast.walk(funcs[key]) if isinstance(v,ast.Name) and v.id in funcs)
    assert reached=={"주함수","공연","설정"}
    last=None
    sites={}
    for node in funcs["공연"].body[0].cases[1].body:
        assert isinstance(node,(ast.Assign,ast.Expr,ast.Return))
        if not isinstance(node,ast.Assign) or node.targets[0].id!="조명":continue
        if isinstance(node.value,ast.Call):
            assert ast.unparse(node.value)=="설정(기본밝기)" and last in NAMES and last not in sites
            sites[last]=node.lineno
        last=node.value.id if isinstance(node.value,ast.Name) else None
    lines=text.splitlines(keepends=True)
    # Retain imports and type aliases. Remove only unused fixture functions.
    unused={i for k,f in funcs.items() if k not in reached for i in range(f.lineno,f.end_lineno+1)}
    deps="".join(line for i,line in enumerate(lines,1) if i not in unused).rstrip()+"\n"
    assert len(sites)==3 and execute(deps)==execute(text)
    return deps,sites

def python_control(w,n,order,typed,count):
    text=source(n,order,typed)
    deps,sites=inspect_fixed(text,n)
    assert list(sites)==[NAMES[i] for i in order] and execute(text)==values(order)
    file=w/"lights.py"
    before=sha256(text.encode()).hexdigest()
    edits={}
    for scene,number in sites.items():
        i=NAMES.index(scene)
        original=text.splitlines(True)
        changed=original.copy()
        assert original[number-1].strip()=="조명 = 설정(기본밝기)"
        changed[number-1]=original[number-1].replace("기본밝기","25")
        diff="".join(unified_diff(original,changed,"a/lights.py","b/lights.py",n=0))
        file.write_bytes(text.encode())
        assert digest(file)==before
        subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],
                       cwd=w,input=diff.encode(),capture_output=True,check=True,timeout=15)
        after="".join(changed)
        assert file.read_bytes()==after.encode()
        assert execute(after)==values(order,i)
        # The old base no longer matches the new file.
        assert digest(file)!=before
        command=[before,number,original[number-1],changed[number-1]]
        edits[scene]={"command":command,"commandTokens":count(wire(command)),"diff":diff,
                      "diffTokens":count(diff),"value":values(order,i),"after":digest(file)}
    return dict(source=text,sha256=before,tokens=count(text),closure=deps,closureTokens=count(deps),
                sites=sites,siteTokens=count(wire(sites)),edits=edits)

def audit():
    count=Counts()
    inputs=json.loads((OUT/"cost.json").read_bytes())["cases"]
    report={"cost":digest(OUT/"cost.json"),"modelCalls":0,"sizes":{}}
    for n in SIZES:
        case=inputs[str(n)]
        order=case["order"]
        result=report["sizes"][str(n)]={}
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            w=Path(d)
            for kind in ("plain","typed"):
                result[kind]=python_control(w,n,order,kind=="typed",count)
            tag="show"+str(n)
            pkg,body=fixture(w,order,tag,n)
            assert digest(pkg)==case["sha256"] and count(body)==case["source"]
            views={"original":body}
            for lang in ("ko","en"):
                for mode in ("explicit","compact"):
                    views[lang+"-"+mode]=native("show",pkg,"--lang",lang,"--"+mode)
                views[lang+"-deps"]=native("show",pkg,uid("1",tag),"--deps","--lang",lang,"--compact")
                assert "예비" not in views[lang+"-deps"]
            for i,k in enumerate(("historical-compact","historical-minimal")):
                views[k]=legacy_view(pkg,views["en-explicit"],i,w)
                assert views[k] # legacy_view repacks using the saved identity table
            result["omnis"]={k:{"text":v,"tokens":count(v)} for k,v in views.items()}
        labels=list(result["plain"]["sites"])
        assert labels==list(result["typed"]["sites"])==list(case["1"]["history"]["options"])
        result["labels"]=labels
        result["labelTokens"]=count(wire(labels))
    replayed=right=withheld=0
    for model in MODELS:
        path=OUT/"models"/model.replace(":","-")/"trials.jsonl"
        for rec in map(json.loads,path.read_bytes().splitlines()):
            n,index,mode,seed=rec["key"]
            if mode!="history":continue
            case=inputs[str(n)]
            view=report["sizes"][str(n)]
            labels=view["labels"]
            msgs,schema,_,_=prompt(rec["key"],case)
            assert (msgs,schema)==(rec["messages"],rec["schema"])
            assert json.loads(msgs[1]["content"])["대기 조명 직전의 장면 이름"]==labels
            assert schema["properties"]["move"]["enum"]==labels+["보류"]
            answer=json.loads(rec["answer"])["move"]
            if index<3 and answer==NAMES[index]:
                for kind in ("plain","typed"):
                    actual=view[kind]["edits"][NAMES[index]]["value"]
                    assert json.loads(case[str(index)]["history"]["events"][-1]["reply"])==actual
                right+=1
            elif index==3 and answer=="보류":
                withheld+=1
            replayed+=1
    report["sharedPromptReplays"]={"records":replayed,"correctEdits":right,"correctHolds":withheld}
    assert (replayed,right,withheld)==(48,29,0)
    return report

if __name__=="__main__":
    report=audit()
    (OUT/"controls.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS paired labels, 18 Git edits, 6 reversible projections",report["sharedPromptReplays"])
