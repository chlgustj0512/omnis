"""Case contracts and peer writes. Compare independent seed, rebuilt seed,
prior portable compiler and current portable compiler, including diagnostics."""
from itertools import product,permutations
from pathlib import Path
import json
import tempfile
from test_build_paths import rejected,find,pin,QUERY as GAME,DEST as HP
from review_build_cases import (ROOT,STAGE,OUT,FILES,TOOL,EXE,FRESH,PRIOR,EXAMPLE,QUERY,DEST,
                                uid,START,previous,revision,digest,ok,expected,packed,fixture,
                                review,menu,_rows,pattern_menu,TAGS,wire)

def compile_case(work,src,old,want):
    img=work/(src.name+".obc")
    stats=json.loads(ok(TOOL,"build",src,img,"--stats"))
    assert stats["caseSteps"]==stats["caseCalls"]+stats["caseReuses"]
    assert stats["caseMatches"]==stats["coverageCalls"]+stats["coverageReuses"]
    ok(TOOL,"check",img)
    if want is not None:
        assert json.loads(ok(TOOL,"run",img))==want
        assert json.loads(ok(EXE,"run",src))==want
    for i,exe in enumerate((EXE,FRESH,old)):
        ref=work/(src.name+str(i)+".obc")
        ok(exe,"build",src,ref)
        assert ref.read_bytes()==img.read_bytes()
    return {"sha256":digest(src),"image":digest(img),"stats":stats,"value":want}

def kernels(work):
    table={"option":["some","none"],"observation":["confirmed","unknown_value"],
           "result":["ok","err"],"task_reason":["execution_failed","stopped"],"list":[],"":[]}
    arms=["","bad"]+sum(table.values(),[])
    cases=[]
    for family,arm,covered,divided in product(table,arms,[False,True],[False,True]):
        expected=("overlap" if covered or divided else "bind") if not arm else (
            "earlier" if covered else "wrong-type" if arm not in table[family]
            else ("first","second")[table[family].index(arm)])
        cases.append((f'경우자리(family:"{family}",arm:"{arm}",covered:{str(covered).lower()},divided:{str(divided).lower()})',expected))
    # Independently generate complete and incomplete trees. A missing edge
    # is None, a covered node is 4. The expected first gap is an address.
    def encode(t):
        if t==4: return [4]
        return [sum(i+1 for i,v in enumerate(t) if v is not None)]+sum([encode(x) for x in t if x is not None],[])
    def holes(t,path):
        if t is None: return [path]
        if t==4: return []
        return holes(t[0],path+[1])+holes(t[1],path+[2])
    trees=[4]
    for _ in range(2): trees=[4,*product([None,*trees],repeat=2)]
    for n in (3,7,15,31,32):
        for leaf in (4,None):
            for start in (0,1):
                t=leaf
                for i in range(n): t=(t,4) if (i+start)%2 else (4,t)
                trees.append(t)
    gaps=[]
    for t in trees:
        gap=next(iter(holes(t,[])),[])
        gaps.append((f"검증({wire(encode(t))})",gap[::-1]))
    for shape,code in [([],1),([1],1),([3,4],1),([9],2),([-1],2),([4,4],3),([2,4,0],3),([1]*33+[4],2),([2,9],2)]:
        gaps.append((f"검증({wire(shape)})",[-code]))
    body=(ROOT/"src/bootstrap/bind/대조검사.omni").read_text(encoding="utf8")+"""
28 함수 검증 모듈:대조검사
28-1 입력 모양 종류:목록<정수>
28-2 출력 목록<정수>
28-3 대조 값:빈경로(모양)
28-3-1 경우 패턴:성공(답)
28-3-1-1 반환 답
28-3-2 경우 패턴:실패(이유)
28-3-2-1 조건 값:이유="invalid"
28-3-2-1-1 참일때
28-3-2-1-1-1 반환 [-2]
28-3-2-1-2 거짓일때
28-3-2-2 조건 값:이유="truncated"
28-3-2-2-1 참일때
28-3-2-2-1-1 반환 [-1]
28-3-2-2-2 거짓일때
28-3-2-3 조건 값:이유="trailing"
28-3-2-3-1 참일때
28-3-2-3-1-1 반환 [-3]
28-3-2-3-2 거짓일때
28-3-2-4 반환 [-4]
"""
    for i,(tests,kind) in enumerate(((cases,"글자"),(gaps,"목록<정수>")),29):
        body+=f"\n{i} 함수 시험{i} 모듈:대조검사 범위:공개\n{i}-1 출력 목록<{kind}>\n{i}-2 변수 답 종류:목록<{kind}> 값:[]\n"
        for j,(code,v) in enumerate(tests,3):
            body+=f"{i}-{j} 바꾸기 대상:답 값:목록.추가(답,{code})\n"
        body+=f"{i}-{len(tests)+3} 반환 답\n"
    src=work/"kernel.omni";src.write_bytes(body.encode())
    img=work/"kernel.obc";ref=work/"control.obc"
    ok(EXE,"build",src,ref)
    ok(TOOL,"build",src,img)
    assert img.read_bytes()==ref.read_bytes()
    for i,tests in enumerate((cases,gaps),29):
        assert json.loads(ok(TOOL,"run",img,"대조검사::시험"+str(i)))==[v for code,v in tests]
    return {"edges":len(cases),"trees":len(trees),"malformed":len(gaps)-len(trees),"image":digest(img),"source":digest(src)}

def examples():
    tags=["성공(확인(있음(a)))","성공(확인(없음))","성공(미확인(b))","실패(c)"]
    missing=["성공(확인(있음(내용)))",tags[1],"성공(미확인(내용))","실패(내용)"]
    def gen(patterns):
        head="1 함수 주함수\n1-1 출력 정수\n1-2 상수 v 종류:결과<관측<선택<정수>>,글자> 값:성공(확인(있음(0)))\n1-3 대조 값:v\n"
        return head+"".join(f"1-3-{j} 경우 패턴:{p}\n1-3-{j}-1 반환 {k}\n" for j,(p,k) in enumerate(patterns,1))
    cases={}
    arms=list(zip(tags,[1,2,3,4]))
    for i,order in enumerate(permutations(arms)):
        cases["order"+str(i)]=gen(order),1,""
    for mask in range(15):
        absent=next(i for i in range(4) if not (mask>>i)&1)
        prefix=[missing[absent],"성공(내용)","성공(확인(내용))"]
        goal=prefix[1] if not (mask&7) else prefix[2] if not (mask&3) else prefix[0]
        cases[f"missing{mask}"]=gen([arm for i,arm in enumerate(arms) if mask>>i&1]),"E_PATTERN","빠진 패턴: "+goal
    for i,arm in enumerate(arms):
        cases[f"duplicate{i}"]=gen(arms+[arm]),"E_PATTERN","겹치는"
    broad=("성공(내용)",5)
    cases["short"]=gen([broad,arms[-1]]),5,""
    cases["earlier"]=gen([broad,arms[0]]),"E_PATTERN","이미 앞"
    cases["earlier-before-type"]=gen([broad,("성공(성공(x))",3)]),"E_PATTERN","이미 앞"
    cases["overlap"]=gen([arms[0],broad]),"E_PATTERN","겹치는"
    cases["type"]=gen([("성공(있음(x))",3)]),"E_TYPE","있음"
    cases["body-first"]=gen([(tags[0],"missingName")]),"E_NAME","missingName"
    cases["outside"]=gen([arms[0],(tags[1],"a")]),"E_NAME",""
    cases["mix"]=gen(arms).replace("성공(확인(있음(a)))","ok(확인(some(a)))"),1,""
    for n in (1,8,16,32):
        def wrap(x,k): return "있음("*k+x+")"*k
        seq=[wrap("x",n)]+[wrap("없음",i) for i in range(n)]
        text="1 함수 깊이\n1-1 입력 v 종류:"+"선택<"*n+"정수"+">"*n+"\n1-2 출력 정수\n1-3 대조 값:v\n"
        for i,p in enumerate(seq,1): text+=f"1-3-{i} 경우 패턴:{p}\n1-3-{i}-1 반환 {i}\n"
        cases["depth"+str(n)]=text,None,""
        cases["gap"+str(n)]="\n".join(text.splitlines()[:-2])+"\n","E_PATTERN","빠진 패턴: "+seq[-1]
    return cases

def diagnostics(work,old):
    results={}
    for k,(text,want,detail) in examples().items():
        src=work/(k+".omni");src.write_bytes(text.encode())
        if isinstance(want,str):
            dest=work/"never.obc"
            msgs=[rejected(want,exe,"build",src,dest) for exe in (EXE,FRESH,old,TOOL)]
            assert len(set(msgs))==1 and detail in msgs[0] and not dest.exists(),(k,msgs,detail)
            results[k]={"code":want,"error":msgs[0].split(src.name)[-1],"sha256":digest(src)}
        else: results[k]=compile_case(work,src,old,want)
    return results

def mutants(work,old):
    stage=work/"fault";stage.mkdir()
    for n in FILES: (stage/n).write_bytes((STAGE/n).read_bytes())
    tool=stage/FILES[0];bad=stage/"contracts.obc";dest=work/"never.obc"
    bad.write_bytes((old.parent/"contracts.obc").read_bytes())
    rejected("E_NAME",tool,"build",EXAMPLE,dest)
    legacy=work/"override.obc"
    stats=json.loads(ok(TOOL,"build",EXAMPLE,legacy,"--stats","--checker",bad))
    assert stats["pathCalls"] and not stats["caseCalls"] and not stats["coverageCalls"]
    assert digest(legacy)==digest(work/(EXAMPLE.name+".obc"))
    text=(STAGE/"contracts.omni").read_text(encoding="utf8")
    tests=[
        ("first",'624-8-1-1 반환 "first"','624-8-1-1 반환 "second"',EXAMPLE),
        ("second",'624-9-1-1 반환 "second"','624-9-1-1 반환 "first"',EXAMPLE),
        ("wrong",'624-10 반환 "wrong-type"','624-10 반환 "first"',work/"type.omni"),
        ("earlier",'624-7-1-1 반환 "earlier"','624-7-1-1 반환 "first"',work/"earlier.omni"),
        ("bind",'624-6-1-2 반환 "bind"','624-6-1-2 반환 "overlap"',EXAMPLE),
        ("duplicate",'624-6-1-1-1-1 반환 "overlap"','624-6-1-1-1-1 반환 "bind"',work/"duplicate0.omni"),
        ("bad-code",'624-8-1-1 반환 "first"','624-8-1-1 반환 "invalid"',EXAMPLE),
        ("blind","627-3-2-2 반환 성공(found.missing)","627-3-2-2 반환 성공([])",work/"missing13.omni"),
        ("side","627-3-2-2 반환 성공(found.missing)","627-3-2-2 반환 성공([1,1,1])",work/"missing13.omni"),
        ("phantom","627-3-2-2 반환 성공(found.missing)","627-3-2-2 반환 성공([1])",EXAMPLE),
        ("zero","627-3-2-2 반환 성공(found.missing)","627-3-2-2 반환 성공([0])",EXAMPLE),
        ("huge","627-3-2-2 반환 성공(found.missing)","627-3-2-2 반환 성공("+wire([1]*33)+")",EXAMPLE),
        ("failure","627-3-2-2 반환 성공(found.missing)",'627-3-2-2 반환 실패("invalid")',EXAMPLE),
        ("partial","627 함수 빈경로","627 함수 빠짐",EXAMPLE),
        ("no-edge","624 함수 경우자리","624 함수 빠짐",EXAMPLE)]
    errors={}
    for name,before,after,src in tests:
        assert text.count(before)==1
        code="E_NAME" if name in ("partial","no-edge") else "E_BIND_PROFILE"
        file=work/(name+"-fault.omni");file.write_bytes(text.replace(before,after).encode())
        image=file.with_suffix(".obc")
        ok(FRESH,"build",file,image)
        bad.write_bytes(image.read_bytes())
        rejected(code,tool,"build",src,dest)
        rejected(code,TOOL,"build",src,dest,"--checker",bad)
        assert not dest.exists()
        errors[name]=code
    return {"legacyOverride":stats,"faults":errors}

def demo(work,old):
    src,tag,order,text=fixture(work,3)
    before=digest(src);rev=revision(src)
    assert text==EXAMPLE.read_text(encoding="utf8") and order==[0,1,2]
    view=find(src,*QUERY,*DEST,"--branches")
    plain=find(src,*QUERY,*DEST,"--writes")
    assert plain==json.loads(ok(old,"find-reads",src,rev,*QUERY,*DEST,"--writes"))
    assert [{k:v for k,v in r.items() if k!="trail"} for r in view["matches"]]==plain["matches"]
    rows=_rows(view,rev,"간격")
    items=pattern_menu(view,rows)
    assert [x["경우"] for x in items]==list(TAGS)
    assert view["names"]=={uid("2-1",tag):"읽은값"}
    assert len(view["controls"])==1 and view["controls"][0]["expression"]==["ref",uid("2-1",tag)]
    report=dict(source=compile_case(work,EXAMPLE,old,START),revision=rev,view=view,menu=items)
    report["센서재조회"]=compile_case(work,src,old,START)
    (OUT/"센서재조회.ons").write_bytes(src.read_bytes())
    for i,name in enumerate(("없음조정","미확인조정","실패조정")):
        sid=uid(f"2-5-{i+2}-1",tag)
        def choose(table,schema):
            assert table==items and schema["properties"]["move"]["enum"]==["0","1","2","보류"]
            table.clear()
            return wire({"move":str(i)})
        review_item=review(TOOL,src,rev,*QUERY,into="간격",value=25,scope="statement",patterns=True,ask=choose)
        assert sid==review_item.selected.identity==rows[i].identity
        for bad in (dict(revision="0"*64,statement=sid,scope="statement"),
                    dict(revision=rev,statement=rows[i-1].identity,scope="statement"),
                    dict(revision=rev,statement=sid,scope="iteration")):
            try: review_item.confirmed(**bad)
            except ValueError: pass
            else: raise AssertionError(bad)
        chosen=find(src,*QUERY,*DEST,"--site-id",sid,"--branches")
        assert chosen["matches"]==[{**view["matches"][i],"choice":0}] and chosen["statement"]==sid
        assert chosen["controls"]==view["controls"]
        dest=work/(name+".ons")
        args=review_item.confirmed(revision=rev,statement=sid,scope="statement").arguments(dest)
        stamp=ok(TOOL,"edit-members",*args).decode().strip()
        proof=json.loads(ok(TOOL,"verify-members",*args))
        assert proof=={"verified":True,"count":1,"revision":stamp} and stamp==revision(dest)
        replay=work/(name+"-prior.ons")
        ok(old,"edit-members",src,rev,replay,*args[3:])
        assert json.loads(ok(old,"verify-members",*args))==proof
        manual=text.replace(f"2-5-{i+2}-1 바꾸기 대상:간격 값:설정(기본간격)",f"2-5-{i+2}-1 바꾸기 대상:간격 값:설정(25)")
        fixed=work/(name+".omni");fixed.write_bytes(pin(manual,tag,0,True).encode())
        correct=work/(name+"-manual.ons")
        ok(FRESH,"pack",correct,fixed)
        assert correct.read_bytes()==dest.read_bytes()==replay.read_bytes()
        report[name]={**compile_case(work,dest,old,expected(i)),"proof":proof,"request":args[3:]}
        (OUT/dest.name).write_bytes(dest.read_bytes())
    assert digest(src)==before
    return report

def other_views(work,old):
    g=packed(work,"round",(ROOT/"tests/회차별체력.omni").read_text(encoding="utf8"))
    q=find(g,*GAME,*HP,"--branches")
    assert len(q["controls"])==3 and q["matches"][0]["trail"]==[]
    assert q["controls"][1]["mode"]=="times" and q["controls"][1]["expression"]==["integer","2"]
    assert q["controls"][2]["expression"]==["binary","=",["ref",uid("2-11","round")],["integer","2"]]
    assert q["names"]=={uid("2-1","round"):"피격",uid("2-11","round"):"회차"}
    for i,arm in enumerate(("then","else")):
        assert q["matches"][i+3]["trail"]==[{"control":1},{"control":2,"arm":arm}]
        assert q["matches"][i+1]["trail"]==[{"control":0,"arm":arm}]
    partial=find(g,*GAME,*HP,"--site-id",uid("2-12-2-1-1","round"),"--branches")
    assert partial["controls"]==q["controls"][1:] and partial["matches"][0]["trail"]==[{"control":0},{"control":1,"arm":"then"}]
    assert partial["names"]=={uid("2-11","round"):"회차"}
    batch=json.loads(ok(TOOL,"find-reads",g,revision(g),*GAME,*HP,"--branches","--and",*GAME,*HP,
                        "--site-id",uid("2-12-2-1-1","round"),"--branches"))
    assert batch["queries"]==[{k:v for k,v in r.items() if k!="revision"} for r in (q,partial)]
    try: review(TOOL,g,revision(g),*GAME,into="체력",value=25,scope="statement",patterns=True,ask=lambda *_:1/0)
    except ValueError: pass
    else: raise AssertionError()
    text="""1 함수 주함수
1-1 출력 정수
1-2 상수 값가 값:10
1-3 변수 결과값 종류:정수 값:0
1-4 반복 방식:계속
1-4-1 조건 값:논리.모름
1-4-1-1 참일때
1-4-1-2 거짓일때
1-4-1-3 모름일때
1-4-1-3-1 바꾸기 대상:결과값 값:설정(값가)
1-4-2 중단
1-5 반환 결과값
2 함수 설정
2-1 입력 수치 종류:정수
2-2 출력 정수
2-3 반환 수치
"""
    p=packed(work,"logic",text)
    data=find(p,"주함수",*GAME[1:],"--into","결과값","--branches")
    assert data["matches"][0]["trail"]==[{"control":0},{"control":1,"arm":"unknown"}]
    assert data["controls"][0]["mode"]=="forever" and "expression" not in data["controls"][0]
    return {"rounds":q,"selected":partial,"logic":data,"built":compile_case(work,p,old,10)}

def refusals(work,report):
    report=report["demo"]
    src=work/"sensor3.ons";rev=revision(src)
    good=work/"미확인조정.ons";dest=work/"never.ons"
    args=report["미확인조정"]["request"]
    before=(digest(src),digest(good))
    failures=[]
    def deny(code,*command):
        rejected(code,TOOL,*command)
        failures.append(code)
        assert not dest.exists()
    for tail in (["--branches"],[*DEST,"--branches","--writes"],[*DEST,"--list","--branches"],
                 [*DEST,"--branches","--branches"],[*DEST,"--branches","--and",*QUERY,"--branches"]):
        deny("E_ARGUMENT","find-reads",src,rev,*QUERY,*tail)
    deny("E_REVISION","find-reads",src,revision(good),*QUERY,*DEST,"--branches")
    for verb,path in (("edit-members",dest),("verify-members",good)):
        for suffix in ("--branches","--choice","--writes"): deny("E_ARGUMENT",verb,src,rev,path,*args,suffix)
        deny("E_REVISION",verb,src,revision(good),path,*args)
        deny("E_MEMBER",verb,src,rev,path,*QUERY,"기본간격","int","25",*DEST)
        deny("E_ID",verb,src,rev,path,*args,"--from-id",uid("2-1","sensor3"))
    deny("E_EDIT_MISMATCH","verify-members",src,rev,good,*report["없음조정"]["request"])
    assert before==(digest(src),digest(good))
    return failures

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);old=previous(w)
        report={"toolSha256":{n:digest(STAGE/n) for n in FILES},"fresh":digest(FRESH),"seed":digest(EXE),"prior":digest(PRIOR)}
        for key,fn,args in [("demo",demo,(w,old)),("views",other_views,(w,old)),("refusals",refusals,(w,report)),
                            ("kernels",kernels,(w,)),("programs",diagnostics,(w,old)),("mutants",mutants,(w,old))]:
            report[key]=fn(*args)
            print("PASS",key,len(report[key]),flush=True)
        (OUT/"cases.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")

if __name__=="__main__": main()
