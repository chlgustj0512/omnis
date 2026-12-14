"""Differential tests for the typed decision, the terminal, and human-only follow-ups."""
from trial_clarify import *
from itertools import product
import subprocess
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_question as ui
assert ui.ROOT==OUT

BATCH="""
5 함수 모아 모듈:변경확인 범위:공개
5-1 입력 원본 종류:목록<정수>
5-2 입력 요구 종류:목록<정수>
5-3 입력 연산 종류:글자
5-4 입력 순서들 종류:목록<글자>
5-5 입력 위치 종류:정수
5-6 입력 제안들 종류:목록<목록<정수>>
5-7 출력 목록<목록<글자>>
5-8 변수 전체 종류:목록<목록<글자>> 값:[]
5-9 반복 방식:각각 모음:순서들 이름:정렬
5-9-1 반복 방식:각각 모음:제안들 이름:한건
5-9-1-1 상수 판정값 값:검토(후보:["x"],원본:원본,요구:요구,연산:연산,순서:정렬,지정칸:위치,선택:"x",제안:한건)
5-9-1-2 바꾸기 대상:전체 값:목록.추가(전체,판정값)
5-10 반환 전체
"""
def machine(w):
    for name in ("변경확인.omni","답변계획.omni","omnis_clarify.py","omnis_question.py","omnis_review.py"):
        assert digest(ROOT/"src/tools"/name)==digest(OUT/name)
    combined=(OUT/"변경확인.omni").read_bytes()+b"\n"+(OUT/"답변계획.omni").read_bytes()
    assert (OUT/"답변포함.omni").read_bytes()==combined
    for src,out in [("변경확인.omni","intent.obc"),("답변포함.omni","answer.obc")]:
        checked(EXE,"build",src,w/out,cwd=OUT)
        assert digest(w/out)==digest(OUT/out)
    code=w/"all.omni";code.write_bytes(combined+BATCH.encode())
    image=w/"all.obc";checked(EXE,"build",code,image)
    def run(fn,*args):
        flags=[part for x in args for part in ("--arg",wire(x))]
        return json.loads(checked(EXE,"run",image,"변경확인::"+fn,*flags).stdout)
    big=10**50+11
    count=0
    for current,oldvalue in [([13,0,13],13),([8,-17,0],-17),([big,big,big],big),([],13)]:
        positions=[i for i,v in enumerate(current,1)if v==oldvalue]
        for op,d in [("add",5),("sub",21),("set",-4)]:
            expected={"set":d,"sub":oldvalue-d,"add":oldvalue+d}[op]
            proposals=[list(x)for x in product([oldvalue,oldvalue+1],[expected,expected+1],[-1,0,1,2,3,4])]+[[],[1],[1,2],[1,2,3,4]]
            orders=["unique","first","last","any","at","conflict"]
            result=run("모아",current,[oldvalue,d],op,orders,2,proposals)
            reference=[]
            for order in orders:
                places={"first":positions[:1],"last":positions[-1:],"any":positions,"at":[2]if 2 in positions else [],
                        "unique":positions if len(positions)==1 else [],"conflict":[]}[order]
                for a in proposals:
                    if not positions or (order=="at"and not places):x=["ask","prior"]
                    elif not places:x=["ask","position"]
                    elif len(a)!=3 or a[:2]!=[oldvalue,expected]:x=["retry","value"]
                    elif a[2]not in places:x=["retry","position"]
                    else:x=["review"]
                    reference.append(x)
            assert result==reference
            count+=len(result)
    exceptional=[]
    for names,nums,op,choose,wanted in [
        ([],[13,14],"set","x",["ask","target"]),(["x","y"],[13,14],"set","x",["ask","target"]),
        (["x"],[13],"set","x",["ask","value"]),(["x"],[13,0],"sub","x",["ask","value"]),
        (["x"],[13,13],"set","x",["ask","value"]),(["x"],[13,14],"unclear","x",["ask","intent"]),
        (["x"],[13,14],"set","y",["retry","target"]),(["x"],[13,14],"bad","x",["ask","value"])]:
        assert run("검토",names,[13],nums,op,"unique",0,choose,[13,14,1])==wanted
        exceptional.append(wanted)
    return dict(matrix=count,exceptional=exceptional,program=digest(OUT/"intent.obc"),recovery=digest(OUT/"answer.obc"))

def dialogue(w):
    safe=files(OUT/"장터")
    def setup(text="판매 수량 13을 17로 고쳐 줘.",session=None):
        a=session or ui.demo()
        q=a.begin(text,ui.scripted)
        assert not q["saved"]and q["status"]=="ask"and q["origin"]=="omnis",q
        return a,q
    def expects(code,f):
        try:f()
        except ValueError as e:assert str(e)==code,(str(e),code)
        else:raise AssertionError(code)
    def final(x,target,at,new):
        assert x["status"]=="review"and not x["saved"]and x["origin"]=="human"
        c=x["proposal"]["change"]
        assert c["alias"]+"::"+c["function"]==target and c["position"]==at and c["new"]==str(new)
        return c
    a,q=setup("판매 13을 17로 고쳐 줘.")
    assert q["field"]=="target"and {"판매::장부","판매::수량"}<={x["target"]for x in q["choices"]}
    a,q=setup()
    assert q["choices"]==[1,3]
    b,r=setup()
    expects("E_QUESTION",lambda:b.respond(q["nonce"],"3"))
    late=final(a.respond(q["nonce"],"3"),"판매::수량",3,17)
    early=final(b.respond(r["nonce"],"1"),"판매::수량",1,17)
    expects("E_CLOSED",lambda:a.respond(q["nonce"],"1"))
    expects("E_CLOSED",lambda:b.begin("중복",ui.scripted))
    for line,error in [("2","E_POSITION"),("1 3","E_POSITION"),("true","E_ANSWER"),("1.0","E_ANSWER"),("03","E_ANSWER"),("-0","E_ANSWER")]:
        a,q=setup()
        expects(error,lambda:a.respond(q["nonce"],line))
        expects("E_CLOSED",lambda:a.respond(q["nonce"],"3"))
    a,q=setup()
    assert a.respond(q["nonce"],"")==dict(status="cancelled",saved=False)
    a,q=setup("13을 늘려 줘.")
    assert q["field"]=="target"
    n,=[x["number"]for x in q["choices"]if x["target"]=="연습::수량"]
    v=a.respond(q["nonce"],str(n));assert v["field"]=="value"
    pos=a.respond(v["nonce"],"13 -11");assert pos["field"]=="position"
    expects("E_QUESTION",lambda:a.respond(v["nonce"],"3"))
    multiple=final(a.respond(pos["nonce"],"3"),"연습::수량",3,-11)
    assert not any(x["command"]=="save-items"for x in a.log)
    for answer,reason in [("814 6","E_PRIOR"),("13 13","E_VALUE"),("42","E_VALUE")]:
        a,q=setup("판매 수량 마지막 13을 늘려 줘.")
        expects(reason,lambda:a.respond(q["nonce"],answer))
    for i in range(4):
        d=w/f"stale{i}";shutil.copytree(OUT/"장터",d)
        paths=[d/name for name in ("주문.omni","omnis.lock","창고.ons","연습.ons")]
        a,q=setup(session=ui.Review(*paths[:2],paths[2:]))
        with paths[i].open("ab")as f:f.write(b"\n")
        assert a.respond(q["nonce"],"3")==dict(status="stale",saved=False)
    for s in ("판매 수량 마지막 13을 17로 바꾸지 마.","판매 수량 13을 17.5로 변경","판매 수량 13을 17%로 늘려 줘."):
        a,q=setup(s);assert q["field"]=="intent"and q["restart"]and a.pending is None
    a=ui.demo()
    assert a.begin("판매 수량 첫 13을 17로",ui.scripted)["status"]=="ask"
    assert files(OUT/"장터")==safe
    return dict(first=early,last=late,threeAnswers=multiple,stale=4,closed=True,separate=True)

def command(root):
    program=[sys.executable,"-I","-X","utf8",root/"omnis_question.py"]
    def run(flags,content="",code=0):
        p=subprocess.run([*program,*flags],input=content.encode(),capture_output=True,timeout=25)
        assert p.returncode==code,(p.stdout,p.stderr)
        if code:return
        assert not p.stderr,p.stderr
        return json.loads(p.stdout.splitlines()[-1])
    first=run(["--demo"])
    assert first["status"]=="ask"and first["choices"]==[1,3]and "nonce"not in first
    options=[run(["--demo","--interactive"],x+"\n")for x in ("1","3","")]
    assert [x["proposal"]["change"]["position"]for x in options[:2]]==[1,3]and options[2]["status"]=="cancelled"
    run(["--demo","--interactive"],"2\n",2)
    run(["--stdio","--interactive"],"",2)
    p=root/"장터"
    args=["--source",p/"주문.omni","--lock",p/"omnis.lock","--library",p/"창고.ons","--library",p/"연습.ons",
          "--request","판매 수량 13을 17로","--stdio"]
    # An extra answer on the model pipe cannot be interpreted as user confirmation.
    s="\n".join([ui.scripted(None,None,i)["answer"]for i in (0,1)]+["1",""])
    assert run(args,s)==first
    return dict(question=first,options=options)

def check(w):
    return dict(vm=machine(w),human=dialogue(w),cli=command(OUT))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=check(Path(d))
    if "--record"in sys.argv:save("controls",r)
    assert r==get("controls")
    print("PASS",r["vm"]["matrix"],r["human"]["stale"])
