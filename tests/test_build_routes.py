"""Compare position-sensitive checks with the frozen #28 compiler and observed launches."""
from zipfile import ZipFile
import test_build_flowcheck as prev
from test_build_flowcheck import (ROOT,OUT as LAST,TOOL,STAGE,EXE,FILES,Path,tools,packed,ok,digest,execute,json,
                                  cases,custom,parsed,entry,BAD,COMBINED,sha,wire,MAIN,GIVE,tempfile)
from ticket_review import combine
from itertools import product
from review_build_paths import Counts,SIZES
from review_task_audit import source

FRESH=ROOT/"build/omnis-routes-seed.exe"
STRESS=ROOT/"build/omnis-routes-stress.exe"
PRIOR=LAST/"OMNIS_실행전작업표검사_Windows-x64.zip"
OUT=ROOT/"output/build-routes-0.23"
DEMO=ROOT/"tests/포장확인.omni"
STOP=ROOT/"tests/접수중단.omni"
SKIP=ROOT/"tests/빈반복.omni"

def previous(w):
    stage=w/"old";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for f in FILES:(stage/f).write_bytes(z.read(f))
    assert {f:digest(stage/f) for f in FILES}==prev.read("verification")["toolSha256"]
    return stage/FILES[0]
def save(name,obj):(OUT/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
def read(name):return json.loads((OUT/(name+".json")).read_bytes())

def demo(n=3,order=(1,0,2),replace=None,templates=None,word="작업.시작",arg="3"):
    text="""1 함수 포장
1-1 입력 수량 종류:정수
1-2 출력 결과<정수,글자>
1-3 반환 성공(수량)

2 함수 반영
2-1 입력 표 종류:작업<정수,글자>
2-2 출력 정수
2-3 대조 값:작업.기다림(표)
2-3-1 경우 패턴:성공(개수)
2-3-1-1 반환 개수
2-3-2 경우 패턴:실패(원인)
2-3-2-1 반환 0

3 함수 주함수
3-1 출력 결과<정수,작업.시작실패>
3-2 변수 합 종류:정수 값:0
"""
    lists=templates or ("거짓,거짓","참,거짓","참,참")
    for j,which in enumerate(order,3):
        number=arg if replace is None or replace[0]!=j else str(replace[1])
        text+=f"""3-{j} 반복 방식:각각 모음:[{lists[which]}] 이름:확인{j}
3-{j}-1 상수 표{j} 값:전파({word}(포장(수량:{number})))
3-{j}-2 조건 값:확인{j}
3-{j}-2-1 참일때
3-{j}-2-1-1 바꾸기 대상:합 값:합 + 반영(표:표{j})
3-{j}-2-2 거짓일때
"""
    return text+f"3-{len(order)+3} 반환 성공(합)\n"+"".join(f"{i} 함수 예비{i}\n{i}-1 출력 정수\n{i}-2 반환 {i}\n" for i in range(4,n+1))
start='const x value:propagate(task.start(bad()))'
denied='const missing value:propagate(task.start(bad(),-1))'
simple='result<integer,task.start_error>'
at=entry(simple,[denied,start,'return ok(3)'])
def loop(n):return entry(simple,[f'loop mode:times count:{n}\n3-2-1 '+start,'return ok(3)'])
def each(bools):return entry(simple,[f'loop mode:each items:[{bools}] name:k\n3-2-1 '+start+'\n3-2-2 조건 값:k\n3-2-2-1 참일때\n3-2-2-1-1 대조 값:task.wait(x)\n3-2-2-1-1-1 경우 패턴:성공(v)\n3-2-2-1-1-2 경우 패턴:실패(e)\n3-2-2-2 거짓일때','return ok(3)'])

def walk(h,num):
    return f"대조 값:task.wait({h})\n{num}-1 경우 패턴:성공(v)\n{num}-2 경우 패턴:실패(e)"

def additions():
    # Expected status is specified independently of either compiler.
    out={"after":(BAD+at,["refused"]),"zero":(BAD+loop(0),[]),"one":(BAD+loop(1),["drop"]),
         "demo":(demo(),["mixed","drop","wait"]),"scoped":(demo(word="작업.구역"),["mixed","drop","wait"])}
    for n in range(1,5):
        for flags in product((0,1),repeat=n):
            text=each(",".join("true" if i else "false" for i in flags))
            out["flags"+"".join(map(str,flags))]=BAD+text,["wait" if all(flags) else "mixed" if any(flags) else "drop"]
    helper="""4 function create
4-1 input limit type:integer
4-2 output result<task<integer,text>,task.start_error>
4-3 return task.start(bad(),limit)
"""
    out["indirect"]=BAD+helper+at.replace("task.start(bad(),-1)","create(limit:-1)"),["refused"]
    out["stored"]=BAD+entry(simple,["const budget value:4294967296",denied.replace("-1","budget"),start,"return ok(3)"]),["refused"]
    out["guard"]=BAD+entry(simple,["대조 값:task.start(bad(),-1)\n3-2-1 경우 패턴:성공(h)\n3-2-1-1 "+start+
            "\n3-2-2 경우 패턴:실패(e)\n3-2-2-1 return ok(7)","return ok(3)"]),["refused"]
    out["recovery"]=BAD+entry(simple,["대조 값:task.start(bad(),-1)\n3-2-1 경우 패턴:성공(h)\n3-2-1-1 return ok(7)"+
            "\n3-2-2 경우 패턴:실패(e)\n3-2-2-1 "+start,"return ok(3)"]),["refused","drop"]
    out["retry"]=BAD+entry(simple,["loop mode:each items:[0,-1] name:b\n3-2-1 "+start.replace("bad())","bad(),b)")+
                "\n3-2-2 "+walk("x","3-2-2"),"return ok(3)"]),["wait"]
    out["nestedLoops"]=BAD+entry(simple,["loop mode:times count:2\n3-2-1 loop mode:each items:[true,true] name:a\n3-2-1-1 "+
                start+"\n3-2-1-2 "+walk("x","3-2-1-2"),"return ok(3)"]),["wait"]
    out["afterLoop"]=BAD+entry(simple,[start,"loop mode:times count:1\n3-3-1 "+walk("x","3-3-1"),"return ok(3)"]),["wait"]
    out["zeroAfter"]=BAD+entry(simple,[start,"loop mode:times count:0\n3-3-1 "+walk("x","3-3-1"),"return ok(3)"]),["drop"]
    out["append"]=BAD+entry(simple,[start,"const xs value:list.append([x],x)",
           "loop mode:each items:xs name:y\n3-4-1 "+walk("y","3-4-1"),"return ok(1)"]),["wait"]
    for i in (0,1,2):
        out[f"listAt{i}"]=BAD+entry(simple,[start,f"대조 값:list.at([x],{i})\n3-3-1 경우 패턴:있음(h)\n3-3-1-1 "+
                 walk("h","3-3-1-1")+"\n3-3-2 경우 패턴:없음","return ok(1)"]),["wait" if i==1 else "drop"]
    out["bound"]=BAD+entry(simple,[start,"loop mode:times count:128\n3-3-1 loop mode:times count:128\n3-3-1-1 const a value:1",
                walk("x","3-4"),"return ok(3)"]),["review"]
    return out

def configure():
    # Reuse the #28 cross-compiler and profile tests with the current binaries.
    prev.FRESH=FRESH;prev.STRESS=STRESS
    return prev

def check_one(w,p,name,old,want=None,*,run=True,flags=(),start=None):
    record=prev.checked(w,p,name,old,expect=want,flags=flags,start=start)
    image=w/(name+".obc");flow=record["flow"]
    before=json.loads(ok(old,"check-tasks",image,*([start] if start else [])))
    record.update(before=before)
    if run:
        raw=ok(TOOL,"audit-tasks",image,"--responsibility","--events")
        assert raw==ok(old,"audit-tasks",image,"--responsibility","--events")
        log=parsed(raw,image);rows=combine(log,flow)
        if name in cases():assert raw==(LAST/"captures"/(name+".jsonl")).read_bytes()
        if name.startswith("flags"):
            bits=name[5:]
            assert len(rows)==1 and rows[0]["readTickets"]==bits.count("1") and rows[0]["admitted"]==len(bits)
        if name in ("after","zero","indirect","stored","guard"):assert not log.tickets
        if name=="demo":assert [r["readTickets"] for r in rows]==[1,0,2]
        if name=="retry":assert rows[0]["denied"]=={"budget":1} and rows[0]["admitted"]==1
        record.update(capture=log.digest,actual=rows,value=log.end["value"])
    return record

def verify(rows):
    assert len(rows)==103
    def labels(row):return [s["status"] for s in row["sites"]]
    for k,v in prev.read("flow")["programs"].items():
        assert v["flow"]==rows[k]["before"] and v["source"]==rows[k]["source"],k
        assert labels(rows[k]["flow"])==(["wait"] if k=="iteration" else labels(v["flow"])),k
    for name,(_,want) in additions().items():assert labels(rows[name]["flow"])==want
    assert rows["bound"]["flow"]["scanComplete"] is False and rows["bound"]["flow"]["sites"][0]["reason"]=="analysis-limit"
    assert rows["bound"]["rejected"] is False and rows["recursive"]["flow"]["scanComplete"] is False
    for name in ("after","zero","indirect","stored","guard"):
        assert "drop" in labels(rows[name]["before"]) and not rows[name]["rejected"]
    assert rows["recovery"]["rejected"] and rows["flags00"]["rejected"]
    assert rows["iteration"]["actual"][0]["readTickets"]==1

def main():
    configure();OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=previous(w);rows={}
        for key,(text,want) in additions().items():
            rows[key]=check_one(w,packed(w,key,text),key,old,want,run=key!="bound")
        print("PASS",len(rows),"new cases",flush=True)
        for key,(text,want) in custom().items():
            rows[key]=check_one(w,packed(w,key,text),key,old,["wait"] if key=="iteration" else want,
                             run=key not in {"mixed","true","false","dead","never","recursive","large"})
        rows["alternate"]=check_one(w,GIVE,"alternate",old,start="접수",run=False)
        rows["linked"]=check_one(w,MAIN,"linked",old,flags=["--lock",LAST/"audit/작업.lock","--library",LAST/"audit/작업분기.ons"])
        for key,text in cases().items():
            rows[key]=check_one(w,packed(w,key,text),key,old)
        verify(rows)
        table=prev.matrix(w,old);earlier=prev.previous(w)
        save("routes",dict(toolSha256=tools(),prior=digest(PRIOR),fresh=digest(FRESH),stress=digest(STRESS),
                           programs=rows,matrix=table,invalid=prev.invalid(w,earlier)))
        print("PASS",len(rows),"routes",flush=True)
if __name__=="__main__":main()
