"""External controls for the same sites. Do not infer language superiority from unlike guarantees."""
from trial_locations import OUT,ROOT,RESULT,read,tools,digest,json,wire,sha
from test_launch_location import SPECS
from test_build_routes import TOOL,Counts,ok,Path,tempfile
from test_launch_edit import uid
import review_routes as routes
from difflib import unified_diff
from unittest.mock import patch
from launch_edit import parameter
import ast,asyncio,subprocess,sys

async def observe(text):
    # All text originates in review_routes.python_text, never a model answer.
    namespace={}
    exec(compile(text,"demo.py","exec"),namespace)
    sites={};seen=set();original=namespace["반영"]
    async def record(ticket):
        seen.add(ticket)
        return await original(ticket)
    class Scheduler:
        @staticmethod
        def create_task(coro):
            t=asyncio.create_task(coro)
            sites.setdefault(sys._getframe(1).f_lineno,[]).append(t)
            return t
    namespace.update(반영=record,asyncio=Scheduler)
    value=await namespace["주함수"]()
    assert len(sites)==3
    rows=[]
    for line,entries in sites.items():
        values=await asyncio.gather(*entries)
        rows.append(dict(line=line,read=sum(t in seen for t in entries),issued=len(entries),values=values))
    return dict(answer=f"성공({value})",sites=rows)

def verify_py(w,n,typed,patterns,data,count):
    # Index by occurrence, including two equal patterns. Never select by label.
    def make(index=None):
        with patch.dict(routes.VARIANTS,{n:((0,1,2),patterns)}):
            return routes.python_text(n,typed,None if index is None else routes.NAMES[index])
    src=make();deps=routes.dependency(src,n)
    base=asyncio.run(observe(src))
    short=asyncio.run(observe(deps))
    # AST slicing drops blank lines. Compare the ordered calls, not physical line offsets.
    assert base["answer"]==data["before"]==short["answer"]
    assert all(a=={**b,"line":a["line"]} for a,b in zip(base["sites"],short["sites"],strict=True))
    assert [[a["read"],a["issued"]] for a in base["sites"]]==[[p.count("참"),p.count(",")+1] for p in patterns]
    edits={}
    for key,edit in data["edits"].items():
        card=edit["traces"]["compact"][3]["preview"]
        i=int(card["path"].split("-")[1])-3
        info=base["sites"][i]
        assert (info["read"],info["issued"])==(card["read"],card["issued"])
        source=w/"demo.py";source.write_bytes(src.encode())
        want=make(i)
        delta="".join(unified_diff(src.splitlines(True),want.splitlines(True),"a/demo.py","b/demo.py",n=0))
        cmd=dict(tool="apply",base=digest(source),diff=delta)
        subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],input=delta.encode(),
                       cwd=w,timeout=20,check=True,capture_output=True)
        assert source.read_bytes()==want.encode()
        # Independently select a single AST argument at the observed launch.
        tree=ast.parse(src)
        target,=[node for node in ast.walk(tree) if isinstance(node,ast.Call) and node.lineno==info["line"]
                 and isinstance(node.func,ast.Name) and node.func.id=="포장"]
        arg,=target.keywords
        assert arg.arg=="수량" and isinstance(arg.value,ast.Constant) and arg.value.value==3
        arg.value.value=4
        assert ast.dump(tree)==ast.dump(ast.parse(want))
        observed=asyncio.run(observe(want))
        assert observed["answer"]==edit["answer"]
        for j,item in enumerate(observed["sites"]):
            assert item=={**base["sites"][j],"values":[4 if j==i else 3]*item["issued"]}
        edits[key]=dict(change=cmd,tokens=count(wire(cmd)),after=observed,product=digest(source))
    return dict(source=src,bytes=len(src.encode()),tokens=count(src),deps=deps,depTokens=count(deps),before=base,edits=edits)

def controls():
    count=Counts();report=read("locations");cases={}
    for n,tag,order,pat,word,facts in SPECS:
        data=report["cases"][str(n)]
        p=OUT/"siblings"/(tag+".ons")
        assert digest(p)==data["package"]
        doc=json.loads(p.read_bytes());func,formal=parameter(doc,"포장","수량")
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            w=Path(d);case=cases[str(n)]={}
            for k in ("plain","typed"):
                case[k]=verify_py(w,n,k=="typed",tuple(pat[i] for i in order),data,count)
            views={k:ok(TOOL,"show",p,"--lang","en","--"+k).decode().strip() for k in ("explicit","compact")}
            views.update(minimal=routes.legacy_view(p,views["explicit"],1,w),
                         deps=ok(TOOL,"show",p,uid("3",tag),"--deps","--lang","en","--compact").decode().strip())
            assert views["deps"].count(' function "')==3
            edits={}
            for key,row in data["edits"].items():
                card=row["traces"]["compact"][3]["preview"]
                args=[card["statement"],str(card["command"]),func,formal,"3","4"]
                q=w/f"edit{key}.ons"
                ok(TOOL,"replace-task-int",p,doc["revision"],q,*args)
                assert digest(q)==row["candidate"] and digest(p)==data["package"]
                cmd=dict(tool="replace-task-int",base=doc["revision"],args=args)
                edits[key]=dict(change=cmd,tokens=count(wire(cmd)),product=digest(q))
            case["omnis"]=dict(views={k:dict(text=v,bytes=len(v.encode()),tokens=count(v)) if v else None for k,v in views.items()},
                               packageBytes=p.stat().st_size,edits=edits)
    return dict(toolSha256=tools(),source=digest(OUT/"locations.json"),cases=cases)

if __name__=="__main__":
    a=controls()
    RESULT.mkdir(exist_ok=True,parents=True)
    (RESULT/"controls.json").write_bytes(wire(a).encode())
    for k,c in a["cases"].items():
        print(k,[[v[key]["o200k_base"] for key in ("tokens","depTokens")] for v in (c["plain"],c["typed"])],
              {m:v and v["tokens"]["o200k_base"] for m,v in c["omnis"]["views"].items()})
