"""Batch equivalence, atomic rejection and measured current CLI command sequences."""
from test_signatures import EXE,BEFORE,ROOT,PRIOR,get,save,Path,checked,digest,patch,json,sys,tempfile,read
from signature_cases import TASKS
from test_native_find import args,fetch,small,index,wire,key,Counts,median
from test_instruction_games import VALUE,TARGET,SAMPLE,calls
from trial_signatures import mapping
import test_native_find as single
from source_fixture import fixed_id,pin
from review_type_table import answer

def invoke(*a):return json.loads(checked(EXE,*a).stdout)
def upfront(p,uid,opts=()):
    doc=invoke("layout",p,*opts,"--operands",uid)
    assert doc==json.loads(checked(BEFORE,"layout",p,*opts,"--operands",uid).stdout)
    prior=index(doc)
    shapes=[]
    for _,_,_,ty,x,ins in doc["rows"]:
        if [ty,*ins]not in shapes:shapes.append([ty,*ins])
    current=invoke("layout",p,*opts,"--signatures",uid)
    assert current==dict(prior,format="omnis-signatures/1",signatures=shapes)
    assert invoke("layout",p,*opts,"--index",uid)==prior
    return doc,current
def batch(queries):
    return [str(len(queries)),*(s for q in queries for s in args(q))]
def check(p,uid,queries,opts=()):
    doc,view=upfront(p,uid,opts);s=view["session"]
    ref=[invoke("layout",p,*opts,"--find",uid,s,*args(q))for q in queries]
    expected=[answer(doc,q) if view["kept"]else dict(status="unresolved",reason="E_OMITTED")for q in queries]
    assert expected==ref
    many=invoke("layout",p,"--find-many",uid,s,*batch(queries),*opts)
    assert many==dict(format="omnis-find-many/1",session=s,target=uid,results=ref)
    return dict(menu=view,results=ref)
def stale(w):
    # Only the imported library changed. Same fixed target, same spelling.
    src=json.loads(calls.LIB.read_bytes());lib=w/"점수.ons";lock=w/"점수.lock"
    checked(EXE,"patch",calls.LIB,src["revision"],lib,VALUE,"value","5")
    checked(EXE,"lock",lock,lib,"경기","리그")
    a=["--lock",calls.LOCK,"--library",calls.LIB]
    b=["--lock",lock,"--library",lib]
    before=upfront(SAMPLE,TARGET,a)[1]
    after=upfront(SAMPLE,TARGET,b)[1]
    assert after["session"]!=before["session"]
    qs=[[1,"+",[1,1]],[1,"2",[]]]
    for opts,stamp,err in ((b,before,"E_SNAPSHOT"),(a,after,"E_SNAPSHOT"),
            (["--lock",calls.LOCK,"--library",lib],before,"E_REVISION")):
        assert not checked(EXE,"layout",SAMPLE,*opts,"--find-many",TARGET,stamp["session"],*batch(qs),fail=err).stdout
    assert check(SAMPLE,TARGET,qs,b)["menu"]==after
    return dict(before=before,after=after,rejected=3)

def run(w):
    with patch.multiple(single,EXE=EXE,get=get):
        basic=single.run(w)
    assert basic==dict(read(PRIOR/"find.json"),binary=digest(EXE))
    all_cases={}
    for name,doc in get("operand-view")["views"].items():
        p,*opts=single.fixture(w,name)
        qs=[[ty,x,a]for pc,st,line,ty,x,a in doc["rows"][:4]]
        all_cases[name]=check(p,doc["target"],qs or [[1,"0",[]]],opts)
    assert any(not row["menu"]["kept"] for row in all_cases.values())
    # Same-spelling result types must never be resolved by name alone.
    assert mapping(dict(types=[[1,"R"],[2,"R"],[3,"S"]],signatures=[[1],[2],[3],[1],[1,1],[1,2]]))=={"상수 S":(3,[])}
    cases=get("frozen");cases_by_name={}
    for name,info in cases["programs"].items():
        qs=[[t,x,a]for k,_,t,x,a,_ in cases["questions"]if k==name]
        row=check(TASKS/(name+".omni"),info["uid"],qs)
        assert [r.get("pc",r.get("reason"))for r in row["results"]]==[q[-1]for q in cases["questions"]if q[0]==name]
        cases_by_name[name]=row
    p=w/"long.omni";p.write_bytes(pin("1 함수 검사\n1-1 출력 목록<정수>\n1-2 반환 "+wire([0,*range(1,259),0]),"group",1,True).encode())
    uid=fixed_id("group/1/1")
    qs=[[1,str(k),[]]for k in (0,1,127,128,129,256,258,259,127)]
    long=check(p,uid,qs)
    assert long["menu"]["signatures"]==[[1]] and long["menu"]["rows"]==260
    assert long["results"][0]["reason"]=="E_MULTIPLE" and long["results"][2]==long["results"][-1]
    base=["layout",p,"--find-many",uid,long["menu"]["session"]]
    invalid=[]
    for opts,err in [(["0"],"E_QUERY"),(["01"],"E_QUERY"),(["129"],"E_QUERY"),
          (["2","1","[]","1"],"E_ARGUMENT"),(["2","1","[]","1","99","[]","8"],"E_QUERY"),
          (["2","1","[]","1","1","[1,]","7"],"E_QUERY"),(["1","1","[]","1","--index",uid],"E_ARGUMENT")]:
        out=checked(EXE,*base,*opts,fail=err)
        assert not out.stdout
        invalid.append(err)
    p.write_bytes(p.read_bytes().replace(b",100,",b",900,"))
    assert not checked(EXE,*base,*batch(qs),fail="E_SNAPSHOT").stdout
    # Literal tokens are data, even for flags and empty arguments.
    p=w/"words.omni";p.write_bytes(pin('1 함수 검사\n1-1 출력 목록<글자>\n1-2 반환 ["","한글","--library","a\\"b","😀"]',"group",1,True).encode())
    words=check(p,uid,[[4,x,[]] for x in ("","한글","--library",'a"b',"😀"," ")])
    assert all(r.get("pc")for r in words["results"][:-1]) and words["results"][-1]["reason"]=="E_MISSING"
    maximum=invoke("layout",p,"--find-many",uid,words["menu"]["session"],*batch([[4,"",[]]]*128))
    assert maximum["results"]==[words["results"][0]]*128
    return dict(binary=digest(EXE),basic=basic,examples=all_cases,new=cases_by_name,guard=invalid,
                cross=long,text=words,maximum=128,links=stale(w))
def summary(samples):
    out={}
    for arm in ("one","many"):
        rows=[r for r in samples if r["arm"]==arm]
        out[arm]=dict(ms=round(median(sum(s["ms"] for s in r["calls"])for r in rows),3),
                 peakWorkingSet=max(s["peakWorkingSet"]for r in rows for s in r["calls"]))
    return out
def measure(n=7):
    cost=Counts();data={}
    for name in ("소량","재고","장부"):
        p=TASKS/(name+".omni")
        doc=get("queries")["new"][name]
        view=doc["menu"];uid=view["target"];stamp=view["session"]
        qs=[q[2:5] for q in get("frozen")["questions"]if q[0]==name]
        one=[["layout",p,"--find",uid,stamp,*args(q)]for q in qs]
        many=["layout",p,"--find-many",uid,stamp,*batch(qs)]
        initial=["layout",p,"--signatures",uid]
        samples=[];measurements={}
        for i in range(n):
            for arm in (["one","many"]if i%2==0 else["many","one"]):
                transcript=[];steps=[];results=[]
                for j,cmd in enumerate([initial,*(one if arm=="one"else[many])]):
                    value,perf=fetch(EXE,cmd)
                    transcript.extend([small(cmd),value]);steps.append(perf)
                    if j==0:assert value==view
                    elif arm=="one":results.append(value)
                    else:results=value["results"]
                assert results==doc["results"]
                tok=cost(wire(transcript))
                assert measurements.setdefault(arm,tok)==tok
                samples.append(dict(arm=arm,calls=steps))
        data[name]=dict(tasks=len(qs),samples=samples,summary=summary(samples),transport=measurements)
    return dict(binary=digest(EXE),cases=data)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--time"in sys.argv:
        a=measure();save("timing",a)
        for k,v in a["cases"].items():print(k,v["summary"],v["transport"])
    else:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
        save("queries",r);print("PASS",len(r["examples"]),len(r["new"]))
