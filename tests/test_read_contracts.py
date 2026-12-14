"""Paired trace checks in expressions not covered by the three-light UI."""
import json
from pathlib import Path
import tempfile
from test_build_names import OUT,ROOT,STAGE,FILES,TOOL,FRESH,EXE,ok,packed,pin,fixed_id,digest,revision,rejected

# Each hole stands for one local read. Every fixture is authored independently
# as source, including an unused fallback value. No model writes the source.
HEAD="""1 함수 주함수
1-1 출력 {}
1-2 상수 원래 종류:정수 값:4
1-3 상수 선택값 종류:정수 값:6
"""
WORKER="""2 함수 작업자
2-1 입력 n 종류:정수
2-2 출력 결과<정수,글자>
2-3 반환 성공(n)
"""
CASES={
    "state":("정수","1-6-1",1,"""1-4 변수 합 종류:정수 값:0
1-5 상수 횟수 값:3
1-6 반복 방식:정해진횟수 횟수:횟수
1-6-1 바꾸기 대상:합 값:합 + (_ * 원래)
1-7 반환 합
""","72","84"),
    "module":("정수","1-4",1,"""1-4 반환 요금::더하기(a:원래, b:(_ * 2))
2 함수 더하기 모듈:요금 범위:공개
2-1 입력 a 종류:정수
2-2 입력 b 종류:정수
2-3 출력 정수
2-4 반환 a + b
""","16","18"),
    "failure":("결과<정수,정수>","1-4",0,"1-4 반환 실패(_ + 원래)\n","실패(10)","실패(11)"),
    "nested":("관측<선택<정수>>","1-4",0,"1-4 반환 확인(있음(_))\n","확인(있음(6))","확인(있음(7))"),
    "task":("결과<결과<정수,작업사유<글자>>,작업.시작실패>","1-4",0,
            "1-4 상수 표 값:전파(작업.시작(작업자(n:_)))\n1-5 반환 성공(작업.기다림(표))\n"+WORKER,
            "성공(성공(6))","성공(성공(7))"),
    "record":("정수","1-4",1,"""1-4 상수 r 값:좌표(x:원래,y:_)
1-5 반환 r.y
2 묶음 좌표
2-1 칸 x 종류:정수
2-2 칸 y 종류:정수
""","6","7"),
}
def exercise(work,label,spec):
    result={}
    typ,site,index,body,now,next_value=spec
    def authored(val): return HEAD.format(typ)+body.replace("_",val)
    def key(path): return fixed_id(label+"/0/"+path)
    base=packed(work,label,authored("원래"))
    stamp=digest(base)
    old,new,stmt=map(key,("1-2","1-3",site))
    rev=revision(base)
    def refs(f):
        return [r["target"]["id"] for r in json.loads(ok(TOOL,"read-refs",f,stmt))["reads"]]
    original=refs(base)
    assert original[index]==old
    for mode,target,pretty in (("ref",new,"선택값"),("int","6","6")):
        file=work/(label+"-"+mode+".ons")
        cmd="replace-ref" if mode=="ref" else "replace-read-int"
        new_rev=ok(TOOL,cmd,base,rev,file,stmt,str(index),old,target).decode().strip()
        verify=[TOOL,"verify-read",base,rev,file,stmt,str(index),old]
        assert json.loads(ok(*verify,mode,target))=={"verified":mode,"revision":new_rev}
        rejected("E_EDIT_MISMATCH",*verify,*(("ref",new) if mode=="int" else ("int","6")))
        expected=original[:index]+([new] if mode=="ref" else [])+original[index+1:]
        assert refs(file)==expected
        draft=work/(label+mode+".omni"); draft.write_bytes(pin(authored(pretty),label,0,True).encode())
        control=draft.with_suffix(".ons")
        ok(FRESH,"pack",control,draft)
        assert control.read_bytes()==file.read_bytes()
        later=work/(label+"-"+mode+"-later.ons")
        ok(TOOL,"patch",file,new_rev,later,new,"value","7")
        records=[]
        for test,answer in [(file,now),(later,next_value if mode=="ref" else now)]:
            image=test.with_suffix(".obc")
            ok(TOOL,"build",test,image)
            ok(TOOL,"check",image)
            result_text=ok(TOOL,"run",image).decode().strip()
            assert result_text==ok(EXE,"run",test).decode().strip()==answer,(label,result_text,answer)
            records.append({"package":digest(test),"obc":digest(image),"value":result_text})
        result[mode]=records
    assert digest(base)==stamp
    return result
def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        cases={}
        for name,spec in CASES.items():
            cases[name]=exercise(Path(d),name,spec)
            print("PASS",name,flush=True)
        (OUT/"contexts.json").write_text(json.dumps({"toolSha256":{n:digest(STAGE/n) for n in FILES},
                "cases":cases},ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
