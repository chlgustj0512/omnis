"""Use only direct child processes on synthetic fixtures. Never invoke a shell with model text."""
from test_type_table import (EXE,BEFORE,ROOT,OUT,checked,digest,save,get,PRIOR,read,Path,
                              tempfile,sys,patch,json)
from test_operand_view import SAMPLE,star,trace,links
from test_common_table import SOURCE,project
from test_typed_lookup import report
from operand_lookup import wire,key
from source_fixture import pin,fixed_id
from review_restore import Counts
from review_fold_file import sample
from statistics import median
from verify_layout import stable
from decode_instructions import decode

def fetch(exe,args):
    code,raw,err,perf=sample([exe,*args])
    assert code==0 and not err,(args[:5],err)
    return json.loads(raw),perf

def fixture(w,name):
    if name.startswith("list"):
        n=int(name[4:])
        path=w/f"values{n}.omni"
        code="1 함수 조사\n1-1 output list<integer>\n1-2 반환 "+wire([777,*range(1001,1000+n-1),777])
        if not path.exists():path.write_bytes(pin(code,name,1,True).encode())
        return [path]
    if name in ("stars","lights","signal","main"):return [SAMPLE]
    return [links.SAMPLE,*trace.example()[1:]]

def args(q):
    t,x,a=q
    return [str(t),wire(a),x]
def small(a):return [s.name if isinstance(s,Path)else s for s in a]

def index(doc):
    return dict(format="omnis-operand-index/1",session=key(wire(doc)),target=doc["target"],
        kept=bool(doc["selected"].get("slot")),rows=len(doc["rows"]),types=doc["types"])

def cross(w):
    ref=read(PRIOR/"typed-lookup.json")
    docs=get("operand-view")["views"]
    assert docs==read(PRIOR/"operand-view.json")["views"]
    views={};results=[]
    for name,doc in docs.items():
        cmd=["layout",*fixture(w,name),"--index",doc["target"]]
        v=json.loads(checked(EXE,*cmd).stdout)
        assert v==index(doc)
        views[name]=v
        if not v["kept"]:
            r=json.loads(checked(EXE,*cmd[:-2],"--find",v["target"],v["session"],"1","[]","1").stdout)
            assert r==dict(status="unresolved",reason="E_OMITTED")
    for c in ref["cases"]:
        v=views[c["name"]]
        reply=json.loads(checked(EXE,"layout",*fixture(w,c["name"]),"--find",v["target"],v["session"],*args(c["query"])).stdout)
        assert reply==c["reply"] and c["stamp"]==v["session"]
        results.append(reply)
    return dict(views=views,replies=results)

def guards(w):
    doc=get("operand-view")["views"]["stars"];s=key(wire(doc));uid=doc["target"]
    cmd=["layout",SAMPLE,"--find",uid]
    errors=[]
    for bad in (["01","[]","3"],["1","[1,]","+"],["1","[0]","+"],["1","[01]","+"],["1","[1,1,1]","+"],
                ["1","[1]x","+"],["1","1","+"],["1","[1,1] ","+"],["1","[-1]","+"],["0","[]","2"],
                ["6","[]","2"],["1","[6]","+"],["2147483647","[]","+"],["1","[1,2","+"],["1","[1,2,3]","+"],["-1","[]","2"]):
        checked(EXE,*cmd,s,*bad,fail="E_QUERY");errors.append(bad)
    for bad in ([s,"1"],[s,"1","[1]","+", "--summary"],[s,"1","[1]","+","--index",uid]):
        checked(EXE,*cmd,*bad,fail="E_ARGUMENT")
    checked(EXE,"layout",SAMPLE,"--find",star(2),s,"1","[]","3",fail="E_SNAPSHOT")
    checked(EXE,*cmd,"0"*64,"1","[1]","+",fail="E_SNAPSHOT")
    copy=w/SAMPLE.name
    copy.write_bytes(SAMPLE.read_bytes().replace(b"10 +",b"12 +"))
    before=digest(copy)
    checked(EXE,"layout",copy,"--find",uid,s,"1","[1]","+",fail="E_SNAPSHOT")
    assert digest(copy)==before!=digest(SAMPLE)
    out=[]
    for kind,text,values in [
       ("목록<정수>",wire([777,*range(1001,1259),777]),[(1,"777","E_MULTIPLE"),(1,"1258",520),(1,"1000","E_MISSING")]),
       ("글자",'"가😀\\"+"',[(4,'가😀"+',3),(4,"가","E_MISSING")]),
       ("글자",'""',[(4,"",3),(4," ","E_MISSING")]),
       ("글자",'"unknown"',[(4,"unknown",3),(5,"unknown","E_MISSING")])]:
        name="경계"+str(len(out));src=w/(name+".omni");image=src.with_suffix(".obc")
        src.write_bytes(pin(f"1 함수 main\n1-1 출력 {kind}\n1-2 반환 {text}",name,1,True).encode())
        checked(EXE,"build",src,image)
        vid=fixed_id(name+"/1/1")
        data=json.loads(checked(EXE,"layout",src,"--operands",vid).stdout)
        operands=[];decode(image.read_bytes(),operands)
        assert len(data["rows"])==len(operands)
        for t,value,expected in values:
            matches=[a["pc"] for a in operands if (a["type"],a["data"],a["inputs"])==(t,value,[])]
            wanted=matches[0] if len(matches)==1 else "E_MULTIPLE"if matches else"E_MISSING"
            assert expected==wanted,(kind,value,wanted)
            got=json.loads(checked(EXE,"layout",src,"--find",vid,key(wire(data)),str(t),"[]",value).stdout)
            assert got.get("pc",got.get("reason"))==expected
            out.append(got)
    return dict(malformed=errors,stale=3,invalidOptions=3,crossBoundary=out)
def run(w):
    return dict(binary=digest(EXE),cross=cross(w),guards=guards(w))

def measure(w,rounds=5):
    # Both start with the same file and pinned function. The old helper has
    # already been built. Separate preparation, search and complete process costs.
    refs=read(PRIOR/"typed-lookup.json")["cases"]
    helper=w/"정확한위치.obc";checked(EXE,"build",SOURCE,helper)
    items=[];count=Counts()
    for i in (0,6,8,10,11):
        row=refs[i];name=row["name"];doc=get("operand-view")["views"][name]
        path=fixture(w,name);base=["layout",*path]
        uid=doc["target"];sid=row["stamp"]
        v=report(doc);query=wire([sid,*row["query"]])
        before=project(v,query)[0];after=[*base,"--find",uid,sid,*args(row["query"])]
        hold=row["reply"].get("reason")
        expected='실패("'+hold+'")'if hold else"성공("+str(row["reply"]["pc"])+")"
        cases={};samples=[]
        for j in range(rounds):
            for path_id in (("prior","current")if (i+j)%2==0 else("current","prior")):
                old=path_id=="prior"
                start=[*base,"--operands"if old else"--index",uid]
                first,pre=fetch(EXE,start)
                assert first==(doc if old else index(doc))
                if old:
                    second=["run",helper,*before]
                    code,data,err,perf=sample([EXE,*second])
                    answer=data.decode().strip()
                    assert not code and not err and answer==expected
                    if not hold:assert v.resolve(sid,wire(dict(pc=int(answer[3:-1]))))==row["reply"]
                else:
                    second=after
                    answer,perf=fetch(EXE,second);assert answer==row["reply"]
                transcript=wire([small(start),first,small(second),answer])
                info=dict(bytes=len(transcript.encode()),tokens=count(transcript))
                assert cases.setdefault(path_id,info)==info
                samples.append(dict(round=j,arm=path_id,initial=pre,search=perf))
        items.append(dict(index=i,name=name,paths=cases,samples=samples,summary=summarize(samples)))
    return dict(binary=digest(EXE),helper=digest(helper),cases=items)
def summarize(samples):
    result={}
    for arm in ("prior","current"):
        a=[s for s in samples if s["arm"]==arm]
        result[arm]=dict(totalMs=round(median(r["initial"]["ms"]+r["search"]["ms"]for r in a),3),
            maxBytes=max(max(r["initial"]["peakWorkingSet"],r["search"]["peakWorkingSet"])for r in a))
    return result
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    timing="--time"in sys.argv
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=(measure if timing else run)(Path(d))
    save("find-time"if timing else"find",r)
    print("PASS",len(r["cases"])if timing else len(r["cross"]["replies"]))
