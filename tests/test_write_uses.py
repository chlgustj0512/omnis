"""Check direct use sites against hand-labelled paths and native read ordinals."""
from itertools import permutations
import json
from pathlib import Path
import tempfile
from unicodedata import normalize
from test_build_collections import (ROOT,OUT,FRESH,TOOL,STAGE,FILES,EXAMPLE,PRIOR,previous,
                                    digest,uid,packed,pin,revision,compare,ok,rejected,execute)
from test_write_history import refuse
from use_selection import destinations,review_use

LABELS=("포장","배달","매장")
QUERY=("주함수","input","준비","시간")
FILTER=("--into","분","--write","set")
def source(order,n=2):
    text=EXAMPLE.read_text(encoding="utf8")
    for j,i in enumerate(order):
        left=f"1-{5+2*j} 상수 "
        text=text.replace(left+LABELS[j]+" 값:",left+LABELS[i]+" 값:")
    return text+"".join(f"\n{i} 함수 예비{i}\n{i}-1 출력 정수\n{i}-2 반환 {i}\n" for i in range(3,n+1))

def result(i=None):
    return [25 if j==i else 10 for j in range(3)]

def find(p,flags=("--uses",),exe=TOOL):
    return json.loads(ok(exe,"find-reads",p,revision(p),*QUERY,*FILTER,*flags))

def sites(w):
    cases={}
    head="""1 함수 주함수
1-1 출력 정수
1-2 상수 a 값:2
1-3 변수 x 종류:정수 값:1
"""
    def add(name,body,want,unreached=(),tail="1-9 반환 x\n"):
        cases[name]=(head+body+tail,want,unreached)
    end={"1-9":[0]}
    read="1-4 상수 y 값:x\n"
    inc="1-5 바꾸기 대상:x 값:x+x\n"
    change="1-5 바꾸기 대상:x 값:0\n"
    add("reread",read+inc,{"1-3":{"1-4":[0],"1-5":[0,1]},"1-5":end,"1-4":{}})
    add("cut",change,{"1-3":{},"1-5":end})
    add("copy",read+change,{"1-3":{"1-4":[0]},"1-4":end,"1-5":{}},tail="1-9 반환 y\n")
    add("ordinal","1-4 상수 y 값:a+x*a+x\n",{"1-3":{"1-4":[1,3],**end}})
    add("call","1-4 상수 y 값:더하기(x)+더하기(x)\n",{"1-3":{"1-4":[0,1],**end},"1-4":{},"2-3":{"2-4":[0]}},
        tail="1-9 반환 x\n2 함수 더하기\n2-1 입력 i 종류:정수\n2-2 출력 정수\n2-3 상수 x 값:i\n2-4 반환 x+1\n")
    add("list","1-4 상수 y 값:목록.교체([a,x],x,a+x)\n",{"1-3":{"1-4":[1,2,4],**end}})
    add("skip","1-4 상수 y 값:(거짓 그리고 x=1) 또는 ((참 또는 x=2) 그리고 x=3)\n",{"1-3":{"1-4":[2],**end}})
    add("short","1-4 상수 y 값:거짓 그리고 x=1\n1-5 상수 z 값:참 또는 x=2\n",{"1-3":end})
    branch="1-4 조건 값:x=1\n1-4-1 참일때\n1-4-1-1 바꾸기 대상:x 값:3\n1-4-2 거짓일때\n1-4-2-1 상수 y 값:x\n"
    add("branch",branch,{"1-3":{"1-4":[0],"1-4-2-1":[0],**end},"1-4-1-1":end})
    add("false",branch.replace("x=1","거짓"),{"1-3":{"1-4-2-1":[0],**end},"1-4-1-1":{}},("1-4-1-1",))
    add("true",branch.replace("x=1","참"),{"1-3":{},"1-4-1-1":end,"1-4-2-1":{}},("1-4-2-1",))
    add("return",branch.replace("바꾸기 대상:x 값:3","반환 x+1"),
        {"1-3":{"1-4":[0],"1-4-1-1":[0],"1-4-2-1":[0],**end}})
    add("match","1-4 대조 값:있음(x)\n1-4-1 경우 패턴:있음(v)\n1-4-1-1 반환 x\n1-4-2 경우 패턴:없음\n",
        {"1-3":{"1-4":[0],"1-4-1-1":[0],**end}})
    times="1-4 반복 방식:정해진횟수 횟수:"
    step="1-4-1 바꾸기 대상:x 값:x+1\n"
    for count in ("0","1","2","x"):
        initial={"1-4-1":[0]} if count!="0" else {}
        if count in ("0","x"): initial.update(end)
        if count=="x": initial["1-4"]=[0]
        final={} if count=="0" else end.copy()
        if count in ("2","x"): final["1-4-1"]=[0]
        add("round"+count,times+count+"\n"+step,{"1-3":initial,"1-4-1":final},("1-4-1",) if count=="0" else ())
    add("each","1-4 반복 방식:각각 모음:[x,x] 이름:k\n"+step,
        {"1-3":{"1-4":[0,1],"1-4-1":[0]},"1-4-1":{"1-4-1":[0],**end}})
    add("while","1-4 반복 방식:동안 조건값:x<3\n"+step+"1-4-2 건너뜀\n",
        {"1-3":{"1-4":[0],"1-4-1":[0],**end},"1-4-1":{"1-4":[0],"1-4-1":[0],**end}})
    add("break","1-4 반복 방식:계속\n"+step+"1-4-2 중단\n",
        {"1-3":{"1-4-1":[0]},"1-4-1":end})
    for jump in ("중단","건너뜀"):
        body=times+"2\n1-4-1 반복 방식:계속\n1-4-1-1 바꾸기 대상:x 값:x+1\n"+f'1-4-1-2 {jump} 대상:"1-4"\n'
        add("outer"+jump,body,{"1-3":{"1-4-1-1":[0]},"1-4-1-1":end if jump=="중단" else {"1-4-1-1":[0],**end}})
    shadow=branch.replace("바꾸기 대상:x 값:3","변수 y 종류:정수 값:1\n1-4-1-2 바꾸기 대상:x 값:y").replace("1-4-2-1 상수 y 값:x","1-4-2-1 상수 y 값:3\n1-4-2-2 바꾸기 대상:x 값:y")
    add("binding",shadow,{"1-4-1-1":{"1-4-1-2":[0]},"1-4-2-1":{"1-4-2-2":[0]}})
    records={}
    for name,(text,want,unreached) in cases.items():
        pkg=packed(w,name,text)
        rev=revision(pkg)
        ids=[uid(p,name) for p in want]
        report=json.loads(ok(TOOL,"uses-of",pkg,rev,*ids))
        assert report["revision"]==rev and report["analysis"]=="possible"
        assert [r["statement"] for r in report["writes"]]==ids
        refs={}
        for row,(key,expected) in zip(report["writes"],want.items(),strict=True):
            assert row["onPath"]==(key not in unreached)
            actual={r["statement"]:r["indices"] for r in row["uses"]}
            assert len(actual)==len(row["uses"]) and actual=={uid(k,name):v for k,v in expected.items()},(name,key,actual,expected)
            for where,indices in actual.items():
                if where not in refs: refs[where]=json.loads(ok(TOOL,"read-refs",pkg,where))["reads"]
                for index in indices:
                    assert refs[where][index]["target"]["id"]==row["binding"]
        records[name]=dict(source=text,sha256=digest(pkg),expected=want,unreached=list(unreached),report=report)
    return records


def demo(w,old):
    records={}
    for j,order in enumerate(permutations(range(3))):
        work=w/f"case{j}";work.mkdir()
        tag=f"order{j}" if j else "order"
        text=source(order);p=packed(work,tag,text)
        before=digest(p);rev=revision(p)
        q=find(p)
        labels=destinations(q,rev,"분",p.read_bytes())
        assert list(labels)==[LABELS[i] for i in order]
        for flag in ("--writes","--history"):
            assert find(p,(flag,))==find(p,(flag,),old)
        # All three calls have the same input. Two also have identical
        # preceding expressions. The direct destination still distinguishes them.
        hh=find(p,("--history",))
        assert hh["origins"][hh["matches"][2]["previous"][0]]["expression"]==hh["origins"][hh["matches"][1]["previous"][0]]["expression"]
        raw=json.loads(ok(TOOL,"uses-of",p,rev,*[v["statement"] for v in q["matches"]]))
        assert raw["writes"]==[{k:v[k] for k in ("statement","binding","onPath","uses")} for v in q["matches"]]
        row=records[str(j)]=dict(original=compare(work,old,p,result()),revision=rev,order=order,query=q,changes={})
        if not j: (OUT/"주문시간.ons").write_bytes(p.read_bytes())
        for i,label in enumerate(LABELS):
            pos=order.index(i)
            key=f"1-{4+pos*2}";sid=uid(key,tag);sink=uid(f"1-{5+pos*2}",tag)
            params=dict(into="분",scope="statement",value=25)
            draft=review_use(TOOL,p,rev,*QUERY,**params,destination=normalize("NFD",label))
            assert draft==review_use(TOOL,p,rev,*QUERY,**params,destination_id=sink)
            assert draft.selected.identity==sid and labels[label]==(sink,draft.selected)
            for ver,target,scope in ((rev,sink,"statement"),("0"*64,sid,"statement"),(rev,sid,"iteration")):
                refuse(draft.confirmed,revision=ver,statement=target,scope=scope)
            dest=work/(label+".ons")
            req=draft.confirmed(revision=rev,statement=sid,scope="statement").arguments(dest)
            stamp=ok(TOOL,"edit-members",*req).decode().strip()
            proof=json.loads(ok(TOOL,"verify-members",*req))
            assert proof=={"count":1,"verified":True,"revision":stamp}
            prior=work/(label+"-old.ons")
            ok(old,"edit-members",p,rev,prior,*req[3:])
            assert json.loads(ok(old,"verify-members",*req))==proof
            s=work/(label+"-manual.omni")
            line=f"{key} 바꾸기 대상:분 값:준비("
            s.write_bytes(pin(text.replace(line+"기본시간)",line+"25)"),tag,0,True).encode())
            manual=s.with_suffix(".ons");ok(FRESH,"pack",manual,s)
            assert manual.read_bytes()==dest.read_bytes()==prior.read_bytes()
            row["changes"][label]={**compare(work,old,dest,result(i)),"proof":proof,"request":req[3:]}
            if not j: (OUT/dest.name).write_bytes(dest.read_bytes())
        assert digest(p)==before
    return records

def guards(w,base):
    p=w/"case0/order.ons";rev=revision(p)
    single=uid("1-6","order")
    new=w/"case0/배달.ons";before=digest(p);candidate=digest(new)
    none=w/"never.ons";errors=[]
    def deny(code,verb,*args):
        rejected(code,TOOL,verb,*args);assert not none.exists();errors.append(code)
    deny("E_ARGUMENT","uses-of",p,rev)
    deny("E_ID","uses-of",p,rev,single,"1-4")
    deny("E_ARGUMENT","uses-of",p,rev,single,uid("1-10","order"))
    deny("E_REVISION","uses-of",p,revision(new),single)
    deny("E_ARGUMENT","find-reads",p,rev,*QUERY,"--uses")
    for bad in ("--writes","--list","--branches","--history","--uses"):
        deny("E_ARGUMENT","find-reads",p,rev,*QUERY,*FILTER,"--uses",bad)
    deny("E_REVISION","find-reads",p,revision(new),*QUERY,*FILTER,"--uses")
    req=base["changes"]["배달"]["request"]
    for verb,dest in (("edit-members",none),("verify-members",new)):
        deny("E_ARGUMENT",verb,p,rev,dest,*req,"--uses")
        deny("E_REVISION",verb,p,revision(new),dest,*req)
    deny("E_EDIT_MISMATCH","verify-members",p,rev,new,*base["changes"]["포장"]["request"])
    bundle=json.loads(ok(TOOL,"find-reads",p,rev,*QUERY,*FILTER,"--uses","--and",*QUERY,*FILTER,"--history"))
    assert bundle=={"revision":rev,"queries":[{k:v for k,v in find(p,(mode,)).items() if k!="revision"}
                                                for mode in ("--uses","--history")]}
    assert find(p,("--uses","--site-id",single))["matches"][0]["uses"]==base["query"]["matches"][1]["uses"]
    for scope in (None,"iteration","unknown"):
        assert review_use(None,None,None,*QUERY,into="분",value=25,scope=scope,destination="배달") is None
    args=dict(into="분",scope="statement",value=25)
    assert review_use(None,None,None,*QUERY,**args) is None
    refuse(review_use,TOOL,p,rev,*QUERY,**args,destination="기타")
    refuse(review_use,TOOL,p,rev,*QUERY,**args,destination="배달",destination_id=single)
    text=source(range(3))
    for name,modified in [
        ("many",text.replace("1-7 상수 배달 값:분","1-7 상수 배달 값:분\n1-8 상수 복제 값:분").replace("1-8 바꾸기","1-9 바꾸기").replace("1-9 상수 매장","1-10 상수 매장").replace("1-10 반환","1-11 반환")),
        ("computed",text.replace("배달 값:분","배달 값:분+1")),
        ("unused",text.replace("배달 값:분","배달 값:10")),
        ("split",text.replace("1-7 상수 배달 값:분","1-7 조건 값:기본시간=5\n1-7-1 참일때\n1-7-1-1 바꾸기 대상:분 값:0\n1-7-2 거짓일때\n1-8 상수 배달 값:분").replace("1-8 바꾸기","1-9 바꾸기").replace("1-9 상수 매장","1-10 상수 매장").replace("1-10 반환","1-11 반환"))]:
        alt=packed(w,name,modified)
        refuse(review_use,TOOL,alt,revision(alt),*QUERY,**args,destination="배달")
    refuse(destinations,base["query"],rev,"분",new.read_bytes())
    assert digest(p)==before and digest(new)==candidate
    return dict(errors=errors,unsafeDestinations=4,missingIntent=4)

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        w=Path(tmp);old=previous(w)
        rows=dict(toolSha256={k:digest(STAGE/k) for k in FILES},prior=digest(PRIOR),source=digest(EXAMPLE))
        rows["paths"]=sites(w)
        rows["orders"]=demo(w,old)
        rows["guards"]=guards(w,rows["orders"]["0"])
        (OUT/"uses.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS",len(rows["paths"]),"graphs,",len(rows["orders"])*3,"edits,",rows["guards"])
if __name__=="__main__":main()
