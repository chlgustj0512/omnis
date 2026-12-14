"""Same list positions, two Python styles, AST, real Git delta, Omnis views and bound commands."""
import ast,asyncio,subprocess
from difflib import unified_diff
from trial_slot_query import ROOT,RESULT,read,sha,digest,json,wire,tools,sys,rel
from test_launch_slot import source,packed,TOOL,ok,Counts,uid,Path,tempfile
from launch_edit import parameter
from benchmark import legacy_view

def python(n,m,typed,slot=0):
    iv=": int" if typed else ""
    ret=" -> int" if typed else ""
    result=" -> list[asyncio.Task[int]]" if typed else ""
    calls=[]
    for i in range(1,m+1):
        j=7 if i==slot else 3
        args=f"b=3, a={j}" if i%2 else f"a={j}, b=3"
        calls.append(f"asyncio.create_task(wrap({args}))")
    return ("import asyncio\n\n"+f"async def wrap(a{iv}, b{iv}){ret}:\n    return a + b\n\n"
            +f"async def main(){result}:\n    return ["+", ".join(calls)+"]\n"
            +"".join(f"\ndef 예비{i}(){ret}:\n    return {i}\n" for i in range(3,n+1)))

async def run(text):
    # Only the fixed local sources above. No model answer is executed.
    env={}
    exec(compile(text,"demo.py","exec"),env)
    tasks=await env["main"]()
    assert all(isinstance(t,asyncio.Task) for t in tasks)
    return await asyncio.gather(*tasks)

def verify_py(w,n,m,typed,count):
    src=python(n,m,typed)
    tree=ast.parse(src);lines=src.splitlines(True)
    funcs={v.name:v for v in tree.body if isinstance(v,(ast.FunctionDef,ast.AsyncFunctionDef))}
    assert len(funcs)==n
    seen=set();todo=["main"]
    while todo:
        name=todo.pop()
        if name in seen:continue
        seen.add(name)
        todo.extend(v.func.id for v in ast.walk(funcs[name]) if isinstance(v,ast.Call)
                    and isinstance(v.func,ast.Name) and v.func.id in funcs)
    assert seen=={"main","wrap"}
    deps="".join("".join(lines[v.lineno-1:v.end_lineno]) for v in tree.body if isinstance(v,ast.Import) or v.name in seen)
    assert asyncio.run(run(src))==asyncio.run(run(deps))==[6]*m
    edits={}
    for i in range(1,m+1):
        f=w/"demo.py";f.write_bytes(src.encode())
        target=python(n,m,typed,i)
        delta="".join(unified_diff(src.splitlines(True),target.splitlines(True),"a/demo.py","b/demo.py",n=0))
        cmd=dict(tool="apply",base=digest(f),diff=delta)
        subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],input=delta.encode(),
                       cwd=w,timeout=20,check=True,capture_output=True)
        assert f.read_bytes()==target.encode()
        t=ast.parse(src)
        main,=[node for node in t.body if isinstance(node,ast.AsyncFunctionDef) and node.name=="main"]
        launch=main.body[0].value.elts[i-1]
        call,=launch.args
        assert call.func.id=="wrap"
        a,=[kw.value for kw in call.keywords if kw.arg=="a"]
        assert isinstance(a,ast.Constant) and a.value==3
        a.value=7
        assert ast.dump(t)==ast.dump(ast.parse(target))
        values=asyncio.run(run(target))
        assert values==[10 if j==i else 6 for j in range(1,m+1)]
        edits[i]=dict(change=cmd,tokens=count(wire(cmd)),values=values,product=digest(f))
    return dict(source=src,tokens=count(src),deps=deps,depTokens=count(deps),edits=edits)

def controls():
    data=read("slots")["cases"];out={};count=Counts()
    for n,m,word in ((3,2,"task.start"),(24,3,"task.scope"),(97,4,"작업.시작")):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as f:
            w=Path(f);tag=f"list{n}";p=packed(w,tag,source(n,m,word))
            group=out[n]={k:verify_py(w,n,m,k=="typed",count) for k in ("plain","typed")}
            base=digest(p);doc=json.loads(p.read_bytes());func,formal=parameter(doc,"wrap","a")
            views={k:ok(TOOL,"show",p,"--lang","en","--"+k).decode().strip() for k in ("explicit","compact")}
            views.update(minimal=legacy_view(p,views["explicit"],1,w),
                         deps=ok(TOOL,"show",p,uid("2",tag),"--deps","--lang","en","--compact").decode().strip())
            assert views["deps"].count(' function "')==2
            edits={}
            for i in range(1,m+1):
                trace=data[f"{n}-{i}"]["traces"]["direct"]
                card=trace[1]["preview"]
                args=[card["statement"],str(card["command"]),func,formal,"3","7"]
                q=w/f"edit{i}.ons"
                ok(TOOL,"replace-task-int",p,doc["revision"],q,*args)
                assert digest(q)==trace[-1]["candidate"] and digest(p)==base
                cmd=dict(tool="replace-task-int",base=doc["revision"],args=args)
                edits[i]=dict(change=cmd,tokens=count(wire(cmd)),product=digest(q))
            group["omnis"]=dict(views={k:dict(text=v,tokens=count(v)) if v else None for k,v in views.items()},
                                packageBytes=p.stat().st_size,edits=edits)
    return dict(toolSha256=tools(),source=digest(rel.OUT/"slots.json"),modelCalls=0,cases=out)

if __name__=="__main__":
    data=controls();p=RESULT/"controls.json"
    for n,c in data["cases"].items():
        print(n,[(c[k]["tokens"]["o200k_base"],c[k]["depTokens"]["o200k_base"]) for k in ("plain","typed")],
              {k:v and v["tokens"]["o200k_base"] for k,v in c["omnis"]["views"].items()})
    raw=wire(data).encode()
    if "--record" in sys.argv and not p.exists():p.write_bytes(raw)
    assert p.read_bytes()==raw
