
"""Closed generated Python fixture. Do not generalize this AST walk to arbitrary programs."""
from pathlib import Path
from hashlib import sha256
from difflib import unified_diff
import ast,json,subprocess,tempfile
from review_field_copies import (ROOT,OUT,tools,Counts,SIZES,LABELS,fixture,answer,uid,digest,wire)
from review_use_controls import closure,execute,native,legacy_view

def python_control(w,n,order,typed,count):
    head="() -> list[int]" if typed else "()"
    extra="() -> int" if typed else "()"
    ann=": dict[str, int]" if typed else ""
    text=f"def 주함수{head}:\n    기본비 = 3000\n    접수{ann} = {{'수량': 0, '배송비': 0}}\n"
    for step,i in enumerate(order):
        text+="    접수 = {'수량': 1, '배송비': 기본비}\n"
        name="접수"
        for j in range({3:1,24:2,97:4}[n]):
            temp=f"사본{step+1}_{j+1}"
            text+=f"    {temp} = {{**{name}, '수량': {2+j}}}\n";name=temp
        text+=f"    별도{step+1} = {{**{name}, '배송비': 6000}}\n    {LABELS[i]} = {name}['배송비']\n"
    text+="    return [일반, 새벽, 당일, 별도1['배송비'], 별도2['배송비'], 별도3['배송비']]\n"
    text+="".join(f"\ndef 예비{i}{extra}:\n    return {i}\n" for i in range(2,n+1))
    tree=ast.parse(text);lines=text.splitlines(True)
    assert len(tree.body)==n and execute(text)==answer()
    keep=closure({"main.py":text},"주함수")
    dep="".join(v for i,v in enumerate(lines,1) if i in keep)
    assert execute(dep)==answer()
    bindings={};targets={}
    for stmt in tree.body[0].body:
        if not isinstance(stmt,ast.Assign):continue
        name=stmt.targets[0].id;expr=stmt.value
        if isinstance(expr,ast.Dict):
            state=None
            for k,v in zip(expr.keys,expr.values):
                if k is None:state=bindings[v.id]
                elif k.value=="배송비":state=stmt.lineno if isinstance(v,ast.Name) and v.id=="기본비" else None
            bindings[name]=state
        if isinstance(expr,ast.Subscript) and expr.slice.value=="배송비":targets[name]=bindings[expr.value.id]
    assert list(targets)==[LABELS[i] for i in order] and all(bindings[f"별도{j}"] is None for j in range(1,4))
    base=sha256(text.encode()).hexdigest();edits={}
    for label,num in targets.items():
        p=w/"main.py";p.write_bytes(text.encode())
        after=lines.copy();after[num-1]=after[num-1].replace("기본비","3500")
        patch="".join(unified_diff(lines,after,"a/main.py","b/main.py",n=0))
        assert digest(p)==base and patch
        subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],cwd=w,input=patch.encode(),
                        timeout=15,capture_output=True,check=True)
        assert p.read_bytes()=="".join(after).encode()
        result=execute("".join(after));assert result==answer(LABELS.index(label))
        edits[label]=dict(patch=patch,tokens=count(patch),result=result,image=digest(p))
    return dict(text=text,sha256=base,tokens=count(text),deps=dep,depTokens=count(dep),
                targets=targets,targetTokens=count(wire(targets)),edits=edits)

def main():
    cost=json.loads((OUT/"cost.json").read_bytes());count=Counts()
    data=dict(toolSha256=tools(),cases={},modelCalls=0)
    for n in SIZES:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            w=Path(folder)
            p,text,tag,order,roots=fixture(w,n)
            case=cost["cases"][str(n)]
            assert digest(p)==case["sha256"] and list(roots)==list(case["options"])
            plain,typed=[python_control(w,n,order,t,count) for t in (False,True)]
            for i,name in enumerate(LABELS):
                assert json.loads(case[str(i)]["field"]["events"][-1]["reply"])==plain["edits"][name]["result"]==typed["edits"][name]["result"]
            views=dict(source=text)
            for mode in ("explicit","compact"):views[mode]=native("show",p,"--lang","ko","--"+mode)
            views["deps"]=native("show",p,uid("1",tag),"--deps","--lang","ko","--compact")
            assert "예비" not in views["deps"]
            views["minimal"]=legacy_view(p,native("show",p,"--lang","en","--explicit"),1,w)
            omni={k:dict(text=v,tokens=count(v)) if v is not None else None for k,v in views.items()}
            data["cases"][str(n)]=dict(omnis=omni,plain=plain,typed=typed)
            print(n,plain["tokens"],typed["tokens"],{k:v["tokens"]["o200k_base"] if v else '-' for k,v in omni.items()})
    (OUT/"controls.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__":main()
