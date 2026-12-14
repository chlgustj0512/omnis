"""Generate record presence, replacement and explicit absence cases.
The oracle is authored in Python from data rather than the Omnis checker."""
import json
from itertools import product
from pathlib import Path
from random import Random
import tempfile
from test_build_fills import OUT,ROOT,FILES,STAGE,TOOL,EXE,FRESH,ok,rejected,digest,previous,packed,check

def presence(work,old):
    rng=Random(7041)
    report=[]
    for n in range(4):
        for mask in product((False,True),repeat=n):
            tag="schema"+str(len(report))
            fields="".join(f"2-{i} field k{i} type:"+("option<integer>" if opt else "integer")+"\n"
                           for i,opt in enumerate(mask,1))
            body="1 function main\n1-1 output list<integer>\n"
            seq=[];wanted=[]
            for k in range(6):
                pairs=[];changes=[]
                for i,isopt in enumerate(mask,1):
                    name="k"+str(i)
                    before=10*k+i
                    after=100+before
                    if isopt:
                        first=k//2
                        if first==0: before=-1
                        elif first==1:
                            pairs.append(name+":none")
                            before=-1
                        else: pairs.append(f"{name}:some({before})")
                        if k%3==0: after=before
                        elif k%3==1:
                            changes.append(name+":none")
                            after=-1
                        else: changes.append(f"{name}:some({after})")
                    else:
                        pairs.append(f"{name}:{before}")
                        if k%2: changes.append(f"{name}:{after}")
                        else: after=before
                    for record in ("a","b"):
                        value=f"{record}{k}.{name}"
                        seq.append("readOption("+value+")" if isopt else value)
                    wanted.extend((before,after))
                rng.shuffle(pairs);rng.shuffle(changes)
                body+=f"1-{2*k+2} const a{k} value:Box("+",".join(pairs)+")\n"
                body+=f"1-{2*k+3} const b{k} value:record.copy(a{k}"+("," if changes else "")+",".join(changes)+")\n"
            body+="1-14 return ["+",".join(seq or ["0"])+"]\n2 record Box\n"+fields
            body+="""3 함수 readOption
3-1 입력 항목 종류:선택<정수>
3-2 출력 정수
3-3 대조 값:항목
3-3-1 경우 패턴:있음(내용)
3-3-1-1 반환 내용
3-3-2 경우 패턴:없음
3-3-2-1 반환 -1
"""
            source=packed(work,tag,body)
            row=check(work,old,source,wanted or [0])
            assert row["stats"]["fillPlans"]==2 and row["stats"]["fillReuses"]==10
            assert row["stats"]["requiredVisits"]==6*mask.count(False)
            report.append({"optional":mask,"comparisons":len(wanted),"obc":row["obc"],"package":row["sha256"]})
    return report

def boundaries(work,old):
    text="""1 함수 주함수
1-1 출력 목록<선택<관측<정수>>>
1-2 상수 처음 값:표()
1-3 상수 재검 값:묶음.복사(처음,평가:있음(미확인("조사중")))
1-4 상수 유지 값:묶음.복사(재검)
1-5 상수 확인값 값:묶음.복사(유지,평가:있음(확인(0)))
1-6 상수 지움 값:묶음.복사(확인값,평가:없음)
1-7 반환 [처음.평가, 재검.평가, 유지.평가, 확인값.평가, 지움.평가]
2 묶음 표
2-1 칸 평가 종류:선택<관측<정수>>
"""
    src=packed(work,"states",text)
    image=work/"states.obc";ok(TOOL,"build",src,image)
    value=ok(TOOL,"run",image).decode().strip()
    assert value==ok(EXE,"run",src).decode().strip()
    assert value=='[없음, 있음(미확인("조사중")), 있음(미확인("조사중")), 있음(확인(0)), 없음]',value
    errors={}
    for k,ty in [("observed","관측<정수>"),("result","결과<정수,글자>"),("list","목록<정수>")]:
        file=work/(k+".omni")
        file.write_bytes(("1 함수 주함수\n1-1 출력 표\n1-2 반환 표()\n2 묶음 표\n2-1 칸 평가 종류:"+ty+"\n").encode())
        err=[rejected("E_ARGUMENT",exe,"build",file,work/"fail.obc") for exe in (old,TOOL,FRESH,EXE)]
        assert len(set(err))==1 and "필수 칸" in err[0],err
        errors[k]="E_ARGUMENT"
    optional=work/"optional.omni"
    signature="1 함수 주함수\n1-1 출력 선택<정수>\n1-2 반환 전달()\n2 함수 전달\n2-1 입력 x 종류:선택<정수>\n2-2 출력 선택<정수>\n2-3 반환 x\n"
    optional.write_bytes(signature.encode())
    messages=[rejected("E_ARGUMENT",exe,"build",optional,work/"fail.obc") for exe in (old,TOOL,FRESH,EXE)]
    assert len(set(messages))==1 and "인자 1개" in messages[0]
    optional.write_bytes(signature.replace("전달()","전달(없음)").encode())
    explicit=work/"explicit.obc"
    ok(TOOL,"build",optional,explicit)
    assert ok(TOOL,"run",explicit).decode().strip()==ok(EXE,"run",optional).decode().strip()=="없음"
    return {"visible":value,"required":errors,"optionalInput":{"omitted":"E_ARGUMENT","supplied":"없음"}}

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        work=Path(folder);old=previous(work)
        cases=presence(work,old)
        data={"toolSha256":{n:digest(STAGE/n) for n in FILES},"cases":cases,"states":boundaries(work,old)}
        (OUT/"states.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS",len(cases),sum(x["comparisons"] for x in cases),data["states"])
if __name__=="__main__": main()
