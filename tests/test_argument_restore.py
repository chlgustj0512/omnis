"""Compare native snapshot restore with independent edits of the canonical JSON."""
import undo_release as release
release.setup()
from test_argument_edits import (TOOL,ROOT,OUT,packed,execute,ok,digest,sha,read,tools,wire,Path,
                                 json,independent,call,uid,save,tempfile,DEMO,NESTED,LOOP,
                                 two_calls,source,ThreadPoolExecutor)
from itertools import combinations
from copy import deepcopy
from unicodedata import normalize

def changeset(folder,tag,before,after,record=False):
    prior=folder/"before.ons";current=folder/"current.ons"
    prior.write_bytes(before);current.write_bytes(after)
    bases=[prior,json.loads(before)["revision"],current,json.loads(after)["revision"]]
    panel=call(TOOL,"diff-args",*bases)
    menu=panel["menu"]
    assert sha(wire(menu).encode())==panel["key"]
    assert menu["format"]=="omnis-argument-diff/1" and menu["scope"]=="all-executions"
    assert menu["before"]==bases[1] and menu["current"]==bases[3]
    assert menu["packageId"]==json.loads(before)["packageId"]==json.loads(after)["packageId"]
    rows=menu["changes"]
    assert [r["number"] for r in rows]==list(range(1,len(rows)+1))
    if record and tag=="orders":
        dest=OUT/"바꾼주문.ons"
        if not dest.exists():dest.write_bytes(after)
        assert dest.read_bytes()==after
    return [*bases,panel["key"]],panel

def make_pair(d,tag,body,ref,record=False):
    p=packed(d,tag,body)
    before=p.read_bytes()
    assert digest(p)==ref["source"]
    info=ref["plan"]["plan"]["changes"]
    after=independent(before,[(r["statement"]["id"],r["left"]-1,r["input"]["id"],
            r["input"]["value"],r["after"]) for r in info])
    assert sha(after)==ref["candidate"]
    base,panel=changeset(d,tag,before,after,record)
    def key(r):return (r["statement"]["id"],r["left"],r["input"]["id"])
    by_address={key(r):r for r in info}
    rows=panel["menu"]["changes"]
    assert len(rows)==len(by_address) and {key(r) for r in rows}==set(by_address)
    for r in rows:
        change=deepcopy(by_address[key(r)])
        change["input"]["value"],change["restore"]=change.pop("after"),change["input"]["value"]
        change.pop("n");change.pop("by")
        assert dict(change,number=r["number"])==r
    return base,panel

def inputs():
    saved=release.prior("arguments")
    for n,m,op in ((3,2,"task.start"),(24,3,"task.scope"),(97,4,"작업.시작")):
        yield "list"+str(n),source(n,m,op),saved["taskCases"][f"{n}-batch"]
    yield "orders",DEMO.read_text(encoding="utf8"),saved["demo"]
    for tag,body in (("inside",NESTED),("loop",LOOP),
                ("modules",(ROOT/"examples/modules/대회점수.omni").read_text(encoding="utf8")),
                ("large",NESTED),("signed",NESTED.replace("twice(3)","twice(-3)")),
                ("budget",two_calls("3+0",3)),
                ("cleanup",(ROOT/"examples/tasks/정리순서.omni").read_text(encoding="utf8"))):
        yield tag,body,saved["other"][tag]

def restore_expected(base,panel,picks):
    rows=panel["menu"]["changes"]
    return independent(base[2].read_bytes(),[(r["statement"]["id"],r["left"]-1,r["input"]["id"],
                r["input"]["value"],r["restore"]) for r in rows if r["number"] in picks])

def preview(base,picks):
    p=call(TOOL,"plan-undo",*base,*map(str,picks))
    assert sha(wire(p["plan"]).encode())==p["ticket"]
    assert p["plan"]==dict(format="omnis-argument-undo/1",key=base[-1],selected=list(picks),revision=p["plan"]["revision"])
    return p

def try_set(d,base,panel,picks,previous):
    original=base[0].read_bytes();current=base[2].read_bytes()
    want=restore_expected(base,panel,picks)
    proposal=preview(base,picks)
    dest=d/"candidate.ons"
    args=[*base,dest,proposal["ticket"],*map(str,picks)]
    revision=ok(TOOL,"undo-args",*args).decode().strip()
    assert dest.read_bytes()==want and revision==json.loads(want)["revision"]==proposal["plan"]["revision"]
    assert (dest.read_bytes()==original)==(len(picks)==len(panel["menu"]["changes"]))
    assert call(TOOL,"verify-undo",*args)==dict(verified=True,count=len(picks),revision=revision)
    assert base[0].read_bytes()==original and base[2].read_bytes()==current
    hashes=[]
    for i,tool in enumerate((TOOL,previous,release.FRESH)):
        b=d/f"program{i}.obc"
        ok(tool,"build",dest,b)
        hashes.append(digest(b))
    assert len(set(hashes))==1
    return dict(plan=proposal,candidate=sha(want),image=hashes[0])

def exercise(d,base,panel,previous):
    rows=panel["menu"]["changes"]
    assert rows
    results={}
    for m in range(1,len(rows)+1):
        for indices in combinations(range(1,len(rows)+1),m):
            k=".".join(map(str,indices));folder=d/k;folder.mkdir()
            results[k]=try_set(folder,base,panel,indices,previous)
    return dict(panel=panel,sets=results,source=digest(base[0]),current=digest(base[2]))

def canonical_changed(raw,change):
    doc=json.loads(raw);change(doc)
    doc.pop("revision")
    doc["revision"]=sha(wire(doc).encode())
    return json.dumps(doc,ensure_ascii=False,separators=(",",":"),sort_keys=True).encode()

def edge_pairs(d):
    p=d/"sign-old";q=d/"sign-new";p.mkdir();q.mkdir()
    def sign(v):
        return NESTED.replace("twice(3)",f"twice({v})")
    for v in ("+3","-0"):
        left=packed(p,"sign",sign(v)).read_bytes()
        right=packed(q,"sign",sign("8")).read_bytes()
        yield "plus" if v=="+3" else "minus-zero",left,right
        p=d/"second-old";q=d/"second-new"
        if v=="+3":p.mkdir();q.mkdir()
    tag="odd-text"
    p=packed(d,tag,DEMO.read_text(encoding="utf8"))
    value=normalize("NFD","우유")+'\n\t"🥛"'
    raw=p.read_bytes()
    target=independent(raw,[(uid("3-2",tag),0,uid("2-1",tag),["text","우유"],["text",""]),
        (uid("3-2",tag),1,uid("2-1",tag),["text","우유"],["text",value])])
    yield tag,raw,target

def collect(w,record=False):
    previous=release.previous(w)
    cases={}
    for name,src,ref in inputs():
        d=w/name;d.mkdir()
        args,panel=make_pair(d,name,src,ref,record)
        cases[name]=exercise(d,args,panel,previous)
        if name=="orders":orders=(args,panel)
        print("PASS",name,len(cases[name]["sets"]),flush=True)
    for name,raw,other in edge_pairs(w):
        d=w/name;d.mkdir()
        args,panel=changeset(d,name,raw,other)
        cases[name]=exercise(d,args,panel,previous)
    return dict(toolSha256=tools(),reference=digest(release.PRIOR),cases=cases,
                subsets=sum(len(d["sets"]) for d in cases.values()),guards=guards(w,*orders),modelCalls=0)

def guards(w,base,panel):
    raw=base[0].read_bytes();current=base[2].read_bytes()
    dest=w/"unpublished.ons"
    p=preview(base,[1])
    history={}
    def refuse(name,code,*args):
        proc=execute(TOOL,*args)
        assert proc.returncode and not proc.stdout and code.encode() in proc.stderr,(name,proc.stderr.decode(),proc.stdout[:60])
        assert not dest.exists() and base[0].read_bytes()==raw and base[2].read_bytes()==current
        assert name not in history
        history[name]=code
    def attempted(seq,key=base[-1],ticket=p["ticket"],out=dest):
        return ["undo-args",*base[:4],key,out,ticket,*seq]
    for i,seq in enumerate(([],["0"],["01"],["1,2"],[""],["+1"],[" 1"],["-1"],["1.0"],["１"],["1","02"])):
        refuse("format"+str(i),"E_ARGUMENT",*attempted(seq))
    for i,seq in enumerate((["2"],["1","2"],["2","1"],["1","1"],["4"],["9"*65],["3","2"],["1","3","3"])):
        refuse("scope"+str(i),"E_PATCH",*attempted(seq))
    for k in (2,4,5):
        args=attempted(["1"]);args[k]="0"*64
        refuse("revision"+str(k),"E_REVISION",*args)
    for i,token in enumerate(("",p["ticket"][:-1],p["ticket"].upper(),base[-1],base[1],base[3])):
        refuse("ticket"+str(i),"E_PATCH",*attempted(["1"],ticket=token))
    for cmd in ("diff-args","plan-undo","undo-args","verify-undo"):
        refuse(cmd,"E_ARGUMENT",cmd)
    refuse("reversed","E_REVISION","plan-undo",*base[2:4],*base[:2],base[-1],"1")
    for i,name in enumerate((base[0],base[2])):
        refuse("alias"+str(i),"E_CONFLICT",*attempted(["1"],out=name))
    same=call(TOOL,"diff-args",*base[:2],*base[:2])
    assert same["menu"]["changes"]==[]
    refuse("same","E_PATCH","plan-undo",*base[:2],*base[:2],same["key"],"1")
    for j,blob in enumerate([raw,current,b" "+raw,restore_expected(base,panel,[1])+b"\n",b""]):
        other=w/f"wrong{j}.ons";other.write_bytes(blob)
        refuse("content"+str(j),"E_EDIT_MISMATCH","verify-undo",*attempted(["1"],out=other)[1:])
        refuse("overwrite"+str(j),"E_CONFLICT",*attempted(["1"],out=other))
        assert other.read_bytes()==blob
    # Each is a valid package on its own, including a legitimate change plus
    # an unrelated one. Comparing only the selected positions would miss it.
    source=DEMO.read_text(encoding="utf8")
    for i,(tag,text) in enumerate([("different",source),("orders",source.replace("2000","2500")),
            ("orders",source.replace("수량:2","수량:(1+1)",1)),
            ("orders",source.replace("포장:거짓, 수량:2","수량:2, 포장:거짓")),
            ("orders",source.replace("주문표","새주문표")),
            ("orders",source.replace("포장:거짓, 수량:2","포장:참, 수량:4").replace("500","600")),
            ("orders",source+"\n4 함수 추가\n4-1 출력 정수\n4-2 반환 1\n")]):
        wd=w/f"foreign{i}";wd.mkdir()
        altered=packed(wd,tag,text);rev=json.loads(altered.read_bytes())["revision"]
        refuse("foreign"+str(i),"E_PATCH","diff-args",*base[:2],altered,rev)
        refuse("foreign-write"+str(i),"E_PATCH","undo-args",*base[:2],altered,rev,base[4],dest,p["ticket"],"1")
    broken=w/"broken.ons";broken.write_bytes(current+b"!")
    bad=execute(TOOL,"diff-args",*base[:2],broken,base[3])
    assert bad.returncode and not bad.stdout
    history["damaged"]=bad.stderr.decode().split()[0]
    # More than ten actual changes. Numbers 1 and 2 must not equal 12.
    wide=w/"wide";wide.mkdir()
    src=source_list(12)
    a=packed(wide,"many",src)
    blob=a.read_bytes()
    rows=[(uid("2-2","many"),i,uid("1-1","many"),["integer","3"],["integer",str(100+i)]) for i in range(12)]
    many,menu=changeset(wide,"many",blob,independent(blob,rows))
    assert len(menu["menu"]["changes"])==12
    sig=preview(many,[1,2])["ticket"]
    refuse("oneTwo","E_PATCH","undo-args",*many,dest,sig,"12")
    conflict=w/"one.ons"
    groups=([1],[2],[3],[1,2,3])
    def attempt(selected):
        sig=preview(base,selected)["ticket"]
        return execute(TOOL,"undo-args",*base,conflict,sig,*map(str,selected))
    with ThreadPoolExecutor(max_workers=4) as pool:result=list(pool.map(attempt,groups))
    winner,=[k for k,result0 in enumerate(result) if not result0.returncode]
    assert all(b"E_CONFLICT" in proc.stderr for k,proc in enumerate(result) if k!=winner)
    assert conflict.read_bytes()==restore_expected(base,panel,groups[winner])
    assert not attempt(groups[winner]).returncode and not list(w.glob("*.omnis-*"))
    return dict(rejected=history,race=dict(complete=1,rejected=3,retry=True))

def source_list(n):return source(3,n,"task.start")
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:data=collect(Path(folder),True)
    print("PASS",data["subsets"],len(data["guards"]["rejected"]))
    save("restore",data)
