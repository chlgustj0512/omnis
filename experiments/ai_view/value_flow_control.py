"""Scope-matched Python controls for the straight-line file-position fixtures."""
import ast
from collections import defaultdict

from file_site_trials import run_python


def source(case):
    if case=="caller":
        return ("def 표식(read, 표, 위치):\n    return read(표, 위치)\n"
                "def marks(read):\n    본문 = 표식(read, 위치=8, 표=1)\n"
                "    색인 = 표식(read, 표=2, 위치=8)\n    return [본문, 색인]\n")
    if case=="scale":
        lines=["def marks(read):","    v0 = 8"]
        lines.extend(f"    v{i} = v{i-1}" for i in range(1,80))
        return "\n".join([*lines,"    return read(1, v79)",""])
    definition="색인위치 = 8" if case=="variable" else "색인위치 = 기준위치"
    again="    색인위치 = 8\n" if case=="variable" else ""
    return (f"def 표식읽기(read, 기준위치):\n    {definition}\n    본문표식 = read(1, 기준위치)\n{again}"
            "    색인표식 = read(2, 색인위치)\n    return [본문표식, 색인표식]\n"
            "def marks(read):\n    공통위치 = 8\n    return 표식읽기(read, 기준위치=공통위치)\n")


def inspect(src,paths):
    events,before=run_python(src,paths)
    end,={e["row"] for e in events if e["state"]=="end"}
    tree=ast.parse(src)
    functions={f.name:f for f in tree.body}
    origins=defaultdict(list)
    used=defaultdict(set)
    options=[]
    slots={}
    rows={end}
    def offer(option,owner,field):
        options.append(option)
        slots[tuple(sorted(option.items()))]=(owner,field)
    # The control language consists of straight-line assignments, explicit
    # keyword forwarding to known local functions, and an injected file reader.
    for fn in functions.values():
        for stmt in fn.body:
            if isinstance(stmt,ast.Assign):
                origins[fn.name,stmt.targets[0].id].append((stmt.value,fn,stmt,None))
            counts=0
            for node in ast.walk(stmt):
                if isinstance(node,ast.Name) and isinstance(node.ctx,ast.Load):
                    used[fn.name,node.id].add(str(stmt.lineno))
                if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Name):
                    continue
                if node.func.id in functions:
                    for kw in node.keywords:
                        origins[node.func.id,kw.arg].append((kw.value,fn,stmt,(kw,counts)))
                    counts+=1
                elif node.func.id=="read" and str(stmt.lineno)==end:
                    ref=node.args[1]
                    assert isinstance(ref,ast.Name)
                    selected=(fn.name,ref.id)
                    offer({"scope":"read","row":end},node.args,1)
    pending=[selected]
    visited=set()
    while pending:
        key=pending.pop()
        if key in visited:
            continue
        visited.add(key)
        if len(used[key])>1:
            rows.update(used[key])
        for expr,fn,stmt,arg in origins[key]:
            if isinstance(expr,ast.Name):
                pending.append((fn.name,expr.id))
            elif isinstance(expr,ast.Constant) and type(expr.value) is int:
                row=str(stmt.lineno)
                rows.add(row)
                if arg is None:
                    offer({"scope":"definition","row":row},stmt,"value")
                else:
                    kw,index=arg
                    rows.add(str(functions[key[0]].lineno))
                    offer({"scope":"argument","row":row,"call":index,"formal":kw.arg},kw,"value")
    numbered=[f"{i} {line}" for i,line in enumerate(src.splitlines(),1)]
    short={"statement":end,"bindings":len(visited),"staticOptions":options,
           "sourceRows":[line for line in numbered if line.split(" ",1)[0] in rows]}
    return tree,slots,short,numbered,before


def verify(src,paths,proposal,new,expected,expected_scope,expected_row):
    tree,slots,_,_,_=inspect(src,paths)
    target=slots.get(tuple(sorted(proposal.items())))
    if target is None:
        return False
    owner,field=target
    old=owner[field] if isinstance(owner,list) else getattr(owner,field)
    replacement=ast.copy_location(ast.Constant(new),old)
    if isinstance(owner,list):
        owner[field]=replacement
    else:
        setattr(owner,field,replacement)
    # Use original AST line numbers when instrumenting the changed program.
    events,value=run_python(tree,paths)
    return (value==expected and any(e["offset"]==new and e["state"]=="data" for e in events)
            and all(e["state"]!="end" for e in events)
            and proposal["scope"]==expected_scope and proposal["row"]==expected_row)
