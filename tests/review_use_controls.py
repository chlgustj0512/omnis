"""An independent Python capture on this closed, branch-free input only."""
import ast
from difflib import unified_diff
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
from review_build_collections import ROOT,OUT,Counts,wire,SIZES,fixture,uid,digest,LABELS,result
from review_case_controls import execute
from benchmark import native,legacy_view
from compare import closure

def python_example(order,n,typed):
    head="() -> list[int]" if typed else "()"
    prep="(시간: int) -> int" if typed else "(시간)"
    extra="() -> int" if typed else "()"
    text=f"def 주함수{head}:\n    기본시간 = 10\n    분 = 0\n"
    for i in order:
        text+=f"    분 = 준비(기본시간)\n    {LABELS[i]} = 분\n"
    text+=f"    return [포장,배달,매장]\n\ndef 준비{prep}:\n    return 시간\n"
    return text+"".join(f"\ndef 예비{i}{extra}:\n    return {i}\n" for i in range(3,n+1))

def python_case(w,order,n,typed,count):
    src=python_example(order,n,typed)
    lines=src.splitlines(True);base=sha256(src.encode()).hexdigest()
    doc=ast.parse(src)
    assert len(doc.body)==n and execute(src)==result()
    paths=closure({"main.py":src},"주함수")
    assert paths
    deps="".join(line for i,line in enumerate(lines,1) if i in paths)
    assert execute(deps)==result()
    choices={};latest=None
    for a in doc.body[0].body:
        if not isinstance(a,ast.Assign): continue
        name=a.targets[0].id
        if name=="분":
            latest=a.lineno if ast.unparse(a.value)=="준비(기본시간)" else None
        elif isinstance(a.value,ast.Name) and a.value.id=="분":
            assert latest and name not in choices
            choices[name]=latest
    edits={}
    p=w/"main.py"
    for i,label in enumerate(LABELS):
        k=choices[label]-1
        expected=lines.copy()
        expected[k]=expected[k].replace("준비(기본시간)","준비(25)")
        patch="".join(unified_diff(lines,expected,"a/main.py","b/main.py",n=0))
        p.write_bytes(src.encode())
        assert digest(p)==base
        subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],input=patch.encode(),
                       cwd=w,capture_output=True,timeout=10,check=True)
        after="".join(expected)
        assert p.read_bytes()==after.encode() and execute(after)==result(i)
        cmd=[base,k+1,lines[k],expected[k]]
        edits[label]=dict(diff=patch,diffTokens=count(patch),command=cmd,commandTokens=count(wire(cmd)),
                          sha256=digest(p),value=result(i))
    return dict(text=src,tokens=count(src),sha256=base,dependencies=deps,dependencyTokens=count(deps),
                locations=choices,locationTokens=count(wire(choices)),edits=edits)

def audit():
    costs=json.loads((OUT/"cost.json").read_bytes())["cases"]
    count=Counts();rows={}
    for n in SIZES:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            w=Path(d)
            pkg,text,tag,order=fixture(w,n)
            case=costs[str(n)]
            assert digest(pkg)==case["sha256"]
            plain,typed=[python_case(w,order,n,t,count) for t in (False,True)]
            answers=list(plain["locations"])
            assert answers==list(typed["locations"])==list(case["1"]["uses"]["options"])
            for i,label in enumerate(LABELS):
                output=json.loads(case[str(i)]["uses"]["events"][-1]["reply"])
                assert plain["edits"][label]["value"]==typed["edits"][label]["value"]==output
            views={"source":text}
            for mode in ("explicit","compact"):
                views[mode]=native("show",pkg,"--lang","ko","--"+mode)
            views["deps"]=native("show",pkg,uid("1",tag),"--deps","--lang","ko","--compact")
            assert "예비" not in views["deps"]
            views["minimal"]=legacy_view(pkg,native("show",pkg,"--lang","en","--explicit"),1,w)
            assert views["minimal"]
            rows[str(n)]=dict(plain=plain,typed=typed,labels=answers,labelTokens=count(wire(answers)),
                             omnis={k:dict(text=v,tokens=count(v)) for k,v in views.items()})
    return {"sizes":rows,"modelCalls":0,"cost":digest(OUT/"cost.json")}

if __name__=="__main__":
    data=audit()
    (OUT/"controls.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    for n,r in data["sizes"].items():
        print(n,[r[k]["tokens"]["o200k_base"] for k in ("plain","typed")],
              {k:v["tokens"]["o200k_base"] for k,v in r["omnis"].items()},r["labelTokens"])
