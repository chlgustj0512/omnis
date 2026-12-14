"""Run the Omnis selection program as data on both VMs and compare full ONS files."""
import test_argument_restore as base
from test_argument_restore import (ROOT, TOOL, inputs, make_pair, changeset, restore_expected,
    preview, edge_pairs, ok, read, call, wire, json, release, digest, sha, Path, tempfile)
from review_restore import RestoreSelection, GOLD, QUESTIONS, view
import restore_query as rq
from itertools import combinations
from random import Random
from unicodedata import normalize

OUT=ROOT/"output/restore-query-0.23"
SRC=ROOT/"src/tools/조건찾기.omni"
IMAGE=OUT/"조건찾기.obc"
SCRIPT=ROOT/"src/tools/입력찾기.ps1"
def record(key,data):
    (OUT/(key+".json")).write_bytes((json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode())
def get(key):return json.loads((OUT/(key+".json")).read_bytes())
def exact(name,count=1,**kwargs):return dict(입력=name,개수=count,**kwargs)

# Explicit transcriptions of the earlier twelve tasks. Not model output.
def a(**kw):return exact("a",**kw)
DIRECT=[
 [a(왼쪽=1)],[a(count=2)],[a(현재=10)],[a(현재=10)],[a(왼쪽=1),a(왼쪽=2)],
 [a(이전=3)],[a(왼쪽=4),a(왼쪽=2)],[a(현재=8)],[a(count=2,현재=9)],
 [exact("상품",오른쪽=1,이전="우유")],[exact("수량",오른쪽=1),exact("포장",오른쪽=1)],
 [exact("수량",왼쪽=1)]]

def run(image,*args,exe=TOOL):
    return ok(exe,"run",image,*args).decode().strip()

def probe(w):
    control=w/"seed.obc";fresh=w/"build.obc"
    for tool,dest in ((release.FRESH,control),(TOOL,fresh)):
        ok(tool,"build",SRC,dest)
        assert IMAGE.read_bytes()==dest.read_bytes()
    cases=[]
    def check(columns,rows,groups,expected):
        args=["--arg",wire(columns),"--arg",wire(rows),"--arg",groups]
        actual=run(IMAGE,*args)
        assert actual==expected,(args,actual,expected)
        assert run(control,*args,exe=release.FRESH)==actual
        cases.append(dict(args=args,result=actual))
    header=["상품","위치"];cells=[["차","오른쪽"],["차","왼쪽"],["우유","왼쪽"]]
    term=lambda k,v:'일치(열:'+wire(k)+',내용:'+wire(v)+')'
    clause=lambda n,*atoms:f'정확히(개수:{n},조건들:['+','.join(atoms)+'])'
    one=term("상품","차");other=term("위치","오른쪽");item=clause(1,one)
    def fail(code):return '실패("E_QUERY_'+code+'")'
    for code,headers,rows,terms in [
        ("EMPTY",header,cells,[]),("EMPTY",header,cells,[clause(0,one)]),
        ("EMPTY",header,cells,[clause(-1,one)]),("EMPTY",header,cells,[clause(1)]),
        ("HEADER",["상품","상품"],cells,[item]),("HEADER",["상품",""],cells,[item]),
        ("COLUMN",header,cells,[clause(1,term("품목","차"))]),
        ("REPEAT",header,cells,[clause(1,one,one)]),
        ("WIDTH",header,[cells[0],["차"]],[item]),("WIDTH",header,[["차","",""]],[item]),
        ("MANY",header,cells,[item]),("FEW",header,[],[item]),
        ("FEW",header,cells,[clause(3,one)]),
        ("OVERLAP",header,cells,[clause(2,one),clause(1,other)]),
        ("MANY",header,cells,[item,clause(1,term("상품","물"))])]:
        check(headers,rows,"["+",".join(terms)+"]",fail(code))
    check(header,cells,"["+clause(2,one)+"]","성공([1, 2])")
    check(header,cells,"["+clause(1,one,other)+"]","성공([1])")
    rng=Random(29814)
    for n in (1,3,24,97,256):
        rows=[[str(i%4),str(i)] for i in range(n)]
        rng.shuffle(rows)
        for j in range(6):
            val=str(rng.randrange(n+1))
            k=j%2
            picks=[i+1 for i,row in enumerate(rows) if row[k]==val]
            count=max(1,len(picks))
            check(header,rows,"["+clause(count,term(header[k],val))+"]",
                "성공("+str(picks)+")" if picks else fail("FEW"))
    return cases

def refused():
    v=view("orders");valid=wire(dict(찾기=[exact("상품")]))
    for payload in [None,1,False,{},{"찾기":True},{"찾기":[0]},{"찾기":[{}]},
            {"찾기":[{"입력":"상품"}]},{"찾기":[exact("수량",왼쪽=0)]},
            {"찾기":[exact("수량",과거=2)]},{"찾기":[exact("포장",현재=None)]},
            {"찾기":[exact("수량",현재=3.0)]},{"찾기":[exact("상품",문장="1")]},
            {"찾기":[exact("상품",count=True)]},{"찾기":[exact("상품",count="1")]},
            {"찾기":[exact("상품",count=0)]},{"찾기":[exact("")]},
            {"찾기":[exact("상품",현재="차\x00") ]},{"찾기":[exact("상품\x00")]},
            {"찾기":[exact("상품")],"승인":True}]:
        yield rq.arguments,(v,v.key,wire(payload))
    for bad in ['{"찾기":[],"찾기":[]}',valid.replace('"개수":','"개수":2,"개수":'),"","x"*8193]:
        yield rq.arguments,(v,v.key,bad)
    yield rq.arguments,(v,"0"*64,valid)
    yield rq.arguments,(RestoreSelection(v.raw+" ",v.key),v.key,valid)
    for bad in ["성공([1, 1])","성공([1, 4])","성공([2, 1])","성공([0])","성공([])","성공([1])\n",
                '실패("E_QUERY_WIDTH")','실패("OTHER")',"성공([1]) 다른 명령"]:
        yield rq.selection,(v,v.key,bad)
    yield rq.selection,(v,"1"*64,"성공([1])")

def pairs(w):
    for tag,src,ref in inputs():
        d=w/tag;d.mkdir()
        yield tag,*make_pair(d,tag,src,ref)
    for tag,x,y in edge_pairs(w):
        d=w/tag;d.mkdir()
        yield tag,*changeset(d,tag,x,y)

def compare(w):
    checks=probe(w)
    rejected=[]
    for fn,args in refused():
        try:fn(*args)
        except ValueError:rejected.append([fn.__name__,args[1],str(args[-1])[:180]])
        else:raise AssertionError(args)
    cases={};manual=[];extra=[]
    saved=read("restore")["cases"]
    for tag,basis,panel in pairs(w):
        assert panel==saved[tag]["panel"]
        v=RestoreSelection(wire(panel["menu"]),basis[-1])
        rows=v.rows()
        def locate(groups):
            payload=wire(dict(찾기=groups)) if type(groups) is list else groups
            args=rq.arguments(v,v.key,payload,model=False)
            reply=run(IMAGE,*args)
            selection=rq.selection(v,v.key,reply)
            return dict(request=payload,result=reply,picked=list(selection))
        def detail(i):
            row=rows[i-1]
            return exact(row["input"]["name"],왼쪽=row["left"],문장=row["statement"]["id"])
        done={}
        for count in range(1,len(rows)+1):
            for ids in combinations(range(1,len(rows)+1),count):
                record_data=locate([detail(i) for i in reversed(ids)])
                assert record_data["picked"]==list(ids)
                key=".".join(map(str,ids))
                target=saved[tag]["sets"][key]
                plan=preview(basis,record_data["picked"])
                assert plan==target["plan"]
                dst=basis[0].parent/(key+".ons")
                params=[*basis,dst,plan["ticket"],*map(str,record_data["picked"])]
                ok(TOOL,"undo-args",*params)
                assert call(TOOL,"verify-undo",*params)["verified"]
                assert dst.read_bytes()==restore_expected(basis,panel,ids)
                assert digest(dst)==target["candidate"]
                done[key]=dict(**record_data,sha256=digest(dst))
        cases[tag]=done
        for j,(name,question) in enumerate(QUESTIONS):
            if name!=tag:continue
            result=locate(DIRECT[j])
            assert result["picked"]==list(GOLD[j]),(j,result)
            manual.append(dict(index=j,tag=tag,question=question,**result))
        def test(groups,want):
            result=locate(groups)
            assert result["picked"]==want,(tag,result)
            extra.append(dict(tag=tag,**result))
        if tag=="orders":
            test([exact("수량",현재="3")],[])
            test([exact("수량",현재=3,이전=2,함수="주문",동작="call")],[2])
            test([exact("포장",현재=True,이전=False)],[1])
            test([exact("포장",현재=1)],[])
            test([exact("상품",현재='")]),정확히(개수:1')],[])
            test([exact("상품"),exact("상품",현재="차")],[])
            test([exact("상품"),exact("없는입력")],[])
        elif tag=="large":test([a(현재=10**200)],[1])
        elif tag=="signed":test([a(현재=-10,이전=-3)],[1])
        elif tag=="minus-zero":
            test([a(이전=0)],[])
            test('{"찾기":[{"입력":"a","개수":1,"이전":-0}]}',[1])
        elif tag=="plus":test([a(이전=3)],[])
        elif tag=="odd-text":
            odd=rows[1]["input"]["value"][1]
            test([exact("상품",현재="")],[1]);test([exact("상품",현재=odd)],[2])
            test([exact("상품",현재=normalize("NFC",odd))],[])
        elif tag=="loop":test([exact("y",왼쪽=1)],[])
    assert sum(map(len,cases.values()))==50 and len(manual)==12
    assert sum(bool(x["picked"]) for x in manual)==8
    return dict(source=digest(SRC),image=digest(IMAGE),tools=base.tools(),matrix=checks,rejected=rejected,
                subsets=cases,direct=manual,edges=extra)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as w:
        report=compare(Path(w));record("checks",report)
        print("PASS",[(k,len(v)) for k,v in report.items() if type(v) in (dict,list)])
