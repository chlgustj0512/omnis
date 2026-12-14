"""Closed async fixtures. Track awaits in a test harness, not in the program's token bill."""
import ast,asyncio,json,tempfile,subprocess
from pathlib import Path
from difflib import unified_diff
from test_build_audit import ROOT,OUT,TOOL,EXE,tools,ok,save,packed,uid,revision,digest,wire
from review_task_audit import source,SIZES,Counts
from review_use_controls import native,legacy_view

def python_source(n,typed):
    arg,integer,failure,number=(": int"," -> int"," -> str",": int") if typed else ("",)*4
    return f'''import asyncio

async def work(n{arg}){integer}:
    k = n
    while k > 0:
        k -= 1
    return n

async def bad(){failure}:
    return "잘못된 양"

async def main(){integer}:
    s{number} = 0
    for _ in range({n}):
        h = asyncio.create_task(work(n=3))
        try:
            s += await h
        except Exception:
            return 0
    overlooked = asyncio.create_task(bad())
    return s
'''+"".join(f"\ndef f{i}(){integer}:\n    return {i}\n" for i in range(4,n+1))

def dependencies(text,n):
    tree=ast.parse(text)
    functions={f.name:f for f in tree.body if isinstance(f,(ast.FunctionDef,ast.AsyncFunctionDef))}
    assert len(functions)==n
    want={"main"};todo=["main"]
    while todo:
        for call in ast.walk(functions[todo.pop()]):
            if isinstance(call,ast.Call) and isinstance(call.func,ast.Name):
                k=call.func.id
                if k in functions and k not in want:want.add(k);todo.append(k)
    assert want=={"main","work","bad"}
    lines=text.splitlines(True)
    return "".join("".join(lines[t.lineno-1:t.end_lineno]) for t in tree.body if isinstance(t,ast.Import) or t.name in want)

async def run_python(text):
    # Only code produced by python_source and its checked single substitution.
    # The harness settles every task after main returns and inspects the tagged error string.
    space={};exec(compile(text,"main.py","exec"),space)
    tracked=[]
    class Watch:
        def __init__(self,coro):
            self.task=asyncio.create_task(coro);self.seen=False;tracked.append(self)
        def __await__(self):
            self.seen=True
            return self.task.__await__()
    class Monitor:
        create_task=Watch
    space["asyncio"]=Monitor()
    total=await space["main"]()
    values=await asyncio.gather(*(t.task for t in tracked))
    return dict(total=total,started=len(tracked),reads=sum(t.seen for t in tracked),
                unreadFailures=sum(not t.seen and v=="잘못된 양" for t,v in zip(tracked,values,strict=True)))

def expected(n,value):
    return dict(total=n*value,started=n+1,reads=n,unreadFailures=1)

def python_case(w,n,typed,count):
    text=python_source(n,typed)
    deps=dependencies(text,n)
    assert asyncio.run(run_python(text))==asyncio.run(run_python(deps))==expected(n,3)
    path=w/"main.py";path.write_bytes(text.encode());base=digest(path)
    updated=text.replace("work(n=3)","work(n=4)")
    diff="".join(unified_diff(text.splitlines(True),updated.splitlines(True),"a/main.py","b/main.py",n=0))
    change={"tool":"apply","base":base,"diff":diff}
    assert digest(path)==change["base"] and diff
    subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],cwd=w,input=diff.encode(),
                   timeout=15,check=True,capture_output=True)
    assert path.read_bytes()==updated.encode()
    after=asyncio.run(run_python(updated));assert after==expected(n,4)
    return dict(source=text,tokens=count(text),deps=deps,depTokens=count(deps),change=change,
                changeTokens=count(wire(change)),after=after,sha256=digest(path))

def omnibus(w,n,count,previous):
    tag="batch"+str(n);text=source(n);p=packed(w,tag,text)
    assert digest(p)==previous["package"]
    views=dict(source=text)
    for k in ("explicit","compact"):
        views[k]=native("show",p,"--lang","en","--"+k)
    views["minimal"]=legacy_view(p,views["explicit"],1,w)
    views["deps"]=native("show",p,uid("3",tag),"--deps","--lang","en","--compact")
    assert views["minimal"] and views["deps"].count(' function "')==3
    views={k:dict(text=v,tokens=count(v)) for k,v in views.items()}
    cmd=["replace-arg-int",revision(p),uid("3-3-1",tag),0,uid("1-1",tag),3,4]
    dest=w/"edited.ons";b=w/"edited.obc"
    ok(EXE,cmd[0],p,cmd[1],dest,*map(str,cmd[2:]))
    # The independently repacked source is the oracle, including all stable IDs.
    other=w/"reference";other.mkdir()
    assert dest.read_bytes()==packed(other,tag,text.replace("work(n:3)","work(n:4)")).read_bytes()
    ok(TOOL,"build",dest,b)
    data=json.loads(ok(TOOL,"audit-tasks",b))
    assert data["value"]==f"성공({4*n})"
    after=expected(n,4)
    for k in ("started","reads","unreadFailures"):assert after[k]==data[k]
    return dict(views=views,change=cmd,changeTokens=count(wire(cmd)),after=after,sha256=digest(dest),image=digest(b))

def compare(count):
    cost=json.loads((OUT/"cost.json").read_bytes())
    data=dict(toolSha256=tools(),cases={},modelCalls=0)
    for n in SIZES:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            w=Path(folder)
            plain,typed=[python_case(w,n,t,count) for t in (False,True)]
            omni=omnibus(w,n,count,cost["cases"][str(n)])
            assert plain["after"]==typed["after"]==omni["after"]
            data["cases"][str(n)]=dict(omnis=omni,plain=plain,typed=typed)
    return data

if __name__=="__main__":
    data=compare(Counts());save("controls",data)
    for n,v in data["cases"].items():
        print(n,[v[s]["tokens"]["o200k_base"] for s in ("plain","typed")],
              {k:t["tokens"]["o200k_base"] for k,t in v["omnis"]["views"].items()})
