"""Reaching definitions, including writes filtered out of the displayed menu."""
import json
from itertools import permutations
from pathlib import Path
import tempfile
from unicodedata import normalize
from test_build_results import (ROOT,OUT,PRIOR,EXAMPLE,FILES,STAGE,TOOL,EXE,FRESH,QUERY,DEST,NAMES,VALUES,
                                packed,ok,rejected,pin,revision,previous,find,compare,uid,digest)
from history_selection import review_after,select_previous,predecessors
from write_selection import review

def fixture(w,order,tag,n=3):
    source=EXAMPLE.read_text(encoding="utf8")
    for j,i in enumerate(order):
        prefix=f"2-3-2-{6+4*j} 바꾸기 대상:조명 값:"
        source=source.replace(prefix+NAMES[j],prefix+NAMES[i])
    source+="".join(f"\n{i} 함수 예비{i}\n{i}-1 출력 정수\n{i}-2 반환 {i}\n" for i in range(4,n+1))
    p=packed(w,tag,source)
    assert sum(r["kind"]=="function" for r in json.loads(p.read_bytes())["nodes"])==n
    return p,source

def values(order,index=None):
    return [sum(([VALUES[i],25 if index==i else 10] for i in order),[]),[]]

def refuse(f,*args,**opts):
    try: f(*args,**opts)
    except ValueError: return
    raise AssertionError("ambiguous request accepted")

def demo(w,old):
    rows={}
    for num,order in enumerate(permutations(range(3))):
        work=w/f"order{num}";work.mkdir()
        tag="show" if num==0 else work.name
        p,src=fixture(work,order,tag)
        base=revision(p);before=digest(p)
        data=find(p,*QUERY,*DEST,"--history")
        assert data["analysis"]=="possible" and len(data["origins"])==len(data["matches"])==3
        assert list(predecessors(data,base,"조명"))==[NAMES[k] for k in order]
        assert all(r["trail"]==data["matches"][0]["trail"] for r in data["matches"])
        assert find(p,*QUERY,*DEST,"--branches")==json.loads(ok(old,"find-reads",p,base,*QUERY,*DEST,"--branches"))
        assert find(p,*QUERY,*DEST,"--writes")==json.loads(ok(old,"find-reads",p,base,*QUERY,*DEST,"--writes"))
        record={"revision":base,"order":order,"query":data,"original":compare(work,p,old,values(order)),"changes":{}}
        if not num:
            (OUT/"공연조명.ons").write_bytes(p.read_bytes())
            assert src==EXAMPLE.read_text(encoding="utf8")
        for i in range(3):
            pos=order.index(i)
            sid=uid(f"2-3-2-{8+4*pos}",tag)
            origin=uid(f"2-3-2-{6+4*pos}",tag)
            oldid=uid(f"2-3-2-{1+i}",tag)
            assert data["origins"][pos]["statement"]==origin
            assert data["origins"][pos]["expression"]==["ref",oldid]
            assert data["matches"][pos]["previous"]==[pos] and data["matches"][pos]["statement"]==sid
            single=find(p,*QUERY,*DEST,"--site-id",sid,"--history")
            assert single["origins"]==[data["origins"][pos]] and single["matches"][0]["previous"]==[0]
            opts=dict(into="조명",value=25,scope="statement")
            q=review_after(TOOL,p,base,*QUERY,**opts,after=normalize("NFD",NAMES[i]))
            assert q==review_after(TOOL,p,base,*QUERY,**opts,after_id=oldid)
            assert q.selected.identity==sid
            refuse(q.confirmed,revision="0"*64,statement=sid,scope="statement")
            refuse(q.confirmed,revision=base,statement=origin,scope="statement")
            refuse(q.confirmed,revision=base,statement=sid,scope="iteration")
            dest=work/(NAMES[i]+"뒤.ons")
            args=q.confirmed(revision=base,statement=sid,scope="statement").arguments(dest)
            stamp=ok(TOOL,"edit-members",*args).decode().strip()
            proof=json.loads(ok(TOOL,"verify-members",*args))
            assert proof=={"verified":True,"revision":stamp,"count":1}
            replay=work/(NAMES[i]+"-prior.ons")
            ok(old,"edit-members",p,base,replay,*args[3:])
            assert json.loads(ok(old,"verify-members",*args))==proof
            fixed=work/(NAMES[i]+".omni")
            line=f"2-3-2-{8+4*pos} 바꾸기 대상:조명 값:설정("
            fixed.write_bytes(pin(src.replace(line+"기본밝기)",line+"25)"),tag,0,True).encode())
            manual=fixed.with_suffix(".ons")
            ok(FRESH,"pack",manual,fixed)
            assert dest.read_bytes()==manual.read_bytes()==replay.read_bytes()
            record["changes"][NAMES[i]]={**compare(work,dest,old,values(order,i)),"proof":proof,"request":args[3:]}
            if not num: (OUT/dest.name).write_bytes(dest.read_bytes())
        assert before==digest(p)
        rows[str(num)]=record
    return rows

def histories(w):
    head="""1 함수 주함수
1-1 출력 정수
1-2 상수 a 값:1
1-3 상수 b 값:2
1-4 상수 c 값:3
1-5 상수 flag 값:참
1-6 변수 x 종류:정수 값:a
"""
    tail="""1-9 바꾸기 대상:x 값:설정(c)
1-10 반환 x
2 함수 설정
2-1 입력 v 종류:정수
2-2 출력 정수
2-3 반환 v
"""
    # Keys below are stable source paths in independently authored fixtures.
    cases={}
    def add(name,body,expected,inner=None):
        cases[name]=(head+body+tail,{"1-9":expected,**(inner or {})})
    branch="1-7 조건 값:flag\n1-7-1 참일때\n1-7-1-1 바꾸기 대상:x 값:b\n1-7-2 거짓일때\n"
    add("join",branch,["1-6","1-7-1-1"])
    add("both",branch+"1-7-2-1 바꾸기 대상:x 값:c\n",["1-7-1-1","1-7-2-1"])
    add("return",branch+"1-7-2-1 반환 0\n",["1-7-1-1"])
    add("literal",branch.replace("값:flag","값:거짓"),["1-6"])
    add("cut",branch+"1-8 바꾸기 대상:x 값:c\n",["1-8"])
    add("compound","1-7 바꾸기 대상:x 값:b+a\n",["1-7"])
    add("dormant",branch.replace("값:flag","값:거짓").replace("값:b","값:설정(b)"),["1-6"],{"1-7-1-1":[]})
    add("match","1-7 대조 값:선택<정수>.없음()\n1-7-1 경우 패턴:있음(v)\n1-7-1-1 바꾸기 대상:x 값:b\n1-7-2 경우 패턴:없음\n",["1-6","1-7-1-1"])
    step="1-7-1 바꾸기 대상:x 값:설정(b)\n"
    times="1-7 반복 방식:정해진횟수 횟수:"
    for count in ("0","1","2","a"):
        add("times"+count,times+count+"\n"+step,
            {"0":["1-6"],"a":["1-6","1-7-1"]}.get(count,["1-7-1"]),
            {"1-7-1":{"0":[],"1":["1-6"]}.get(count,["1-6","1-7-1"])})
    for kind,seq in (("empty","목록<정수>.만들기()"),("one","[1]"),("many","[1,2]")):
        add(kind,f"1-7 반복 방식:각각 이름:y 모음:{seq}\n"+step,["1-6"] if kind=="empty" else ["1-7-1"],
            {"1-7-1":[] if kind=="empty" else ["1-6"] if kind=="one" else ["1-6","1-7-1"]})
    add("break","1-7 반복 방식:계속\n"+step+"1-7-2 중단\n",["1-7-1"],{"1-7-1":["1-6"]})
    add("while","1-7 반복 방식:동안 조건값:거짓\n"+step,["1-6"],{"1-7-1":[]})
    add("continue",times+"2\n"+step+"1-7-2 건너뜀\n",["1-7-1"],{"1-7-1":["1-6","1-7-1"]})
    for jump in ("중단","건너뜀"):
        add("outer"+jump,times+'2\n1-7-1 반복 방식:계속\n1-7-1-1 바꾸기 대상:x 값:설정(b)\n'+
            f'1-7-1-2 {jump} 대상:"1-7"\n',["1-7-1-1"],{"1-7-1-1":["1-6"] if jump=="중단" else ["1-6","1-7-1-1"]})
    results={}
    for name,(text,expected) in cases.items():
        p=packed(w,name,text)
        q=find(p,"주함수","input","설정","v","--into","x","--history")
        actual={row["statement"]:sorted(q["origins"][i]["statement"] for i in row["previous"]) for row in q["matches"]}
        assert actual=={uid(k,name):sorted(uid(i,name) for i in v) for k,v in expected.items()},(name,actual,expected)
        for row in q["matches"]: assert row["onPath"]==bool(actual[row["statement"]])
        if name not in ("cut","return","literal"):
            refuse(select_previous,q,revision(p),"x",after="a")
        results[name]={"sha256":digest(p),"expected":expected,"query":q}
    return results

def safeguards(w,show):
    p=w/"order0/show.ons";rev=revision(p);start=digest(p)
    args=show["changes"]["독주"]["request"]
    good=w/"order0/독주뒤.ons";dest=w/"forbidden.ons"
    before=digest(good)
    errors=[]
    def deny(code,*command):
        rejected(code,TOOL,*command)
        assert not dest.exists()
        errors.append(code)
    for flags in (["--history"],[*DEST,"--history","--history"],[*DEST,"--list","--history"],
                  [*DEST,"--writes","--history"],[*DEST,"--history","--branches"],
                  [*DEST,"--history","--and",*QUERY,"--history"]):
        deny("E_ARGUMENT","find-reads",p,rev,*QUERY,*flags)
    deny("E_REVISION","find-reads",p,revision(good),*QUERY,*DEST,"--history")
    for verb,path in (("edit-members",dest),("verify-members",good)):
        deny("E_REVISION",verb,p,revision(good),path,*args)
        deny("E_ARGUMENT",verb,p,rev,path,*args,"--history")
        deny("E_MEMBER",verb,p,rev,path,*QUERY,"기본밝기","int","25",*DEST)
        deny("E_ID",verb,p,rev,path,*args,"--from-id",uid("2-3-2-2","show"))
    deny("E_EDIT_MISMATCH","verify-members",p,rev,good,*show["changes"]["오프닝"]["request"])
    compact=[*QUERY,*DEST,"--history"]
    selected=[*compact,"--site-id",uid("2-3-2-12","show")]
    batch=json.loads(ok(TOOL,"find-reads",p,rev,*compact,"--and",*selected))
    assert batch["revision"]==rev
    assert batch["queries"]==[{k:v for k,v in find(p,*x).items() if k!="revision"} for x in (compact,selected)]
    assert [r["matches"][0]["previous"] for r in batch["queries"]]==[[0],[0]]
    assert batch["queries"][0]["origins"][1]==batch["queries"][1]["origins"][0]
    assert digest(p)==start and digest(good)==before
    for scope in ("iteration","unknown",None):
        assert review_after(None,None,None,*QUERY,into="조명",scope=scope,after="독주",value=25) is None
    assert review_after(None,None,None,*QUERY,into="조명",scope="statement",value=25) is None
    opts=dict(into="조명",value=25,scope="statement")
    refuse(review_after,TOOL,p,rev,*QUERY,**opts,after="없는이름")
    refuse(review_after,TOOL,p,rev,*QUERY,**opts,after="독주",after_id=uid("2-3-2-2","show"))
    repeated=EXAMPLE.read_text(encoding="utf8").replace("대상:조명 값:피날레","대상:조명 값:독주")
    dup=packed(w,"duplicate",repeated)
    refuse(review_after,TOOL,dup,revision(dup),*QUERY,**opts,after="독주")
    refuse(review_after,TOOL,dup,revision(dup),*QUERY,**opts,after_id=uid("2-3-2-2","duplicate"))
    split="""1 함수 주함수
1-1 출력 정수
1-2 상수 flag 값:참
1-3 상수 a 값:1
1-4 상수 b 값:2
1-5 조건 값:flag
1-5-1 참일때
1-5-1-1 변수 x 종류:정수 값:a
1-5-1-2 바꾸기 대상:x 값:설정(a)
1-5-1-3 반환 x
1-5-2 거짓일때
1-5-2-1 변수 x 종류:정수 값:b
1-5-2-2 바꾸기 대상:x 값:설정(a)
1-5-2-3 반환 x
2 함수 설정
2-1 입력 v 종류:정수
2-2 출력 정수
2-3 반환 v
"""
    other=packed(w,"split",split)
    info=find(other,"주함수","input","설정","v","--into","x","--history")
    assert len({r["binding"] for r in info["matches"]})==2
    refuse(select_previous,info,revision(other),"x",after="a")
    return {"errors":errors,"split":info,"beforeQuery":4,"ambiguous":5,"batch":batch}

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);old=previous(w)
        rows={"toolSha256":{n:digest(STAGE/n) for n in FILES},"prior":digest(PRIOR),
              "source":digest(EXAMPLE),"paths":histories(w)}
        print("PASS histories",len(rows["paths"]),flush=True)
        rows["shows"]=demo(w,old)
        rows["guards"]=safeguards(w,rows["shows"]["0"])
        (OUT/"history.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS shows",len(rows["shows"]),"refusals",len(rows["guards"]["errors"]))
if __name__=="__main__":main()
