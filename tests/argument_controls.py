"""Plain/typed Python controls for the exact list edits. No text produced by a model is executed."""
import ast,asyncio,subprocess
from difflib import unified_diff
from review_arguments import ROOT,Path,tempfile,tools,wire,read,save,sha,digest,Counts,fixtures,packed,TOOL,json
from slot_query_controls import python,run
from test_build_routes import ok

def arguments(text):
    tree=ast.parse(text)
    main,=[n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=="main"]
    out=[]
    for e in main.body[0].value.elts:
        assert e.func.attr=="create_task" and e.func.value.id=="asyncio"
        call,=e.args
        assert call.func.id=="wrap" and not call.args
        a,=[kw.value for kw in call.keywords if kw.arg=="a"]
        assert type(a.value) is int and a.value==3
        out.append(a)
    return tree,out

def trial(w,src,changes,together,c):
    dest=w/"demo.py"
    dest.write_bytes(src.encode())
    expect,values=arguments(src)
    assert len(values)==len(changes)
    for v,row in zip(values,changes,strict=True):
        v.value=int(row[-1])
    before=src
    trace=[]
    for part in ([changes] if together else [[r] for r in changes]):
        after=before
        # Use source offsets from the untouched one-line list, right to left.
        # The first changes may vary in width, so recompute offsets at every step.
        module=ast.parse(before)
        main,=[n for n in module.body if isinstance(n,ast.AsyncFunctionDef) and n.name=="main"]
        for row in reversed(part):
            assert row[1]=="left" and row[3:6]==["a","integer","3"]
            call,=main.body[0].value.elts[int(row[2])-1].args
            a,=[kw.value for kw in call.keywords if kw.arg=="a"]
            assert type(a.value) is int and a.value==3
            lines=after.splitlines(True)
            line=lines[a.lineno-1].encode()
            assert line[a.col_offset:a.end_col_offset]==b"3"
            lines[a.lineno-1]=(line[:a.col_offset]+row[6].encode()+line[a.end_col_offset:]).decode()
            after="".join(lines)
        diff="".join(unified_diff(before.splitlines(True),after.splitlines(True),"a/demo.py","b/demo.py",n=0))
        assert dest.read_bytes()==before.encode()
        cmd=["apply",digest(dest),diff]
        subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],
                      input=diff.encode(),cwd=w,timeout=20,check=True,capture_output=True)
        assert dest.read_bytes()==after.encode()
        trace.append(dict(command=cmd,result=digest(dest)))
        before=after
    assert ast.dump(ast.parse(before))==ast.dump(expect)
    result=asyncio.run(run(before))
    assert result==list(range(11,11+len(changes)))
    return dict(trace=trace,requests=c(wire([t["command"] for t in trace])),tokens=c(wire(trace)),
                source=sha(src.encode()),target=digest(dest),values=result)

def compare(w):
    c=Counts();base=read("external")["cases"];raw=read("argument-cost")["cases"]
    result={}
    for tag,src,changes,ref in fixtures():
        if tag=="orders":continue
        n=int(tag[4:]);m=len(changes);d=w/tag;d.mkdir()
        item=result[tag]={}
        expected=base[str(n)]
        for kind in ("plain","typed"):
            text=python(n,m,kind=="typed")
            assert text==expected[kind]["source"]
            assert asyncio.run(run(text))==[6]*m
            comparisons={name:trial(d,text,changes,name=="batch",c) for name in ("separate","batch")}
            assert comparisons["separate"]["target"]==comparisons["batch"]["target"]
            item[kind]=comparisons
        # Check both the delivered operations and the complete byte identity.
        # The elapsed-time fixture already verified every individual command.
        p=packed(d,tag,src);q=d/"candidate.ons"
        assert digest(p)==ref["source"]
        modes=item["omnis"]={}
        for mode,rec in raw[tag].items():
            edits=[e for e in rec["trace"] if e["command"][0]=="edit-args"]
            assert [s for e in edits for s in e["command"][5:]]==sum(changes,[])
            assert rec["candidate"]==ref["candidate"]
            modes[mode]=dict(requests=c(wire([t["command"] for t in edits])),tokens=c(wire(edits)),
                             source=ref["source"],target=ref["candidate"])
        plan=ref["plan"]
        ok(TOOL,"edit-args",p,plan["plan"]["revision"],q,plan["ticket"],*sum(changes,[]))
        assert digest(q)==ref["candidate"]
        doc=json.loads(q.read_bytes());node,=[r for r in doc["nodes"] if r["id"]==changes[0][0]]
        from test_argument_edits import expr_calls
        args=[[(ident,v) for ident,v in e[2]] for e in expr_calls(node["attributes"]["value"])]
        assert len(args)==m
        for pairs,row in zip(args,plan["plan"]["changes"],strict=True):
            assert len(pairs)==2 and dict(pairs)[row["input"]["id"]]==row["after"]
            assert all(v==["integer","3"] for key,v in pairs if key!=row["input"]["id"])
        assert [sum(int(v[1]) for key,v in pairs) for pairs in args]==item["typed"]["batch"]["values"]
    assert set(result)=={"list3","list24","list97"}
    return dict(toolSha256=tools(),cases=result,modelCalls=0,scope="edits-only",gitApplications=24)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as td:
        data=compare(Path(td))
    for tag,x in data["cases"].items():
        print(tag,[(name,[v["tokens"]["o200k_base"] for v in a.values()]) for name,a in x.items()])
    save("argument-controls",data)
