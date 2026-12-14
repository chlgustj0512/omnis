"""The same text payload must not mask a different variant in a nested record."""
from check_probes import ROOT,Path,EXE,lit,catalog,edit,probe,proposal,run,tempfile,sys

body="""1 함수 분류 모듈:표 범위:공개
1-1 입력 번호 종류:정수
1-2 출력 결과<관측<선택<정수>>,글자>
1-3 조건 값:번호>=4
1-3-1 참일때
1-3-1-1 반환 성공(미확인("아직"))
1-3-2 거짓일때
1-3-2-1 반환 실패("아직")"""
src="""1 묶음 내역 모듈:사용 범위:공개
1-1 칸 관찰값 종류:결과<관측<선택<정수>>,글자>
1-2 칸 보존 종류:글자
2 함수 관찰 모듈:사용 범위:공개
2-1 입력 숫자 종류:정수
2-2 출력 내역
2-3 반환 내역(관찰값:자료::분류(번호:숫자),보존:"아직")
3 함수 결과물 모듈:사용 범위:공개
3-1 입력 숫자 종류:정수
3-2 출력 결과<관측<선택<정수>>,글자>
3-3 반환 자료::분류(번호:숫자)
4 함수 신호 모듈:사용 범위:공개
4-1 출력 비트열<3>
4-2 반환 0b101"""

def check(w):
    args=lit.build_one(w/"observations",body,src)
    ctx=catalog(args)
    ops=edit(ctx,1,4,5,1)
    tests=probe("사용::관찰",4,rule="keep")+probe("사용::결과물",4,rule='실패("아직")')+probe("사용::결과물",5,rule="keep")+probe("사용::신호",rule="keep")
    doc=proposal(args,ops,tests)
    assert doc["probes"][3]["before"]==doc["probes"][3]["after"]=="0b101"
    assert [v["sameState"]for v in doc["probes"]]==[False,False,True,True]
    assert [v["pass"]for v in doc["probes"]]==[False,True,True,True] and not doc["checksPassed"]
    run("save-literals",*args,*ops,*tests,"--expect",doc["ticket"],"--out",w/"result",fail="E_PROBE")
    assert not (w/"result").exists()

def test_tags():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as folder:check(Path(folder))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    test_tags()
    print("PASS nested same-payload transition, exact failure, preserved observation and bits")
