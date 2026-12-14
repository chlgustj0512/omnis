"""Plain and annotated Python vs Omnis. Same list, same edit, local and full costs.
No model output is executed. Only independently generated integer literals."""
import ast,subprocess,difflib
from test_operand_view import (ROOT,EXE,BEFORE,checked,digest,get,save,Path,tempfile,sys,json,
                             pin,fixed_id,wire,sha256,key)
from benchmark import legacy,Counts
from trial_operand_terms import menu
from trial_operand import view
from review_fold_file import sample

def python(w,n,values,pos,changed,typed,count):
    name="typed" if typed else "plain"
    source=f"def 조사(){' -> list[int]' if typed else ''}:\n    return {wire(values)}\n"
    code=source+"print(조사())\n"
    p=w/(name+".py")
    p.write_bytes(code.encode())
    def run():
        rc,out,err,cost=sample([Path(sys.executable),"-I","-S","-X","utf8",p])
        assert rc==0 and not err
        return json.loads(out),cost
    before,profile=run();assert before==values
    tree=ast.parse(source)
    row=tree.body[0].body[0].value.elts
    assert len(row)==n and all(type(r.value)is int for r in row)
    literals=[r.value for r in row]
    assert literals==values
    # Same observed integer sequence, same choice order. No fabricated OBC PCs.
    labels=["보류",*dict.fromkeys(wire(["상수","정수",str(v)])for v in literals)]
    assert labels==menu(view(f"list{n}"))
    line=row[pos]
    rev=digest(p)
    cmd=["replace",rev,line.lineno,line.col_offset,line.end_col_offset,values[pos],changed[pos]]
    lines=code.encode().splitlines(keepends=True)
    k=line.lineno-1;s=lines[k]
    assert digest(p)==cmd[1] and s[line.col_offset:line.end_col_offset]==str(values[pos]).encode()
    lines[k]=s[:line.col_offset]+str(changed[pos]).encode()+s[line.end_col_offset:]
    data=b"".join(lines)
    row[pos].value=changed[pos]
    assert ast.dump(ast.parse(data.decode().split("print(")[0]))==ast.dump(tree)
    diff="".join(difflib.unified_diff(code.splitlines(True),data.decode().splitlines(True),"a/x.py","b/x.py",n=0))
    p.write_bytes(data)
    after,cost=run()
    assert after==changed
    return dict(source=source,full=count(source),before=rev,after=digest(p),
            spanRequest=count(wire(cmd)),lineDiff=count(wire(["apply",rev,diff])),
            astLiterals=count(wire(literals)),astChoiceList=count(wire(labels)),
            runBefore=profile,runAfter=cost)
def compare(w):
    count=Counts();cases={}
    for n,pos in ((3,1),(24,17),(97,58)):
        tag=f"list{n}";d=w/tag;d.mkdir()
        values=[1000+i for i in range(n)];values[0]=values[-1]=777
        changed=values.copy();changed[pos]=9090
        body=f"1 function name:조사\n1-1 output type:list<integer>\n1-2 return value:{wire(values)}\n"
        identity=[(path.split("-")[-1],fixed_id(f"{tag}/1/{path}"))for path in ("1","1-1","1-2")]
        pinned=pin(body,tag,1,True);header=pinned.splitlines()[0]
        def pack(k,text):
            src=d/(k+".omni");pkg=d/(k+".ons")
            src.write_bytes(text.encode())
            checked(EXE,"pack",pkg,src)
            return pkg
        pkg=pack("full",pinned);doc=json.loads(pkg.read_bytes())
        projections={"explicit":count(body),"withIdentity":count(pinned),"ons":count(pkg.read_text("utf8"))}
        for k,arm in enumerate(("compact","minimal")):
            text=legacy.project(body,k)
            restored=header+"\n"+legacy.expand(text,k,identity)
            assert pkg.read_bytes()==pack(arm,restored).read_bytes()
            projections[arm]=count(text)
        def run(p,expect):
            code,out,err,usage=sample([EXE,"go",p,"조사"])
            assert not code and not err and json.loads(out)==expect
            assert json.loads(checked(BEFORE,"go",p,"조사").stdout)==expect
            return usage
        before=run(pkg,values)
        opts=["--operands",identity[0][1]]
        view0=json.loads(checked(EXE,"layout",pkg,*opts).stdout)
        assert view0["revision"]==doc["revision"] and [int(a[4])for a in view0["rows"]]==values
        cmd=["patch",pkg.name,doc["revision"],"changed.ons",identity[2][1],"value",wire(changed)]
        out=d/"changed.ons"
        receipt=checked(EXE,*cmd,cwd=d).stdout.decode().strip()
        assert out.read_bytes()==pack("expected",pin(body.replace(wire(values),wire(changed)),tag,1,True)).read_bytes()
        assert receipt==json.loads(out.read_bytes())["revision"]
        after=run(out,changed)
        view1=json.loads(checked(EXE,"layout",out,*opts).stdout)
        assert view0["sites"]==view1["sites"] and view1["revision"]==receipt
        assert [int(a[4])for a in view1["rows"]]==changed and view0["artifactSha256"]!=view1["artifactSha256"]
        # Revision mismatch must not publish a third package.
        checked(EXE,"patch",out,doc["revision"],d/"stale.ons",*cmd[4:],fail="E_REVISION")
        assert not (d/"stale.ons").exists() and json.loads(pkg.read_bytes())==doc
        pairs={k:python(d,n,values,pos,changed,typed,count)for k,typed in (("plain",False),("typed",True))}
        cases[tag]=dict(index=pos,original=values[pos],replacement=9090,source=body,
            omnis=dict(**projections,before=digest(pkg),after=digest(out),patchRequest=count(wire(cmd)),
                    choiceList=count(wire(menu(view(tag)))),operands=count(wire(view0)),runBefore=before,runAfter=after),
            **pairs)
    return dict(binary=digest(EXE),cases=cases,modelCalls=0,python=sys.version.split()[0])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=compare(Path(d))
    save("controls",result)
    print("PASS",len(result["cases"]))
