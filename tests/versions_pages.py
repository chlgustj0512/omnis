"""Execute the same edits from source, stable-ID package and old/new bytecode."""
import json,sys
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from build_pages import ROOT,BASE,BIN,PARENT,digest,execute
from memory_pages import EXAMPLE,values
from test_file_sites import forms
from check_frames import driver,read

BIG=123456789012345678901234567890
DEMO={"네판":values(50000,3),"큰수":f"[있음(65), 있음(64), 있음({BIG}), 있음(66)]"}
SIZES=(1023,1024,1025,1087,1088,2048,2049,4097,65536,65537)
def program():
    src=EXAMPLE.read_text("utf8")+"""
5 함수 갈래
5-1 입력 길이값 종류:정수
5-2 입력 자리 종류:정수
5-3 출력 목록<선택<정수>>
5-4 상수 원본 값:순번(길이값)
5-5 상수 연장 값:목록.추가(원본,-10)
5-6 대조 값:목록.교체(원본,자리,123456789012345678901234567890)
5-6-1 경우 패턴:있음(고침)
5-6-1-1 상수 왼쪽 값:목록.추가(고침,-11)
5-6-1-2 상수 오른쪽 값:목록.추가(원본,-12)
5-6-1-3 반환 [목록.조회(원본,자리),목록.조회(연장,자리),목록.조회(고침,자리),목록.조회(왼쪽,자리),목록.조회(오른쪽,자리),목록.조회(원본,길이값+1),목록.조회(연장,길이값+1),목록.조회(고침,길이값+1),목록.조회(왼쪽,길이값+1),목록.조회(오른쪽,길이값+1)]
5-6-2 경우 패턴:없음
5-6-2-1 반환 [목록.조회(원본,자리),목록.조회(연장,자리)]

6 함수 낱말들
6-1 출력 글자
6-2 변수 모음값 종류:목록<글자> 값:[]
6-3 반복 방식:정해진횟수 횟수:2051
6-3-1 바꾸기 대상:모음값 값:목록.추가(모음값,글자.합치기(["가","나"]))
6-4 대조 값:목록.교체(모음값,2049,"별")
6-4-1 경우 패턴:있음(수정)
6-4-1-1 반환 글자.합치기([글자.합치기(모음값),글자.합치기(수정)])
6-4-2 경우 패턴:없음
6-4-2-1 반환 ""

7 함수 바이트열
7-1 출력 결과<글자,글자>
7-2 변수 값들 종류:목록<정수> 값:[]
7-3 반복 방식:정해진횟수 횟수:2080
7-3-1 바꾸기 대상:값들 값:목록.추가(값들,65)
7-4 반환 글자.바이트에서(값들)

8 함수 흩어쓰기
8-1 출력 목록<목록<정수>>
8-2 상수 원본 값:순번(4151)
8-3 변수 현재 종류:목록<정수> 값:원본
8-4 변수 위치 종류:정수 값:0
8-5 반복 방식:정해진횟수 횟수:64
8-5-1 바꾸기 대상:위치 값:위치+64
8-5-2 대조 값:목록.교체(현재,위치,-위치)
8-5-2-1 경우 패턴:있음(바뀜)
8-5-2-1-1 바꾸기 대상:현재 값:바뀜
8-5-2-2 경우 패턴:없음
8-5-2-2-1 반환 []
8-6 반환 [원본,현재]
"""
    return src

def wanted(n,i):
    if not 1<=i<=n:
        return "[없음, 있음(-10)]" if i==n+1 else "[없음, 없음]"
    return "["+", ".join("없음" if x is None else f"있음({x})" for x in
                        (i,i,BIG,BIG,i,None,-10,None,-11,-12))+"]"

def check():
    with TemporaryDirectory(dir=ROOT/"tmp") as path:
        home=Path(path)
        src,package,obj=forms(BIN,home,"pages",program())
        prev=home/"before.obc"
        execute(PARENT,"build",package,prev)
        assert prev.read_bytes()==obj.read_bytes()
        runs=0
        cases=[]
        for n in SIZES:
            edges=sorted({0,1,64,65,1024,n-1,n,n+1,*[i for i in (1025,2048,2049,65536) if i<n]})
            cases.extend((n,i) for i in edges)
        records={}
        for tool,file in [(PARENT,obj),(BIN,src),(BIN,package),(BIN,prev)]:
            for name,want in {**DEMO,"바이트열":'성공("'+'A'*2080+'")',
                              "낱말들":'가나'*(2051+2048)+'별가나가나',"흩어쓰기":str([list(range(1,4152)),[i if i%64 else -i for i in range(1,4152)]])}.items():
                answer=execute(tool,"run",file,name)
                assert answer==want,(file,name,answer[:80],want[:80])
                records[name]=sha256(answer.encode()).hexdigest()
                runs+=1
            for n,i in cases:
                if file in (package,src) and i not in (1,n): continue
                out=execute(tool,"run",file,"갈래","--arg",n,"--arg",i)
                assert out==wanted(n,i),(file,n,i,out)
                runs+=1
        for file in (src,package,obj):
            for n,k in [(1024,3),(2049,70),(50000,800),(1025,1050)]:
                assert execute(BIN,"run",file,"판본","--arg",n,"--arg",k)==values(n,k)
                runs+=1
        return dict(binary=digest(BIN),previous=digest(PARENT),source=digest(src),package=digest(package),
                    object=digest(obj),example=digest(EXAMPLE),visits=runs,cases=[list(p) for p in cases],outputs=records)

if __name__=="__main__":
    if not __debug__: raise SystemExit("Assertions required")
    doc=check()
    dest=BASE/"versions.json"
    if "--record" in sys.argv: driver.sealed(dest,doc)
    assert read(dest)==doc
    print("PASS",doc["visits"],len(doc["cases"]))
