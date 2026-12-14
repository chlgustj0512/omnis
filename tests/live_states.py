"""Exercise all branches within one image and reuse the same frame for each outcome."""
from tempfile import TemporaryDirectory
from pathlib import Path
import sys
from build_states import ROOT,BASE,BIN,digest,execute
from sums_states import read,driver,run_case,SENSOR

PICK="""
12 함수 가져오기
12-1 입력 번호 종류:정수
12-2 출력 결과<관측<선택<정수>>,글자>
12-3 조건 값:번호=1
12-3-1 참일때
12-3-1-1 반환 영점()
12-3-2 거짓일때
12-4 조건 값:번호=2
12-4-1 참일때
12-4-1-1 반환 빈칸()
12-4-2 거짓일때
12-5 조건 값:번호=3
12-5-1 참일때
12-5-1-1 반환 대기중()
12-5-2 거짓일때
12-6 반환 끊김()

13 함수 분류
13-1 입력 번호 종류:정수
13-2 출력 정수
13-3 대조 값:가져오기(번호)
13-3-1 경우 패턴:성공(확인(있음(값)))
13-3-1-1 반환 1+값
13-3-2 경우 패턴:성공(확인(없음))
13-3-2-1 반환 2
13-3-3 경우 패턴:성공(미확인(원인))
13-3-3-1 조건 값:원인="응답 대기"
13-3-3-1-1 참일때
13-3-3-1-1-1 반환 3
13-3-3-1-2 거짓일때
13-3-3-1-2-1 반환 99
13-3-4 경우 패턴:실패(코드)
13-3-4-1 조건 값:코드="연결 끊김"
13-3-4-1-1 참일때
13-3-4-1-1-1 반환 4
13-3-4-1-2 거짓일때
13-3-4-1-2-1 반환 98

14 함수 주함수
14-1 출력 정수
14-2 변수 순서 종류:정수 값:0
14-3 변수 번호 종류:정수 값:1
14-4 반복 방식:정해진횟수 횟수:4
14-4-1 바꾸기 대상:순서 값:순서*10+분류(번호)
14-4-2 바꾸기 대상:번호 값:번호+1
14-5 반환 순서
"""

INDEX="""1 function main
1-1 output integer
1-2 return atpos(-1)*1000+atpos(0)*100+atpos(1)*10+atpos(2)
2 function atpos
2-1 input pos type:integer
2-2 output integer
2-3 const data value:array<signed<8>,2>.of(signed<8>.of(0),signed<8>.of(-7))
2-4 대조 값:array.at(data,pos)
2-4-1 경우 패턴:없음
2-4-1-1 반환 9
2-4-2 경우 패턴:있음(x)
2-4-2-1 반환 -integer.widen(x)
"""
REASON="""1 function main
1-1 output text
1-2 대조 값:unsigned<8>.checked(-1)
1-2-1 경우 패턴:성공(x)
1-2-1-1 반환 "오류"
1-2-2 경우 패턴:실패(reason)
1-2-2-1 반환 reason
"""
def check():
    results=[]
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        for n,(src,entry,expected) in enumerate([(SENSOR.read_text("utf8")+PICK,"주함수","1234"),
                                                 (INDEX,"main","9079"),(REASON,"main","E_RANGE")]):
            w=Path(d)/str(n)
            w.mkdir()
            file=w/"동작.omni"
            file.write_bytes(src.encode())
            results.append(run_case(w,file,entry,expected))
    return results


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    result=check()
    path=BASE/"live.json"
    if "--record" in sys.argv:
        driver.sealed(path,result)
    assert read(path)==result
    print([r["result"] for r in result])
