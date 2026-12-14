"""Unconsumed results across real program boundaries and checked 64-bit words."""
import json
from pathlib import Path
from itertools import product
from random import Random
import tempfile
from zipfile import ZipFile
from review_build_cases import (ROOT,OUT as LAST,TOOL,EXE,FILES,STAGE,ok,digest,revision,packed,uid,wire)
from test_build_paths import rejected,find,pin

OUT=ROOT/"output/build-results-0.23"
PRIOR=LAST/"OMNIS_센서재조회와갈래검사_Windows-x64.zip"
EXAMPLE=ROOT/"tests/공연조명.omni"
FRESH=ROOT/"build/omnis-results-seed.exe"
QUERY=("공연","input","설정","밝기")
DEST=("--into","조명","--write","set")
NAMES=("오프닝","독주","피날레")
VALUES=(80,50,100)
def previous(work):
    stage=work/"prior";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for n in FILES: (stage/n).write_bytes(z.read(n))
    return stage/FILES[0]

def compare(work,src,prior,want=None):
    img=work/(src.name+".obc")
    stats=json.loads(ok(TOOL,"build",src,img,"--stats"))
    assert stats["resultWords"]+stats["resultChanges"]==stats["resultCalls"]+stats["resultReuses"]
    ok(TOOL,"check",img)
    if want is not None:
        expected=want if isinstance(want,str) else json.dumps(want)
        for exe,f in ((EXE,src),(TOOL,img)):
            assert ok(exe,"run",f).decode().strip()==expected,(src,want)
    for i,exe in enumerate((EXE,FRESH,prior)):
        ref=work/(src.name+str(i)+".obc")
        ok(exe,"build",src,ref)
        assert ref.read_bytes()==img.read_bytes()
    return {"sha256":digest(src),"image":digest(img),"stats":stats,"value":want}

def kernels(work):
    rng=Random(62829)
    words=[0,1,3,2**63,2**64-1,0xAAAAAAAAAAAAAAAA,0x5555555555555555]
    pairs=list(product(words,repeat=2))+[(rng.getrandbits(64),rng.getrandbits(64)) for _ in range(48)]
    change=[];leave=[]
    def word(x): return "0b"+format(x,"064b")
    for (p,s),mark in product(pairs,[True,False]):
        expr=f"의무변경(pending:{word(p)},slots:{word(s)},retain:{str(mark).lower()})"
        change.append((f"integer.widen(unsigned<64>.reinterpret({expr}))",(p|s) if mark else (p&~s)))
    def edge(action,tails,outer,own,staged,pending,mask):
        lost=pending&mask
        v=(lost&-lost).bit_length()
        if action in ("return","propagate"):
            if tails: v=65
            elif staged: v=66
        elif action in ("continue","break"):
            if tails>outer+int(action=="continue" and own):v=67
        elif action not in ("scope","replace"):v=68
        expr=(f'떠나는칸(action:"{action}",tails:{tails},outer:{outer},own:{str(own).lower()},'
              f'staged:{str(staged).lower()},pending:{word(pending)},leaving:{word(mask)})')
        leave.append((expr,v))
    for a,t,o,b,s in product(("return","propagate","break","continue","scope","replace","bad"),range(4),range(3),[True,False],[True,False]):
        edge(a,t,o,b,s,*rng.choice(pairs))
    for i in range(64):
        edge("scope",0,0,False,False,2**64-1,(2**64-1)<<i & (2**64-1))
        edge("return",0,0,False,False,2**i,2**64-1)
    body=(ROOT/"src/bootstrap/bind/결과검사.omni").read_text(encoding="utf8")
    for k,seq in enumerate((change,leave),30):
        body+=f"\n{k} 함수 시험{k} 모듈:결과검사 범위:공개\n{k}-1 출력 목록<정수>\n{k}-2 변수 답 종류:목록<정수> 값:[]\n"
        for i,(expr,v) in enumerate(seq,3):
            body+=f"{k}-{i} 바꾸기 대상:답 값:목록.추가(답,{expr})\n"
        body+=f"{k}-{len(seq)+3} 반환 답\n"
    src=work/"matrix.omni";src.write_bytes(body.encode())
    img=work/"matrix.obc";ref=work/"baseline.obc"
    ok(EXE,"build",src,ref);ok(TOOL,"build",src,img)
    assert img.read_bytes()==ref.read_bytes()
    for k,seq in enumerate((change,leave),30):
        actual=json.loads(ok(TOOL,"run",img,f"결과검사::시험{k}"))
        assert actual==[v for _,v in seq]
    return {"change":len(change),"leave":len(leave),"image":digest(img),"source":digest(src)}

def examples():
    cases={}
    result="결과<정수,글자>"
    r='1-2 변수 r 종류:결과<정수,글자> 값:실패("거절")\n'
    def take(p,x="r"):
        return f"{p} 대조 값:{x}\n{p}-1 경우 패턴:성공(v)\n{p}-2 경우 패턴:실패(e)\n"
    def add(k,body,want=7,detail="",typ="정수",extra=""):
        cases[k]=(f"1 함수 주함수\n1-1 출력 {typ}\n"+body+"\n"+extra,want,detail)
    add("return",r+"1-3 반환 7",None,"'r'")
    add("handled",r+take("1-3")+"1-4 반환 7")
    add("pass",r+"1-3 반환 r",'실패("거절")',typ=result)
    add("replace",r+'1-3 바꾸기 대상:r 값:성공(7)\n'+take("1-4")+"1-5 반환 7",None,"'r'")
    add("reassign",r+take("1-3")+'1-4 바꾸기 대상:r 값:성공(7)\n'+take("1-5")+"1-6 반환 7")
    add("transfer",r+"1-3 상수 s 값:r\n"+take("1-4","s")+"1-5 반환 7")
    add("moved",r+"1-3 상수 s 값:r\n1-4 반환 7",None,"'s'")
    add("priority",r+r.replace("1-2 변수 r","1-3 변수 s")+"1-4 반환 7",None,"'r'")
    fail='전파(결과<정수,글자>.실패("두번째"))'
    add("propagate",r+f"1-3 반환 성공({fail})",None,"'r'",result)
    add("propagate-ok",r+take("1-3")+f"1-4 반환 성공({fail})",'실패("두번째")',typ=result)
    helper='2 함수 받기\n2-1 입력 a 종류:결과<정수,글자>\n2-2 입력 b 종류:정수\n2-3 출력 정수\n'+take("2-4","a")+"2-5 반환 b\n"
    add("staged",f'1-2 반환 성공(받기(a:실패("첫째"),b:{fail}))',None,"함수 인자",result,helper)
    add("staged-first",r+f'1-3 반환 성공(받기(a:성공(0),b:{fail}))',None,"함수 인자",result,helper)
    add("early",f'1-2 반환 성공(받기(b:{fail},a:실패("첫째")))','실패("두번째")',typ=result,extra=helper)
    seq='1-2 상수 목록값 종류:목록<결과<정수,글자>> 값:[성공(1),실패("예외")]\n1-3 반복 방식:각각 이름:r 모음:목록값\n'
    match=take("1-3-1")
    for name,jump,reason in (("break","중단","나머지"),("skip","건너뜀","'r'"),("exit","반환 7","목록에")):
        add(name,seq+"1-3-1 "+jump+"\n1-4 반환 7",None,reason)
        add(name+"-taken",seq+match+"1-3-2 "+jump+"\n1-4 반환 7",7 if name=="skip" else None,"" if name=="skip" else reason)
    nested=seq+match+"1-3-2 반복 방식:계속\n"
    add("skip-outer",nested+'1-3-2-1 건너뜀 대상:"1-3"\n1-4 반환 7')
    add("leave-outer",nested+'1-3-2-1 중단 대상:"1-3"\n1-4 반환 7',None,"나머지")
    add("leave-inner",nested+"1-3-2-1 중단\n1-4 반환 7")
    add("tails-outer",nested.replace("방식:계속","방식:각각 이름:y 모음:목록값")+
        '1-3-2-1 건너뜀 대상:"1-3"\n1-4 반환 7')
    inner=nested.replace("방식:계속",'방식:각각 이름:y 모음:[결과<정수,글자>.성공(1),결과<정수,글자>.실패("안쪽")]')
    add("two-tails",inner+take("1-3-2-1","y")+'1-3-2-2 건너뜀 대상:"1-3"\n1-4 반환 7',None,"나머지")
    add("keep-two",inner+take("1-3-2-1","y")+"1-3-2-2 건너뜀\n1-4 반환 7")
    for i in (1,2):
        intro='1-2 반복 방식:각각 이름:r 모음:['+','.join(['결과<정수,글자>.성공(1)']*i)+']\n'
        add("literal"+str(i),intro+take("1-2-1")+"1-2-2 중단\n1-3 반환 7",7 if i==1 else None,"" if i==1 else "나머지")
    intro='1-2 반복 방식:계속\n1-2-1 상수 local 종류:결과<정수,글자> 값:성공(1)\n'
    add("loop-local",intro+"1-2-2 중단\n1-3 반환 7",None,"'local'")
    add("loop-kept",r+"1-3 반복 방식:계속\n1-3-1 중단\n"+take("1-4")+"1-5 반환 7")
    add("scope",'1-2 조건 값:참\n1-2-1 참일때\n1-2-1-1 상수 r 종류:결과<정수,글자> 값:성공(1)\n1-2-2 거짓일때\n1-3 반환 7',None,"'r'")
    for bits in product([True,False],repeat=2):
        for cond in ("참","거짓","flag"):
            left,right=bits
            body=r+"1-3 상수 flag 값:참\n1-4 조건 값:"+cond+"\n1-4-1 참일때\n"+(take("1-4-1-1") if left else "")+"1-4-2 거짓일때\n"+(take("1-4-2-1") if right else "")+"1-5 반환 7"
            safe=left if cond=="참" else right if cond=="거짓" else left and right
            add("branch"+str(int(left))+str(int(right))+cond,body,7 if safe else None,"" if safe else "'r'")
    pair="2 묶음 쌍\n2-1 칸 왼쪽 종류:결과<정수,글자>\n2-2 칸 오른쪽 종류:결과<정수,글자>\n"
    for i in range(4):
        body='1-2 상수 p 값:쌍(왼쪽:성공(1),오른쪽:실패("오류"))\n'
        if i&1: body+=take("1-3","p.왼쪽")
        if i&2: body+=take("1-4","p.오른쪽")
        add("fields"+str(i),body+"1-5 반환 7",7 if i==3 else None,"" if i==3 else "'p'",extra=pair)
    for last in (63,64,127,128,191,192,255):
        body="".join(f'1-{i+2} 상수 r{i} 종류:결과<정수,글자> 값:성공(1)\n' for i in range(last+1))
        # Passing a result to an already checked function discharges one slot
        # without adding local pattern variables to the 256-slot caller.
        body+="".join(f'1-{i+300} 호출 값:처리(r{i})\n' for i in range(last))
        accept='2 함수 처리\n2-1 입력 a 종류:결과<정수,글자>\n2-2 출력 정수\n'+take("2-3","a")+"2-4 반환 1\n"
        add("slot"+str(last),body+"1-600 반환 7",None,f"'r{last}'",extra=accept)
        add("clear"+str(last),body+f"1-599 호출 값:처리(r{last})\n1-600 반환 7",extra=accept)
    return cases

def diagnostics(work,old):
    results={}
    for key,(text,want,error) in examples().items():
        src=work/(key+".omni");src.write_bytes(text.encode())
        if error:
            dest=work/"never.obc"
            msgs=[rejected("E_UNHANDLED",exe,"build",src,dest) for exe in (EXE,FRESH,old,TOOL)]
            assert len(set(msgs))==1 and error in msgs[0] and not dest.exists(),(key,msgs,error)
            results[key]={"error":msgs[0].split(src.name)[-1],"sha256":digest(src)}
        else: results[key]=compare(work,src,old,want)
    return results

def mutants(w,old):
    stage=w/"fault";stage.mkdir()
    for n in FILES: (stage/n).write_bytes((STAGE/n).read_bytes())
    tool=stage/FILES[0];bad=stage/"contracts.obc";dest=w/"never.obc"
    bad.write_bytes((old.parent/"contracts.obc").read_bytes())
    rejected("E_NAME",tool,"build",EXAMPLE,dest)
    legacy=w/"legacy.obc"
    stats=json.loads(ok(TOOL,"build",EXAMPLE,legacy,"--stats","--checker",bad))
    assert stats["caseCalls"] and not stats["resultCalls"] and digest(legacy)==digest(w/(EXAMPLE.name+".obc"))
    text=(STAGE/"contracts.omni").read_text(encoding="utf8")
    tests=[
        ("set","628-5-1-1 반환 bits.bit_or(pending,slots)","628-5-1-1 반환 pending",EXAMPLE),
        ("clear","628-5-2-1 반환 bits.bit_and(pending,bits.bit_not(slots))","628-5-2-1 반환 pending",EXAMPLE),
        ("tail","629-9-1-1-1-1 반환 65","629-9-1-1-1-1 반환 0",w/"exit.omni"),
        ("arg","629-9-1-2-1-1 반환 66","629-9-1-2-1-1 반환 0",w/"staged.omni"),
        ("jump","629-9-2-1-1-3-1-1 반환 67","629-9-2-1-1-3-1-1 반환 0",w/"break.omni"),
        ("continue","629-9-2-1-1-2-1-1 바꾸기 대상:saved 값:saved+1","629-9-2-1-1-2-1-1 바꾸기 대상:saved 값:saved",w/"skip-taken.omni"),
        ("boundary","629-11-1-1 반환 0","629-11-1-1 반환 5",EXAMPLE),
        ("range","629-11-1-1 반환 0","629-11-1-1 반환 68",EXAMPLE),
        ("negative","629-11-1-1 반환 0","629-11-1-1 반환 -1",EXAMPLE),
        ("slot","629-13-1-2-1-1-1 반환 index+1","629-13-1-2-1-1-1 반환 1",w/"slot255.omni"),
        ("drop","629-13-1-2-1-1-1 반환 index+1","629-13-1-2-1-1-1 반환 0",w/"replace.omni"),
        ("missing-move","628 함수 의무변경","628 함수 누락",EXAMPLE),
        ("missing-exit","629 함수 떠나는칸","629 함수 누락",EXAMPLE)]
    errors={}
    for name,before,after,src in tests:
        assert text.count(before)==1
        code="E_NAME" if name.startswith("missing") else "E_BIND_PROFILE"
        file=w/(name+"-fault.omni");file.write_bytes(text.replace(before,after).encode())
        image=file.with_suffix(".obc")
        ok(FRESH,"build",file,image)
        bad.write_bytes(image.read_bytes())
        rejected(code,tool,"build",src,dest)
        rejected(code,TOOL,"build",src,dest,"--checker",bad)
        assert not dest.exists()
        errors[name]=code
    return {"legacyOverride":stats,"faults":errors}

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d);old=previous(work)
        data={"toolSha256":{n:digest(STAGE/n) for n in FILES},"fresh":digest(FRESH),"seed":digest(EXE),"prior":digest(PRIOR)}
        data["source"]=compare(work,EXAMPLE,old,[[80,10,50,10,100,10],[]])
        data["kernels"]=kernels(work)
        data["programs"]=diagnostics(work,old)
        print("PASS",data["kernels"],len(data["programs"]),flush=True)
        data["mutants"]=mutants(work,old)
        print("PASS",data["mutants"]["faults"])
        (OUT/"results.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
