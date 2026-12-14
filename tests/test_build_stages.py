"""Comparison of four implementations and the new optional input-stage diagnostics."""
from pathlib import Path
from zipfile import ZipFile
from itertools import product
import json,tempfile
from test_build_record_results import ROOT,OUT as LAST,TOOL,EXE,STAGE,FILES,uid,packed,pin,revision,ok,digest,rejected,execute,wire

OUT=ROOT/"output/build-stages-0.23"
FRESH=ROOT/"build/omnis-stages-seed.exe"
PRIOR=LAST/"OMNIS_예약확인과실패검사_Windows-x64.zip"
EARLY=ROOT/"tests/주소먼저.omni"
LOSS=ROOT/"tests/입력대기.omni"
EXAMPLE=ROOT/"tests/배송비사본.omni"
RULES=ROOT/"src/bootstrap/bind/준비검사.omni"
def previous(work):
    stage=work/"prior";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for n in FILES:(stage/n).write_bytes(z.read(n))
    return stage/FILES[0]
def tools():return {k:digest(STAGE/k) for k in FILES}
def compare(w,old,src,expected,*entry):
    hashes=[]
    for i,t in enumerate((EXE,FRESH,old,TOOL)):
        dest=w/f"{src.name}{i}.obc"
        raw=ok(t,"build",src,dest,*(["--stats","--explain-results"] if t==TOOL else []))
        hashes.append(digest(dest))
    assert len(set(hashes))==1
    stats=json.loads(raw);assert stats["stageSteps"]==stats["stageCalls"]+stats["stageReuses"]
    ok(TOOL,"check",dest)
    for t,p in ((EXE,src),(FRESH,src),(TOOL,dest)):
        answer=ok(t,"run",p,*entry).decode().strip()
        assert (answer==expected if isinstance(expected,str) else json.loads(answer)==expected),(src,answer,expected)
    return dict(source=digest(src),image=hashes[0],stats=stats,value=expected)

def matrix(w,old):
    rows=[]
    flag=lambda i:("거짓","참")[i]
    for mode,a,b,c in product(("call","assemble","element","admission","borrow","invalid"),range(2),range(2),range(2)):
        states=["earlier"]*a+["current"]*(b if mode in ("call","assemble","element") else 0)
        if mode=="invalid":states=["invalid"]
        if mode=="admission" and b and not c:states=["reject"]
        args=f'mode:"{mode}",waiting:{flag(a)},pending:{flag(b)},stored:{flag(c)}'
        rows.append(("준비결정("+args+")",(states or ["empty"])[0]))
    for out,link,c in product(("read","carry","other","replaced","bogus"),("field","assign","compute","base","same","bad"),range(2)):
        lookup={"field":("other",out),"assign":("read",out),"compute":("read","read"),
                "same":(out,out),"base":(out,"replaced")}
        want=lookup.get(link,("invalid","invalid"))[c] if out!="bogus" else "invalid"
        rows.append((f'칸전달(outer:"{out}",link:"{link}",selected:{flag(c)})',want))
    src=w/"matrix.omni"
    body=RULES.read_text(encoding="utf8")+"""
38 함수 시험 모듈:준비검사 범위:공개
38-1 출력 목록<글자>
38-2 변수 답 종류:목록<글자> 값:[]
"""
    for i,(expr,_) in enumerate(rows,3):body+=f"38-{i} 바꾸기 대상:답 값:목록.추가(답,{expr})\n"
    src.write_bytes((body+f"38-{len(rows)+3} 반환 답\n").encode())
    data=compare(w,old,src,[v for _,v in rows],"준비검사::시험")
    return dict(**data,stage=48,route=60)

def cases():
    from itertools import permutations
    early='실패("주소 없음")'
    yield "early",EARLY.read_text(encoding="utf8"),early,[]
    yield "loss",LOSS.read_text(encoding="utf8"),None,["'마감'","1번째로 쓴 입력 '승인'","2번째 입력 '거리'"]
    yield "parcelDemo",EXAMPLE.read_text(encoding="utf8"),[3,3000,6000],[]
    base=LOSS.read_text(encoding="utf8")
    helper=base[base.index("2 함수"):].replace("4-3 출력 정수","4-3 입력 적립 종류:결과<정수,글자>\n4-3-1 출력 정수\n4-3-2 호출 값:처리(적립)")
    helper=helper.replace("4-3-2","4-6").replace("4-3-1","4-5").replace("4-4","4-7")
    from test_build_record_results import handler
    helper+=handler.replace("\n3-","\n5-").replace("3 함수","5 함수")
    start="1 함수 주함수\n1-1 출력 결과<정수,글자>\n1-2 반환 성공("
    for idx,order in enumerate(permutations(("승인","적립","거리"))):
        args=",".join(k+":"+("전파(주소확인())" if k=="거리" else "결제()") for k in order)
        src=start+"마감("+args+"))\n"+helper
        index=order.index("거리")
        yield "order"+str(idx),src,None if index else early,([f"1번째로 쓴 입력 '{order[0]}'",f"{index+1}번째 입력 '거리'"] if index else [])
    one='결과<정수,글자>'
    top="1 함수 주함수\n1-1 출력 결과<{}"+",글자>\n1-2 반환 성공({})\n"
    tail=base[base.index("2 함수"):base.index("4 함수")]
    rec=f"4 묶음 예약\n4-1 칸 거리 종류:정수\n4-2 칸 승인 종류:{one}\n"
    for k,v,msg in (("record","예약(승인:결제(),거리:전파(주소확인()))",["'승인'","'거리'"]),
                    ("copy","묶음.복사(예약(거리:1,승인:결제()),거리:전파(주소확인()))",["복사 원본","'거리'"]),
                    ("safe","예약(거리:전파(주소확인()),승인:결제())",[])):
        yield k,top.format("예약",v)+tail+rec,None if msg else early,msg
    for k,v,msg in (("list","[결제(),성공(전파(주소확인()))]",["1번째 값","2번째 값"]),
                    ("listSafe","[성공(전파(주소확인())),결제()]",[])):
        yield k,top.format(f"목록<{one}>",v)+tail,None if msg else early,msg
    admission="""1 함수 주함수
1-1 출력 result<task<integer,text>,task.start_error>
1-2 반환 task.start(worker(실패("임시")))
2 함수 worker
2-1 입력 arg 종류:결과<정수,글자>
2-2 출력 결과<정수,글자>
2-3 반환 arg
"""
    yield "admit",admission,None,["'worker'","'arg'","임시 결과"]
    yield "stored",admission.replace("1-2 반환",'1-2 상수 보관 종류:결과<정수,글자> 값:실패("a")\n1-3 반환').replace('worker(실패("임시"))','worker(보관)'),None,["'보관'"]

def examples(w,old):
    rows={}
    for key,src,expected,detail in cases():
        path=w/(key+".omni");path.write_bytes(src.encode())
        if expected is not None:rows[key]=compare(w,old,path,expected);continue
        dest=w/"never.obc"
        msgs=[rejected("E_UNHANDLED",exe,"build",path,dest) for exe in (EXE,FRESH,old,TOOL)]
        info=rejected("E_UNHANDLED",TOOL,"build",path,dest,"--explain-results")
        assert len(set(msgs))==1 and all(t in info for t in detail) and not dest.exists(),(key,msgs,info)
        rows[key]=dict(source=digest(path),error=msgs[0].split(path.name)[-1],explanation=info.split(path.name)[-1])
    return rows

def mutants(w,old):
    stage=w/"fault";stage.mkdir()
    for name in FILES:(stage/name).write_bytes((STAGE/name).read_bytes())
    exe=stage/FILES[0];checker=stage/"contracts.obc";dest=w/"never.obc"
    checker.write_bytes((old.parent/"contracts.obc").read_bytes())
    rejected("E_NAME",exe,"build",EARLY,dest)
    legacy=w/"legacy.obc"
    stats=json.loads(ok(TOOL,"build",EARLY,legacy,"--checker",checker,"--stats"))
    assert not stats["stageCalls"] and stats["resultCalls"]
    assert ok(TOOL,"run",legacy).decode().strip()=='실패("주소 없음")'
    rejected("E_UNHANDLED",TOOL,"build",LOSS,dest,"--checker",checker)
    body=(STAGE/"contracts.omni").read_text(encoding="utf8")
    p=packed(w,"parcel",EXAMPLE.read_text(encoding="utf8"))
    changes=[
        ("admit",'636-6-1-1-1-1 반환 "reject"','636-6-1-1-1-1 반환 "empty"',"admit"),
        ("drop",'636-8-1-1 반환 "current"','636-8-1-1 반환 "empty"',"loss"),
        ("shift",'636-7-1-1 반환 "earlier"','636-7-1-1 반환 "current"',"order0"),
        ("create",'636-8-2-1 반환 "empty"','636-8-2-1 반환 "current"',"early"),
        ("ignore",'637-8-1-1 반환 "replaced"','637-8-1-1 반환 "carry"',None),
        ("other",'637-7-1-1 반환 "other"','637-7-1-1 반환 "carry"',None),
        ("carry",'637-9-1-1 반환 outer','637-9-1-1 반환 "read"',None),
        ("missing-stage","636 함수 준비결정","636 함수 대체","early"),
        ("missing-field","637 함수 칸전달","637 함수 대체",None)]
    errors={}
    for name,original,broken,key in changes:
        assert body.count(original)==1,original
        src=w/(name+"-fault.omni")
        src.write_bytes(body.replace(original,broken).encode())
        image=src.with_suffix(".obc")
        ok(FRESH,"build",src,image)
        checker.write_bytes(image.read_bytes())
        code="E_NAME" if name.startswith("missing") else "E_BIND_PROFILE"
        if key:
            sample=w/(key+".omni")
            rejected(code,exe,"build",sample,dest)
            rejected(code,TOOL,"build",sample,dest,"--checker",checker)
        else:rejected(code,exe,"uses-of",p,revision(p),"--field",uid("2-2","parcel"),uid("1-3","parcel"))
        assert not dest.exists()
        errors[name]=code
    return dict(legacy=stats,faults=errors)

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=previous(w)
        data=dict(toolSha256=tools(),prior=digest(PRIOR),fresh=digest(FRESH),seed=digest(EXE),
                  matrix=matrix(w,old),programs=examples(w,old),mutants=mutants(w,old))
        (OUT/"stages.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS",len(data["matrix"]["value"]),len(data["programs"]),len(data["mutants"]["faults"]))
if __name__=="__main__":main()
