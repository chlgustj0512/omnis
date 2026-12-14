"""Validate each proposal from canonical ONS independently, including the whole candidate."""
import args_release as rel
rel.setup()
from test_build_routes import (ROOT,STAGE,FILES,TOOL,OUT,FRESH,STRESS,read,save,ok,execute,tools,digest,sha,
                               json,Path,tempfile,packed,wire,Counts)
from test_standalone_build import single_process
from review_task_audit import uid
from test_launch_slot import source
from test_task_pc_edit import two_calls
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from unicodedata import normalize
from collections import Counter
import re

DEMO=ROOT/"tests/두주문.omni"
SAMPLE=OUT/"두주문.ons"
CALL=uid("3-2","orders")
CHANGES=[CALL,"오른쪽","1","상품","글자","우유","차",CALL,"오른쪽","1","수량","정수","2","3",
         CALL,"오른쪽","1","포장","판정","거짓","참"]
NESTED="""1 function add
1-1 input x type:integer
1-2 input y type:integer
1-3 output integer
1-4 return x+y
2 function twice
2-1 input a type:integer
2-2 output integer
2-3 return a*2
3 function main
3-1 output integer
3-2 const startValue value:3
3-3 return add(y:twice(3),x:add(x:startValue,y:3))
"""
LOOP="""1 function add
1-1 input x type:integer
1-2 input y type:integer
1-3 output integer
1-4 return x+y
2 function main
2-1 output integer
2-2 var value1 type:integer value:0
2-3 loop mode:times count:4
2-3-1 if value1<6
2-3-1-1 then
2-3-1-1-1 set target:value1 value:add(x:value1,y:2)
2-3-1-2 else
2-3-1-2-1 set target:value1 value:add(x:value1,y:10)
2-4 return value1
"""
def data(raw):return json.loads(raw)
def label(s):return json.dumps(s,ensure_ascii=False,separators=(",",":")).encode()
def call(tool,*args):return data(ok(tool,*args))
def expr_calls(e):
    if not isinstance(e,list):return
    if e and e[0]=="call":yield e
    for x in e:yield from expr_calls(x)

def independent(raw,changes):
    """Directly replace the requested leaf in the original bytes using the *test* addresses."""
    doc=data(raw)
    nodes={n["id"]:n for n in doc["nodes"]}
    for stmt,index,param,before,after in changes:
        expr=nodes[stmt]["attributes"]["value"]
        calls=list(expr_calls(expr))
        launch=calls[index]
        pair,=[pair for pair in launch[2] if pair[0]==param]
        assert pair[1]==before
        pair[1]=after
    del doc["revision"]
    doc["revision"]=sha(label(doc))
    return json.dumps(doc,ensure_ascii=False,separators=(",",":"),sort_keys=True).encode()

def plan(p,rev,changes):
    r=call(TOOL,"plan-args",p,rev,*changes)
    assert sha(label(r["plan"]))==r["ticket"] and r["plan"]["revision"]==rev
    assert r["plan"]["scope"]=="all-executions" and r["plan"]["packageId"]==data(p.read_bytes())["packageId"]
    assert len(r["plan"]["changes"])==len(changes)//7
    return r

def publish(d,p,args,expected,previous,*,want=None):
    raw=p.read_bytes();rev=data(raw)["revision"]
    details=plan(p,rev,args);ticket=details["ticket"];q=d/"candidate.ons"
    edit=[p,rev,q,ticket,*args]
    v=ok(TOOL,"edit-args",*edit).decode().strip()
    assert p.read_bytes()==raw and q.read_bytes()==expected and v==data(expected)["revision"]
    assert call(TOOL,"verify-args",*edit)==dict(verified=True,count=len(args)//7,revision=v)
    assert data(raw)["revision"]!=v
    for i,tool in enumerate([TOOL,previous,FRESH]):
        b=d/f"output{i}.obc"
        ok(tool,"build",q,b)
        assert b.read_bytes()==(d/"output0.obc").read_bytes()
        if want is not None:assert ok(tool,"run",b).decode().strip()==want
    return dict(plan=details,source=sha(raw),image=digest(b),candidate=sha(expected),revision=v)

def i(n):
    return ["unary","-",["integer",str(-n)]] if n<0 else ["integer",str(n)]

def tasks(w,previous):
    rows={}
    for n,m,op in ((3,2,"task.start"),(24,3,"task.scope"),(97,4,"작업.시작")):
        tag=f"list{n}";s=source(n,m,op)
        p=packed(w,tag,s);rev=data(p.read_bytes())["revision"]
        st=uid("2-2",tag);a=uid("1-1",tag)
        listing=call(TOOL,"arg-sites",p,rev,st)
        assert len(listing["calls"])==m
        for k in range(1,m+1):
            target=listing["calls"][k-1]
            assert (target["left"],target["right"])==(k,m+1-k)
            assert target["operation"]==("task.scope" if n==24 else "task.start")
            assert target["target"]["id"]==uid("1",tag)
            d=w/f"{n}-{k}";d.mkdir()
            args=[st,"right",str(m+1-k),"a","integer","3","7"]
            expected=packed(d,tag,source(n,m,op,k)).read_bytes()
            assert expected==independent(p.read_bytes(),[(st,k-1,a,i(3),i(7))])
            row=publish(d,p,args,expected,previous)
            old=rel.prior("slots")["cases"][f"{n}-{k}"]["traces"]["direct"]
            assert sha(expected)==old[-1]["candidate"]
            row["ordinal"]=k;row["previousCommand"]=old[1]["preview"]["command"]
            # The same checked identity can be supplied by name or ID, in both languages.
            other=[listing["statement"]["path"],"오른쪽",str(m+1-k),"@"+a,"정수","3","7"]
            assert plan(p,rev,other)==row["plan"]
            rows[f"{n}-{k}"]=row
        d=w/f"{n}-batch";d.mkdir()
        batch=[];patches=[]
        for k in range(m):
            batch.extend([st,"left",str(k+1),"a","integer","3",str(k+8)])
            patches.append((st,k,a,i(3),i(k+8)))
        rows[f"{n}-batch"]=publish(d,p,batch,independent(p.read_bytes(),patches),previous)
    return rows

def demo(w,previous):
    d=w/"orders";d.mkdir()
    raw=DEMO.read_text(encoding="utf8")
    p=packed(d,"orders",raw)
    seq=[(CALL,1,uid("2-"+str(j+1),"orders"),before,after) for j,(before,after) in
         enumerate([(["text","우유"],["text","차"]),(i(2),i(3)),(["boolean",False],["boolean",True])])]
    expected=independent(p.read_bytes(),seq)
    checkdir=d/"expected";checkdir.mkdir()
    assert packed(checkdir,"orders",raw.replace('포장:거짓, 수량:2, 상품:"우유"','포장:참, 수량:3, 상품:"차"')).read_bytes()==expected
    receipt=publish(d,p,CHANGES,expected,previous,want='[주문표(상품: "우유", 수량: 2, 포장: 거짓, 금액: 4000), 주문표(상품: "차", 수량: 3, 포장: 참, 금액: 6500)]')
    rev=data(p.read_bytes())["revision"]
    assert call(TOOL,"arg-sites",p,rev,CALL)["statement"]["path"]!= "3-2"
    assert all(c["operation"]=="call" and c["left"]==2 and c["right"]==1 for c in receipt["plan"]["plan"]["changes"])
    for j,value in enumerate(("",'따옴표"\\\n\t🥛',"모름",normalize("NFD","우유"),"3 + 4")):
        part=d/str(j);part.mkdir()
        req=[CALL,"left","1",normalize("NFD","상품"),"text","우유",value]
        want=independent(p.read_bytes(),[(CALL,0,uid("2-1","orders"),["text","우유"],["text",value])])
        publish(part,p,req,want,previous)
    return receipt,p

def other(w,previous):
    cases={}
    def run(tag,body,rows,want):
        d=w/tag;d.mkdir()
        p=packed(d,tag,body)
        req=[];expected=[]
        for path,number,key,name,old,new in rows:
            stmt=uid(path,tag);param=uid(key,tag)
            req.extend([stmt,"left",str(number),name,"integer",str(old),str(new)])
            expected.append((stmt,number-1,param,i(old),i(new)))
        cases[tag]=publish(d,p,req,independent(p.read_bytes(),expected),previous,want=want)
    run("inside",NESTED,[("3-3",2,"2-1","a",3,4),("3-3",3,"1-2","y",3,8)],"19")
    run("loop",LOOP,[("2-3-1-1-1",1,"1-2","y",2,3),("2-3-1-2-1",1,"1-2","y",10,1)],"8")
    run("modules",(ROOT/"examples/modules/대회점수.omni").read_text(encoding="utf8"),
        [("5-2",1,"2-2","배수",2,3),("5-2",2,"4-2","배수",2,5)],"[27, 35]")
    run("signed",NESTED.replace("twice(3)","twice(-3)"),[("3-3",2,"2-1","a",-3,-10)],"-14")
    run("large",NESTED,[("3-3",2,"2-1","a",3,10**200)],str(2*10**200+6))
    run("budget",two_calls("3+0",3),[("2-2",2,"1-1","a",3,-4)],None)
    return cases

def guards(w,p,receipt):
    raw=p.read_bytes();rev=data(raw)["revision"];key=receipt["plan"]["ticket"]
    dest=w/"unpublished.ons";cases={}
    def refuse(tag,code,*args,exe=TOOL):
        proc=execute(exe,*args)
        assert proc.returncode and not proc.stdout and code.encode() in proc.stderr,(tag,proc.stderr.decode(),proc.stdout[:50])
        assert not dest.exists() and p.read_bytes()==raw
        assert tag not in cases;cases[tag]=code
    def attempt(tag,body=CHANGES,*,sig=key,stamp=rev,err="E_PATCH",target=dest,exe=TOOL):
        refuse(tag,err,"edit-args",p,stamp,target,sig,*body,exe=exe)
    def replace(index,value):
        seq=CHANGES.copy();seq[index]=value;return seq
    for n in range(6):
        attempt("token"+str(n),sig=("",key.upper(),key[:-1],key+"0",rev,"0"*64)[n])
    attempt("revision",stamp="0"*64,err="E_REVISION")
    attempt("truncated",CHANGES[:-1],err="E_ARGUMENT")
    attempt("order",CHANGES[7:]+CHANGES[:7])
    attempt("extra",CHANGES+CHANGES[:7])
    attempt("missing",CHANGES[:7])
    attempt("sameSiteDifferentCondition",replace(1,"left")[:2]+["2"]+CHANGES[3:])
    attempt("anotherSite",replace(1,"left"))
    attempt("mixedDuplicate",CHANGES+["2-2","left","2","@"+uid("2-1","orders"),"text","우유","커피"])
    for j,(k,v,err) in enumerate([(0,"bad","E_ID"),(1,"up","E_ARGUMENT"),(2,"0","E_ARGUMENT"),
              (2,"-1","E_ARGUMENT"),(2,"+1","E_ARGUMENT"),(2,"1.0","E_ARGUMENT"),(2,"3","E_PATCH"),
              (2,"9"*30,"E_ARGUMENT"),(3,"없는이름","E_PATCH"),(3,"@"+CALL,"E_PATCH"),
              (4,"정수","E_TYPE"),(5,"우 유","E_PATCH"),(6,"우유","E_PATCH"),(6,"커피","E_PATCH"),
              (11,"글자","E_TYPE"),(12,"4","E_PATCH"),(13,"2","E_PATCH"),(13,"1+2","E_PATCH"),
              (13,"2.5","E_PATCH"),(18,"논리","E_TYPE"),(19,"참","E_PATCH"),(20,"모름","E_PATCH"),
              (20,"0","E_PATCH"),(20,"true()","E_PATCH"),(20,"거짓","E_PATCH")]):
        attempt("wrong"+str(j),replace(k,v),err=err)
    for k in ["edit-args","arg-sites","plan-args","verify-args"]:refuse(k,"E_ARGUMENT",k)
    for tag,wrong in (("base",raw),("short",raw[:-10]),("leading",b" "+raw),
                      ("trailing",(p.parent/"candidate.ons").read_bytes()+b" ")):
        q=w/(tag+".bad");q.write_bytes(wrong)
        refuse("different"+tag,"E_EDIT_MISMATCH","verify-args",p,rev,q,key,*CHANGES)
        assert q.read_bytes()==wrong
    q=w/"reserved.ons";q.write_bytes(b"save this")
    attempt("occupied",target=q,err="E_CONFLICT")
    assert q.read_bytes()==b"save this"
    attempt("original",target=p,err="E_CONFLICT")
    r=w/"newbase.ons";r.write_bytes((p.parent/"candidate.ons").read_bytes())
    refuse("newBase","E_REVISION","plan-args",r,rev,*CHANGES)
    refuse("badBase","E_REVISION","arg-sites",r,rev,CALL)
    # An expression containing an integer is not itself a literal.
    for j,(tag,path,index,name,old) in enumerate([("inside","3-3",1,"x",3),("inside","3-3",3,"x",3),
         ("inside","3-3",1,"y",3),("budget","2-2",1,"a",3),("loop","2-3-1-1-1",1,"x",0)]):
        base=w/tag/(tag+".ons");stamp=data(base.read_bytes())["revision"]
        refuse("computed"+str(j),"E_PATCH","plan-args",base,stamp,uid(path,tag),"left",str(index),name,"integer",str(old),"99")
    # Faults in the Omnis editing kernel must not authorize a different edit.
    src=(STAGE/"contracts.omni").read_text(encoding="utf8")
    for name,a,b,args in [("ordinal","있음(total+1-ordinal)","있음(ordinal)",CHANGES),
                          ("before",'반환 "stale"','반환 "allow"',replace(5,"다른값"))]:
        d=w/name;d.mkdir();assert src.count(a)==1
        for f in FILES:
            if f!="contracts.obc":(d/f).write_bytes((STAGE/f).read_bytes())
        changed=d/"wrong.omni";changed.write_bytes(src.replace(a,b).encode())
        ok(FRESH,"build",changed,d/"contracts.obc")
        attempt("kernel"+name,args,err="E_BIND_PROFILE",exe=d/FILES[0])
    # Each destination can acquire a single complete immutable result.
    target=w/"race.ons"
    def write(arg):
        sig=plan(p,rev,arg)["ticket"]
        return execute(TOOL,"edit-args",p,rev,target,sig,*arg)
    variants=[replace(6,item) for item in ("차","커피","과일","딸기")]
    with ThreadPoolExecutor(max_workers=4) as pool:out=list(pool.map(write,variants))
    winner,=[j for j,r in enumerate(out) if r.returncode==0]
    assert all(not r.stdout and b"E_CONFLICT" in r.stderr for j,r in enumerate(out) if j!=winner)
    winner_args=variants[winner];chosen=plan(p,rev,winner_args)
    assert call(TOOL,"verify-args",p,rev,target,chosen["ticket"],*winner_args)["verified"]
    assert write(winner_args).returncode==0
    assert p.read_bytes()==raw and not list(w.glob("*.omnis-*"))
    return dict(refused=cases,race=dict(writers=4,complete=1,conflicts=3,identicalRetry=1))

def collect(w,record=False):
    previous=rel.previous(w)
    launches=tasks(w,previous);print("PASS 9 single task sites and 3 batches",flush=True)
    receipt,p=demo(w,previous)
    language=other(w,previous)
    cleanup="cleanup";d=w/cleanup;d.mkdir()
    src=(ROOT/"examples/tasks/정리순서.omni").read_text(encoding="utf8")
    package=packed(d,cleanup,src)
    st=uid("2-2",cleanup);formal=uid("1-1",cleanup)
    expected=independent(package.read_bytes(),[(st,0,formal,["text","먼저 받은 자원"],["text","새 이름표"])])
    language[cleanup]=publish(d,package,[st,"left","1","이름표","text","먼저 받은 자원","새 이름표"],expected,previous)
    assert language[cleanup]["plan"]["plan"]["changes"][0]["operation"]=="task.cleanup"
    tests=guards(w,p,receipt)
    if record and not SAMPLE.exists():SAMPLE.write_bytes(p.read_bytes())
    assert SAMPLE.read_bytes()==p.read_bytes()
    return dict(toolSha256=tools(),reference=digest(rel.PRIOR),taskCases=launches,
                demo=receipt,other=language,strings=5,tests=tests,modelCalls=0)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        data_out=collect(Path(folder),True)
        save("arguments",data_out)
        print("PASS",len(data_out["other"]),len(data_out["tests"]["refused"]))
