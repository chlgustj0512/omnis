"""Independent per-leaf oracle, cross-word transfers, diagnostics and malformed checker contracts."""
from itertools import product
from pathlib import Path
from random import Random
from zipfile import ZipFile
import json
import tempfile
from test_build_collections import (ROOT,OUT as LAST,STAGE,FILES,TOOL,EXE,uid,packed,revision,
                                    pin,ok,digest,rejected,execute,wire)

OUT=ROOT/"output/build-records-0.23"
FRESH=ROOT/"build/omnis-records-seed.exe"
PRIOR=LAST/"OMNIS_주문시간과목록검사_Windows-x64.zip"
RULES=ROOT/"src/bootstrap/bind/묶음결과.omni"
SAFE=ROOT/"tests/예약확인.omni"
LOSS=ROOT/"tests/예약누락.omni"
EXPECTED=["잔액 부족","B12"]

def previous(work):
    stage=work/"prior";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for n in FILES: (stage/n).write_bytes(z.read(n))
    return stage/FILES[0]

def compare(w,old,src,expected,*entry):
    images=[];priorError=None
    for k,exe in enumerate((EXE,FRESH,old,TOOL)):
        out=w/(src.name+str(k)+".obc")
        if exe==old and src.stem in ("clear255","clear256"):
            priorError=rejected("E_RESOURCE",exe,"build",src,out)
            assert "계산 예산" in priorError and not out.exists()
            continue
        raw=ok(exe,"build",src,out,*(["--stats"] if exe==TOOL else []))
        if exe==TOOL:
            stats=json.loads(raw)
            assert stats["recordCalls"]+stats["recordReuses"]==stats["recordWords"]
        images.append(digest(out))
    assert len(set(images))==1,(src,images)
    ok(TOOL,"check",out)
    for exe,path in ((EXE,src),(FRESH,src),(TOOL,out)):
        value=ok(exe,"run",path,*entry).decode().strip()
        assert (value==expected if isinstance(expected,str) else json.loads(value)==expected),(src,value,expected)
    return {"sha256":digest(src),"image":images[0],"stats":stats,"value":expected,"priorError":priorError}

def matrix(w,old):
    rng=Random(635)
    rows=[]
    # A set of numbered leaves is the reference, independent of the mask formula.
    spans=[(0,0),(0,64),(1,63),(63,1),(64,0),(63,0),(0,1),(17,23),(10,54)]
    for _ in range(32):
        a,b=sorted([rng.randrange(65),rng.randrange(65)])
        spans.append((a,b-a))
    for m,(a,n),word in product(("move","peek","extract","overwrite"),spans,(0,2**64-1,None)):
        if word is None: word=rng.getrandbits(64)
        chosen=set(range(a,a+n))
        held={i for i in range(64) if word>>i&1}
        inside=held&chosen;outside=held-chosen
        values={"move":(inside,outside,set()),"peek":(inside,held,set()),
                "extract":(inside,set(),outside),"overwrite":(set(),outside,inside)}[m]
        rows.append((m,a,n,word,[sum(2**i for i in bits) for bits in values]))
    for a,n in [(-1,0),(64,1),(0,-1),(0,65),(65,0),(2**128,1),(1,2**128)]:
        rows.append(("peek",a,n,0,[-1]))
    rows.append(("invalid",0,1,1,[-2]))
    body=RULES.read_text(encoding="utf8")+"""
36 함수 확인값 모듈:묶음결과 범위:공개
36-1 입력 reply 종류:결과<분리,글자>
36-2 출력 목록<정수>
36-3 대조 값:reply
36-3-1 경우 패턴:성공(part)
36-3-1-1 반환 [integer.widen(unsigned<64>.reinterpret(part.passed)),integer.widen(unsigned<64>.reinterpret(part.kept)),integer.widen(unsigned<64>.reinterpret(part.lost))]
36-3-2 경우 패턴:실패(reason)
36-3-2-1 조건 값:reason="range"
36-3-2-1-1 참일때
36-3-2-1-1-1 반환 [-1]
36-3-2-1-2 거짓일때
36-3-2-1-2-1 반환 [-2]
37 함수 시험 모듈:묶음결과 범위:공개
37-1 출력 목록<목록<정수>>
37-2 변수 답 종류:목록<목록<정수>> 값:[]
"""
    for i,(mode,start,width,pending,_) in enumerate(rows,3):
        expr=f'결과분리(mode:"{mode}",pending:0b{pending:064b},start:{start},width:{width})'
        body+=f'37-{i} 바꾸기 대상:답 값:목록.추가(답,확인값({expr}))\n'
    body+=f'37-{len(rows)+3} 반환 답\n'
    src=w/"matrix.omni";src.write_bytes(body.encode())
    info=compare(w,old,src,[row[-1] for row in rows],"묶음결과::시험")
    del info["value"]
    return dict(**info,valid=len(rows)-8,invalid=8)

R="결과<정수,글자>"
def chunk(n):
    return f'B{n}('+','.join(f'f{i}:성공({i})' for i in reversed(range(n)))+')'

def blocks(sizes):
    out=""
    for index,n in enumerate(sorted(set(sizes)),4):
        out+=f"{index} 묶음 B{n}\n"+"".join(f"{index}-{i+1} 칸 f{i} 종류:{R}\n" for i in range(n))
    return out

def wide(n,missing=-1):
    # Four full words, split into subrecords. A missing leaf has a unique source owner.
    lengths=[64]*(n//64)+([n%64] if n%64 else [])
    text="1 함수 주함수\n1-1 출력 정수\n1-2 상수 p 값:Large("+",".join(f"b{i}:{chunk(k)}" for i,k in enumerate(lengths))+")\n"
    for j in range(n):
        if j!=missing: text+=f"1-{j+3} 호출 값:처리(p.b{j//64}.f{j%64})\n"
    return (text+"1-300 반환 7\n2 묶음 Large\n"+
            "".join(f"2-{i+1} 칸 b{i} 종류:B{k}\n" for i,k in enumerate(lengths))+handler+blocks(lengths))

handler=f"""3 함수 처리
3-1 입력 arg 종류:{R}
3-2 출력 정수
3-3 대조 값:arg
3-3-1 경우 패턴:성공(v)
3-3-1-1 반환 v
3-3-2 경우 패턴:실패(e)
3-3-2-1 반환 0
"""
def unaligned(start,n,operation):
    # Sparse pending bits in a nested field straddling a word boundary.
    names=[f'a{i}' for i in range(start)]
    point=n//2
    initial=f"1 함수 주함수\n1-1 출력 정수\n1-2 상수 x 종류:{R} 값:실패(\"이전\")\n1-3 호출 값:처리(x)\n"
    temp="Bundle("+",".join([f"{v}:x" for v in names]+["part:B"+str(n)+"("+",".join(
          f"f{i}:"+("성공(9)" if i in {0,point,n-1} else "x" ) for i in reversed(range(n)))+")",
          "last:"+("성공(8)" if operation=="outside" else "x")])+")"
    tail="2 묶음 Bundle\n"+"".join(f"2-{i} 칸 {v} 종류:{R}\n" for i,v in enumerate(names,1))
    tail+=f"2-{start+1} 칸 part 종류:B{n}\n2-{start+2} 칸 last 종류:{R}\n"+handler+blocks([n])
    if operation in ("extract","outside"):
        initial+=f"1-4 상수 q 값:{temp}.part\n"
    else:
        initial+=f"1-4 상수 p 값:{temp}\n"
        if operation=="overwrite":initial+=f"1-5 상수 q 값:묶음.복사(p,part:{chunk(n)}).part\n"
        else:initial+="1-5 상수 q 값:p.part\n"
    for i in range(n):
        if i==point and operation=="missing":continue
        if i in {0,point,n-1}:initial+=f"1-{i+6} 호출 값:처리(q.f{i})\n"
    return initial+"1-100 반환 7\n"+tail

def programs():
    cases={"demo":(SAFE.read_text(encoding="utf8"),EXPECTED,""),
           "loss":(LOSS.read_text(encoding="utf8"),None,"꺼내지 않은")}
    for i in (0,63,64,127,128,191,192,255):
        cases[f"missing{i}"]=(wide(256,i),None,"'p'")
    for i in (63,64,65,127,128,129,255,256):
        cases[f"clear{i}"]=(wide(i),7,"")
    for start,n in ((1,64),(17,57),(58,13),(62,4)):
        for op,detail in (("extract",""),("outside","꺼내지 않은"),("move",""),("missing","'q'"),("overwrite","'part'")):
            cases[f"{op}{start}"]=(unaligned(start,n,op),None if detail else 7,detail)
    pair=f"2 묶음 Pair\n2-1 칸 first 종류:{R}\n2-2 칸 second 종류:{R}\n2-3 칸 id 종류:정수\n"
    init='Pair(first:실패("거절"),second:성공(1),id:1)'
    make="1-2 상수 p 값:"+init+"\n"
    for name,steps,detail in (
        ("peek","상수 판정값 값:p=p\n호출 값:처리(p.second)","'p'"),
        ("peekBoth","상수 판정값 값:p=p\n호출 값:처리(p.second)\n호출 값:처리(p.first)",""),
        ("overwrite","상수 q 값:묶음.복사(p,first:성공(2))","'first'"),
        ("checked","호출 값:처리(p.first)\n상수 q 값:묶음.복사(p,first:성공(2))\n호출 값:처리(q.first)\n호출 값:처리(q.second)",""),
        ("zero","상수 i 값:p.id\n호출 값:처리(p.second)\n호출 값:처리(p.first)",""),
        ("zeroCopy","상수 q 값:묶음.복사(p,id:2)\n호출 값:처리(q.first)\n호출 값:처리(q.second)",""),
        ("temporary","상수 i 값:"+init+".id","꺼내지 않은"),
        ("reassign","변수 q 종류:Pair 값:p\n바꾸기 대상:q 값:q\n호출 값:처리(q.first)\n호출 값:처리(q.second)",""),
        ("returned","상수 q 값:가져오기()\n호출 값:처리(q.first)","'q'"),
        ("missing","상수 q 값:묶음.복사(p)\n호출 값:처리(q.first)","'q'")):
        body="1 함수 주함수\n1-1 출력 정수\n"+(make if name not in ("temporary","returned") else "")
        body+="".join(f"1-{i} {x}\n" for i,x in enumerate(steps.splitlines(),3))
        body+="1-100 반환 7\n"+pair+handler
        if name=="returned":body+="4 함수 가져오기\n4-1 출력 Pair\n4-2 반환 "+init+"\n"
        cases[name]=(body,None if detail else 7,detail)
    return cases

def check(w,old):
    rows={}
    for key,(src,want,why) in programs().items():
        path=w/(key+".omni");path.write_bytes(src.encode())
        if why:
            dest=w/"never.obc"
            msgs=[rejected("E_UNHANDLED",t,"build",path,dest) for t in (EXE,FRESH,old,TOOL)]
            assert len(set(msgs))==1 and why in msgs[0] and not dest.exists(),(key,msgs,why)
            rows[key]={"sha256":digest(path),"error":msgs[0].split(path.name)[-1]}
        else:rows[key]=compare(w,old,path,want)
    return rows

def mutants(w,old):
    stage=w/"fault";stage.mkdir()
    for name in FILES:(stage/name).write_bytes((STAGE/name).read_bytes())
    exe=stage/FILES[0];checker=stage/"contracts.obc";dest=w/"never.obc"
    checker.write_bytes((old.parent/"contracts.obc").read_bytes())
    rejected("E_NAME",exe,"build",SAFE,dest)
    legacy=w/"legacy.obc"
    stats=json.loads(ok(TOOL,"build",SAFE,legacy,"--checker",checker,"--stats"))
    assert not stats["recordCalls"] and stats["resultCalls"]
    assert json.loads(ok(TOOL,"run",legacy))==EXPECTED
    rejected("E_UNHANDLED",TOOL,"build",LOSS,dest,"--checker",checker)
    body=(STAGE/"contracts.omni").read_text(encoding="utf8")
    changes=[
        ("drop","635-10-1-1 반환 성공(분리(passed:inside","635-10-1-1 반환 성공(분리(passed:zero","demo"),
        ("retain","635-10-1-1 반환 성공(분리(passed:inside,kept:outside","635-10-1-1 반환 성공(분리(passed:inside,kept:pending","demo"),
        ("invent","635-10-1-1 반환 성공(분리(passed:inside,kept:outside,lost:zero","635-10-1-1 반환 성공(분리(passed:inside,kept:outside,lost:inside","demo"),
        ("peek","635-11-1-1 반환 성공(분리(passed:inside,kept:pending","635-11-1-1 반환 성공(분리(passed:inside,kept:zero","peek"),
        ("silence","635-12-1-1 반환 성공(분리(passed:inside,kept:zero,lost:outside","635-12-1-1 반환 성공(분리(passed:inside,kept:zero,lost:zero","loss"),
        ("erase","635-13-1-1 반환 성공(분리(passed:zero,kept:outside,lost:inside","635-13-1-1 반환 성공(분리(passed:zero,kept:outside,lost:zero","overwrite"),
        ("unknown",'635-10 조건 값:mode="move"','635-10 조건 값:mode="bogus"',"demo"),
        ("mask","634-8 반환 bits.shift_left(low,start)","634-8 반환 성공(low)","clear65"),
        ("abi","633-1 칸 passed","633-1 칸 wrong","demo"),
        ("missing-split","635 함수 결과분리","635 함수 대체","demo"),
        ("missing-range","칸범위","새범위","demo"),
        ("missing-parent","632 함수 남는결과","632 함수 대체","demo")]
    errors={}
    for name,original,broken,key in changes:
        assert body.count(original)==(2 if name=="missing-range" else 1),original
        src=w/(name+"-fault.omni")
        fault=body.replace(original,broken)
        if name=="abi":fault=fault.replace("분리(passed:","분리(wrong:")
        src.write_bytes(fault.encode())
        image=src.with_suffix(".obc")
        ok(FRESH,"build",src,image)
        checker.write_bytes(image.read_bytes())
        sample=w/(key+".omni")
        code="E_NAME" if name.startswith("missing") else "E_BIND_PROFILE"
        rejected(code,exe,"build",sample,dest)
        rejected(code,TOOL,"build",sample,dest,"--checker",checker)
        assert not dest.exists()
        errors[name]=code
    return dict(legacy=stats,faults=errors)

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        old=previous(w)
        checks=matrix(w,old)
        rows=check(w,old)
        print("PASS",checks["valid"]+checks["invalid"],"examples",len(rows),flush=True)
        faults=mutants(w,old)
        data=dict(toolSha256={k:digest(STAGE/k) for k in FILES},fresh=digest(FRESH),seed=digest(EXE),
                  prior=digest(PRIOR),matrix=checks,programs=rows,mutants=faults)
        (OUT/"records.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS",len(faults["faults"]),"bad checkers")
if __name__=="__main__":main()
