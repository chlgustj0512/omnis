"""Replay the old async benchmark, then match the new three-launch source changes."""
import ast,asyncio,subprocess
from difflib import unified_diff
from test_build_routes import (OUT,ROOT,STAGE,TOOL,PRIOR,previous,save,tools,wire,demo,read,Path,digest,json,
                               Counts,SIZES,tempfile,sha)
from test_launch_edit import VARIANTS,NAMES,uid
from benchmark import native,legacy_view
import review_flow_cost as baseline

def python_text(n,typed,change=None):
    order,flags=VARIANTS[n]
    integer=" -> int" if typed else ""
    ivar=": int" if typed else "";ticket=": asyncio.Task[int]" if typed else ""
    text=f"""import asyncio

async def 포장(수량{ivar}){integer}:
    return 수량

async def 반영(표{ticket}){integer}:
    return await 표

async def 주함수(){integer}:
    합{ivar} = 0
"""
    for j,i in enumerate(order,3):
        items=flags[i].replace("참","True").replace("거짓","False").replace(",",", ")
        a=4 if change==NAMES[i] else 3
        text+=f"""    for 확인{j} in [{items}]:
        표{j}{ticket} = asyncio.create_task(포장(수량={a}))
        if 확인{j}:
            합 += await 반영(표{j})
"""
    return text+"    return 합\n"+"".join(f"\ndef 예비{i}(){integer}:\n    return {i}\n" for i in range(4,n+1))

def dependency(text,n):
    tree=ast.parse(text)
    funcs={v.name:v for v in tree.body if isinstance(v,(ast.FunctionDef,ast.AsyncFunctionDef))}
    assert len(funcs)==n
    seen=set();todo=["주함수"]
    while todo:
        current=todo.pop()
        if current in seen:continue
        seen.add(current)
        for node in ast.walk(funcs[current]):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in funcs:todo.append(node.func.id)
    assert seen=={"주함수","포장","반영"}
    lines=text.splitlines(True)
    return "".join("".join(lines[f.lineno-1:f.end_lineno]) for f in tree.body if isinstance(f,ast.Import) or f.name in seen)

async def run_python(text):
    # Only local, fixed test sources under our control, never a model answer.
    env={};exec(compile(text,"demo.py","exec"),env)
    tasks=[];seen=set()
    original=env["반영"]
    async def record(t):
        seen.add(t)
        return await original(t)
    class Scheduler:
        @staticmethod
        def create_task(coro):
            t=asyncio.create_task(coro);tasks.append(t);return t
    env.update(반영=record,asyncio=Scheduler)
    value=await env["주함수"]()
    values=await asyncio.gather(*tasks)
    return dict(answer=f"성공({value})",read=len(seen),issued=len(tasks),values=values)

def verify_python(w,n,typed,data,count):
    text=python_text(n,typed);deps=dependency(text,n)
    result=asyncio.run(run_python(text));assert result==asyncio.run(run_python(deps))
    assert result["answer"]==data["before"] and result["read"]==sum(a[2] for a in data["menu"])
    assert result["issued"]==sum(a[1] for a in data["menu"])
    edits={}
    for label,item in data["edits"].items():
        p=w/"demo.py";p.write_bytes(text.encode())
        after=python_text(n,typed,label)
        patch="".join(unified_diff(text.splitlines(True),after.splitlines(True),"a/demo.py","b/demo.py",n=0))
        cmd=dict(tool="apply",base=digest(p),diff=patch)
        subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],input=patch.encode(),cwd=w,
                       timeout=20,check=True,capture_output=True)
        assert p.read_bytes()==after.encode()
        v=asyncio.run(run_python(after));assert v["answer"]==item["answer"] and v["values"].count(4)==item["issued"]
        edits[label]=dict(change=cmd,tokens=count(wire(cmd)),after=v)
    return dict(source=text,tokens=count(text),deps=deps,depTokens=count(deps),edits=edits,before=result)

def verify_omnis(w,n,data,count):
    tag=f"send{n}";p=OUT/"launches"/(tag+".ons")
    assert digest(p)==data["package"]
    views={k:native("show",p,"--lang","en","--"+k) for k in ("explicit","compact")}
    views.update(minimal=legacy_view(p,views["explicit"],1,w),
                 deps=native("show",p,uid("3",tag),"--deps","--lang","en","--compact"))
    assert views["deps"].count(' function "')==3
    return dict(views={k:dict(text=t,tokens=count(t)) if t else None for k,t in views.items()},
                edits={s:count(wire(r["command"])) for s,r in data["edits"].items()},
                menuTokens=count(wire(data["menu"])))

def controls():
    cases={};count=Counts()
    for n in SIZES:
        data=read("launch")["cases"][str(n)]
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as f:
            w=Path(f)
            c=cases[str(n)]=dict(plain=verify_python(w,n,False,data,count),typed=verify_python(w,n,True,data,count),
                                 omnis=verify_omnis(w,n,data,count))
            print(n,c["plain"]["tokens"]["o200k_base"],c["typed"]["tokens"]["o200k_base"],
                  {k:v and v["tokens"]["o200k_base"] for k,v in c["omnis"]["views"].items()})
    return dict(toolSha256=tools(),source=digest(OUT/"launch.json"),modelCalls=0,cases=cases)
if __name__=="__main__":
    save("edits",controls())
    baseline.previous=previous;baseline.PRIOR=PRIOR;baseline.save=save
    baseline.main()
