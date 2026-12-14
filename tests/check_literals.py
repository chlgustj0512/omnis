"""Adversarial and positive cases for linked expression changes. No model calls."""
from trial_literals import *
from source_fixture import fixed_id
from concurrent.futures import ThreadPoolExecutor
import subprocess

BOOK=OUT/"요금"
def run(*argv,tool=EXE,fail=None):
    result=checked(tool,*map(str,argv),fail=fail)
    if not fail:return json.loads(result.stdout)

def lookup(args,**kwargs):
    return run("literals",*args,"--context",1,128,**kwargs)
def flags(folder):
    return [folder/"program.omni","--lock",folder/"omnis.lock",
            *[a for p in sorted(folder.glob("*.ons"))for a in ("--library",p)]]
def publish(args,edit,folder):
    plan=run("preview-literals",*args,*edit)
    assert not folder.exists()
    assert run("save-literals",*args,*edit,"--out",folder,"--expect",plan["ticket"])==plan
    assert digest(folder/"program.obc")==plan["imageSha256"]
    assert digest(folder/"omnis.lock")==plan["nextLockSha256"]
    assert digest(folder/"program.omni")==digest(args[0])==plan["sourceSha256"]
    return plan
def prepare():
    if not BOOK.exists():materialize(BOOK,DEMO)
    return flags(BOOK)

def exam(base,folder,fn):
    assert digest(OUT/"요금검산.omni")==digest(ROOT/"src/tools/요금검산.omni")
    args=flags(folder)
    observed=[]
    for i,tool in enumerate((BEFORE,EXE)):
        image=base/f"{folder.name}-{fn}-{i}.obc"
        checked(tool,"build",OUT/"요금검산.omni",image,*args[1:])
        observed.append((digest(image),checked(tool,"run",image,"검산::"+fn).stdout.decode().strip()))
    assert observed[0]==observed[1]
    return dict(image=observed[0][0],result=observed[0][1])

def demo(w):
    args=prepare()
    expected=w/"same"
    rows=materialize(expected,DEMO)
    assert files(expected)==files(BOOK)
    snapshot=files(BOOK);doc=lookup(args)
    assert doc["total"]==6 and not doc["moreSites"]
    row,=[x for x in doc["rows"]if x["alias"]=="판매"and "then"in [n["kind"]for n in x["ancestors"]]]
    k=row["site"]
    assert row["values"]==["3","3"]and row["paths"]==["$.L.R","$.R"]
    assert doc==lookup(args[:3]+args[5:]+args[3:5])
    plain=run("items",*args)
    assert not plain["total"]and plain["session"]!=doc["session"]
    prefix=["--session",doc["session"]]
    detail=run("literals",*args,*prefix,"--read",k,2,1)["row"]
    assert detail["paths"]==["$.R"]and detail["expression"][1]=="+"
    assert run("literals",*args,"--match",3,"--alias","판매")["rows"][0]["matches"]==2
    def readnum(path,n,tool=EXE):
        inp=flags(path)
        return run("go",inp[0],"앱::비교",*inp[1:],"--arg",n,tool=tool)
    results=[]
    for at,answer in [(1,[51,27]),(2,[30,27])]:
        dest=w/("view"+str(at));edit=[*prefix,"--set",k,3,6,"--at",at]
        plan=publish(args,edit,dest)
        assert plan["changes"][0]["literalPath"]==row["paths"][at-1]
        assert {x["name"]for x in plan["affectedRoots"]if not x["unit"]}=={"예약계산","비교","검사","완료"}
        assert readnum(dest,8)==readnum(dest,8,BEFORE)==answer and readnum(dest,7)==[18,18]
        assert readnum(dest,1)==[6,6]
        results.append(dict(plan=plan,observed=answer))
    out=w/"view2";plan=results[-1]["plan"]
    other,=[r["site"]for r in doc["rows"]if r["alias"]=="예행"and r["statement"]["kind"]=="if"]
    flags2=[*edit,"--add",other,8,1]
    second=w/"both";combined=publish(args,flags2,second)
    assert readnum(second,8)==[30,20]
    assert all(z["before"]!=z["after"]for z in combined["packages"])
    assert lookup(flags(out))["session"]!=doc["session"]
    reject={}
    def failure(name,code,tail,inputs=args,cmd="save-literals",dst=None):
        dest=w/"no"
        extra=["--expect",plan["ticket"],"--out",dst or dest]if cmd=="save-literals"else []
        run(cmd,*inputs,*tail,*extra,fail=code)
        assert not dest.exists()and not list(w.glob("*.omnis-*"))
        assert name not in reject
        reject[name]=code
    for title,code,terms in [
        ("duplicate","E_MULTIPLE",["--set",k,3,6]),
        ("wrong site","E_SITE",["--set",30,3,6]),
        ("wrong value","E_PRIOR",["--set",k,6,3,"--at",1]),
        ("missing","E_MISSING",["--set",k,4,3]),
        ("overlap","E_OVERLAP",[*edit[2:],"--add",k,3,1,"--at",2]),
        ("same","E_SAME",["--add",k,3,0,"--at",2]),
        ("different term","E_EXPECT",[*edit[2:-1],1]),
        ("different verb","E_EXPECT",["--add",k,3,3,"--at",2]),
        ("different value","E_EXPECT",["--set",k,3,9,"--at",2]),
        ("zero","E_INDEX",[*edit[2:-1],0]),
        ("outside","E_INDEX",[*edit[2:-1],3]),
        ("huge","E_INDEX",[*edit[2:-1],2**32]),
        ("decimal","E_PATCH",["--set",k,3,"4.0"]),
        ("noncanonical","E_PATCH",["--set",k,3,"06"]),
        ("partial","E_PRIOR",[*edit[2:],"--set",other,999,1,"--at",1])]:
        failure(title,code,[*prefix,*terms])
    failure("stale","E_SNAPSHOT",edit,flags(out))
    failure("mixed sessions","E_SNAPSHOT",["--session",plain["session"],*edit[2:]])
    failure("opposite session","E_SNAPSHOT",edit,cmd="preview-items")
    failure("no session","E_ARGUMENT",edit[2:])
    failure("omit library","E_IMPORT",edit,args[:-2])
    failure("duplicate library","E_IMPORT",edit,args[:-1]+[args[4]])
    failure("read page","E_ARGUMENT",["--context",2,2],cmd="literals")
    failure("read position","E_INDEX",[*prefix,"--read",k,3,1],cmd="literals")
    failure("occupied","E_IO",edit,dst=out)
    f=w/"edited.omni";f.write_bytes(args[0].read_bytes()+b"\n")
    failure("source","E_SNAPSHOT",edit,[f,*args[1:]])
    assert readnum(out,8)==[30,27]
    race=w/"새 결과"
    def contest(i):
        return subprocess.run([EXE,"save-literals",*map(str,args+edit),"--expect",plan["ticket"],"--out",race],
                              capture_output=True,timeout=90)
    with ThreadPoolExecutor(max_workers=4)as pool:runs=list(pool.map(contest,range(4)))
    assert sum(r.returncode==0 for r in runs)==1
    assert all((not r.returncode and json.loads(r.stdout)==plan)or (r.returncode and b"E_IO"in r.stderr)for r in runs)
    assert files(out)==files(race)and not list(w.glob("*.omnis-*"))and snapshot==files(BOOK)
    exams=[exam(w,BOOK,"수정전"),exam(w,BOOK,"수정후"),exam(w,w/"view1","수정후"),
           exam(w,out,"수정후"),exam(w,second,"수정후")]
    assert [x["result"]for x in exams]==[
        "성공(8)",'실패(검산::불일치(용도: "예약", 인원: 8, 예상: 30, 실제: 27))',
        '실패(검산::불일치(용도: "예약", 인원: 8, 예상: 30, 실제: 51))',"성공(8)",
        '실패(검산::불일치(용도: "연습", 인원: 8, 예상: 27, 실제: 20))']
    return dict(exams=exams,context=doc,rows=rows,site=k,rejected=reject,plans=results,combined=combined,
                before=readnum(BOOK,8),concurrent=[1,3],files=snapshot)

def build_one(path,body,consumer):
    path.mkdir()
    src=path/"base.omni";pkg=path/"base.ons";lock=path/"omnis.lock";app=path/"program.omni"
    src.write_bytes(pin(body,"구문확인",1,True).encode())
    app.write_bytes(consumer.encode())
    checked(BEFORE,"pack",pkg,src)
    checked(BEFORE,"lock",lock,pkg,"표","자료")
    return flags(path)

def nested(w):
    big=10**55+123
    def source(a,b,c,d,e,f,g,h,j,k,v):
        return f"""1 함수 합성 모듈:표 범위:공개
1-1 입력 높은수 종류:정수
1-2 입력 낮은수 종류:정수
1-3 출력 정수
1-4 반환 높은수*100+낮은수
2 함수 계산 모듈:표 범위:공개
2-1 출력 목록<정수>
2-2 반환 [합성(높은수:({a}),낮은수:({b})),(({c})+({d}))*({e}),-(({f})-({g})),({h}),({j})]
3 함수 누적 모듈:표 범위:공개
3-1 출력 정수
3-2 변수 합계 종류:정수 값:0
3-3 반복 방식:정해진횟수 횟수:{k}
3-3-1 바꾸기 대상:합계 값:합계+({v})
3-4 반환 합계
4 함수 비율 모듈:표 범위:공개
4-1 출력 분수
4-2 반환 2.50+3/4
5 함수 이름표 모듈:표 범위:공개
5-1 출력 글자
5-2 반환 "숫자 34는 글자"
6 함수 전선 모듈:표 범위:공개
6-1 출력 비트열<5>
6-2 반환 bits.concat(0b001,0b01)"""
    app="""1 함수 값 모듈:화면 범위:공개
1-1 출력 목록<정수>
1-2 반환 목록.추가(자료::계산(),자료::누적())
2 함수 금액 모듈:화면 범위:공개
2-1 출력 분수
2-2 반환 자료::비율()"""
    before=[3,3,3,-3,2,5,5,"+15",big,4,-2]
    after=[-1,9,8,3,2,4,5,"+16",-big,6,7]
    args=build_one(w/"original",source(*before),app)
    doc=lookup(args);by_id={r["statement"]["id"]:r for r in doc["rows"]}
    by_path={k:by_id[fixed_id("구문확인/1/"+k)] for k in ("1-4","2-2","3-2","3-3","3-3-1","4-2")}
    assert len(by_id)==len(by_path)
    row=by_path["2-2"]
    assert row["paths"]==["$.I1.A1","$.I1.A2","$.I2.L.L","$.I2.L.R","$.I2.R","$.I3.L.L","$.I3.L.R","$.I4","$.I5"]
    assert row["values"]==[str(int(x))for x in before[:9]]
    assert by_path["4-2"]["values"]==["3","4"]and not {"이름표","전선"}.intersection(r["function"]for r in doc["rows"])
    edit=["--session",doc["session"]]
    for idx in (3,2,7,8,1,0,5):
        edit.extend(["--set",row["site"],int(before[idx]),int(after[idx]),"--at",idx+1])
    for ident,idx in [("3-3",9),("3-3-1",10)]:
        edit.extend(["--add",by_path[ident]["site"],before[idx],after[idx]-before[idx]])
    dest=w/"changed";plan=publish(args,edit,dest)
    oracle=build_one(w/"expected",source(*after),app)
    assert digest(oracle[4])==digest(flags(dest)[4])and digest(oracle[2])==digest(flags(dest)[2])
    observed=run("run",dest/"program.obc","화면::값")
    assert observed==[-91,22,1,16,-big,42]
    assert checked(EXE,"run",dest/"program.obc","화면::금액").stdout.decode().strip()=="13/4"
    return dict(changes=len(plan["changes"]),paths=row["paths"],observed=observed,expected=digest(oracle[4]))

def paging(w):
    consumer="""1 함수 표본 모듈:고객 범위:공개
1-1 출력 목록<정수>
1-2 반환 자료::다수()"""
    def data(nums):
        terms=[f"({n})*({i+1})"for i,n in enumerate(nums)]
        return "1 함수 다수 모듈:표 범위:공개\n1-1 출력 목록<정수>\n1-2 반환 ["+",".join(terms)+"]"
    nums=[i-52 for i in range(129)]
    args=build_one(w/"data",data(nums),consumer)
    info=lookup(args);row,=info["rows"];prefix=["--session",info["session"]]
    assert row["moreValues"]and len(row["paths"])==128 and row["length"]==258
    assert run("items",*args)["total"]==0
    values=[];routes=[]
    for start in (1,129,257):
        part=run("literals",*args,*prefix,"--read",1,start,128)["row"]
        values.extend(map(int,part["values"]));routes.extend(part["paths"])
    assert values==[v for i,n in enumerate(nums,1)for v in (n,i)]and len(set(routes))==258
    edits=list(prefix)
    for i,n in enumerate(nums[:128]):
        edits.extend(["--set",1,n,n+1,"--at",2*i+1])
    run("preview-literals",*args,*edits,"--set",1,nums[-1],0,"--at",257,fail="E_COUNT")
    run("literals",*args,*prefix,"--read",1,1,129,fail="E_ARGUMENT")
    tool=ui.Review(args[0],args[2],[args[4]])
    assert tool.list_rows()=={"error":"E_PAGE"}and not tool.refs
    dest=w/"batch";plan=publish(args,edits,dest)
    assert len(plan["changes"])==128 and [x["literalPath"]for x in plan["changes"]]==routes[:256:2]
    after=[n+1 for n in nums[:-1]]+[nums[-1]]
    assert run("run",dest/"program.obc","고객::표본")==[n*i for i,n in enumerate(after,1)]
    oracle=build_one(w/"oracle",data(after),consumer)
    assert digest(oracle[4])==digest(flags(dest)[4])
    return dict(literals=len(values),changes=len(plan["changes"]),last=routes[-1],ticket=plan["ticket"])

def interface(w):
    src,lock,*libs=paths(BOOK)
    cli=[sys.executable,"-I","-X","utf8",OUT/"omnis_literals.py","--source",src,"--lock",lock,
         "--request",DEMO["request"],"--stdio"]
    for lib in libs:cli.extend(["--library",lib])
    before=files(BOOK)
    lookup=dict(tool="list");edit=dict(tool="edit",target="s2",at=2,old=3,new=6)
    def send(actions,inline=False):
        p=subprocess.run([*cli,*(["--inline"]if inline else [])],capture_output=True,timeout=30,
            input=("\n".join(wire(a)for a in actions)+"\n").encode())
        assert not p.returncode and not p.stderr,p.stderr
        data=[json.loads(line)for line in p.stdout.splitlines()]
        assert not data[-1]["saved"]and files(BOOK)==before
        return data
    a=send([lookup,dict(tool="source"),edit]);b=send([lookup,edit],True)
    assert a[-1]==b[-1]and a[-1]["status"]=="review"and a[-1]["proposal"]["change"]["literalPath"]=="$.R"
    assert "식"not in json.loads(a[1]["messages"][-1]["content"])[0]
    assert json.loads(a[2]["messages"][-1]["content"])["식"]["s2"]==json.loads(b[1]["messages"][-1]["content"])[1]["식"]
    assert send([lookup,dict(edit,old=8),dict(edit,at=3)])[-1]["status"]=="rejected"
    assert send([dict(tool="ask")])[-1]["status"]=="ask"
    assert send([dict(edit,target="../../a"),dict(edit,at=2)])[-1]["status"]=="rejected"
    changes=0
    for index in range(4):
        p=w/str(index);shutil.copytree(BOOK,p)
        src,lock,*libs=paths(p)
        session=ui.Review(src,lock,libs)
        def scripted(messages,schema,i):
            if i:
                with session.inputs[index].open("ab")as f:f.write(b"\n")
            return dict(answer=wire(edit if i else lookup))
        response=session.run(DEMO["request"],scripted)
        assert response["status"]=="stale"and not session.refs
        assert [t["command"]for t in session.log]==["literals"]
        changes+=1
    return dict(stale=changes,proposal=a[-1])

def check(w):
    def folder(name):
        path=w/name;path.mkdir();return path
    return dict(binary=digest(EXE),demo=demo(folder("demo")),nested=nested(folder("nested")),
                paging=paging(folder("pages")),interface=interface(folder("cli")))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=check(Path(d))
    if "--record"in sys.argv:save("proof",r)
    assert get("proof")==r
    print("PASS",len(r["demo"]["rejected"]),r["nested"]["changes"],r["paging"]["changes"],r["interface"]["stale"])
