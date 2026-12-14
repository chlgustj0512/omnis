"""Compare ordinary and compact integer lists against independent mathematical results."""
from build_dense import ROOT,BIN,PARENT,BASE,digest,execute
from check_frames import driver,read
from large_dense import EXAMPLE
from test_file_sites import forms
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import sys,json
BIG=123456789012345678901234567890
DEMO=[("두갈래",f"[없음, 있음(-2147483648), 있음({BIG})]"),("마지막","있음(50000)"),
      ("바꾸기확인","[있음(1), 있음(2147483648)]")]

def program():
    parts=[EXAMPLE.read_text("utf8")]
    expected=dict(DEMO)
    for i,n in enumerate((0,1,255,256,257,258,511,512,513,1024,1025,4097),5):
        key=f"seq{i}"
        parts.append(f"{i} 함수 {key}\n{i}-1 출력 목록<정수>\n{i}-2 반환 순번({n})\n")
        expected[key]=str(list(range(1,n+1)))
    for i,n in enumerate((-BIG,-2147483649,-2147483648,-1,0,2147483647,2147483648,BIG),17):
        key=f"test{i}"
        parts.append(f"""{i} 함수 {key}
{i}-1 출력 목록<선택<정수>>
{i}-2 상수 a 값:순번(257)
{i}-3 상수 b 값:목록.추가(a,{n})
{i}-4 상수 c 값:목록.추가(a,999)
{i}-5 대조 값:목록.교체(b,257,{n})
{i}-5-1 경우 패턴:있음(t)
{i}-5-1-1 반환 [목록.조회(a,258),목록.조회(b,257),목록.조회(b,258),목록.조회(c,258),목록.조회(t,257),목록.조회(t,258)]
{i}-5-2 경우 패턴:없음
{i}-5-2-1 반환 []
""")
        expected[key]=f"[없음, 있음(257), 있음({n}), 있음(999), 있음({n}), 있음({n})]"
    parts.append("""25 함수 합산
25-1 출력 정수
25-2 변수 합 종류:정수 값:0
25-3 반복 방식:각각 모음:순번(4097) 이름:값
25-3-1 바꾸기 대상:합 값:합+값
25-4 반환 합

26 함수 대조하기
26-1 출력 판정
26-2 상수 a 값:순번(512)
26-3 상수 b 값:순번(513)
26-4 반환 목록.추가(a,513)=b 그리고 목록.추가(a,514)!=b 그리고 a!=b

27 함수 보존
27-1 출력 목록<선택<정수>>
27-2 상수 원본 값:순번(300)
27-3 변수 현재 종류:목록<정수> 값:원본
27-4 반복 방식:정해진횟수 횟수:10000
27-4-1 바꾸기 대상:현재 값:목록.추가(원본,목록.길이(현재))
27-5 반환 [목록.조회(원본,301),목록.조회(현재,301),목록.조회(원본,300)]

28 함수 끝교체
28-1 출력 선택<목록<정수>>
28-2 반환 목록.교체(순번(513),514,123)

29 함수 글자복구
29-1 출력 결과<글자,글자>
29-2 변수 모음값 종류:목록<정수> 값:[]
29-3 반복 방식:정해진횟수 횟수:1024
29-3-1 바꾸기 대상:모음값 값:목록.추가(모음값,65)
29-4 반환 글자.바이트에서(모음값)

30 함수 찾아보기
30-1 입력 위치 종류:정수
30-2 출력 선택<정수>
30-3 반환 목록.조회(seq16(),위치)
""")
    expected.update(합산=str(4097*4098//2),대조하기="참",보존="[없음, 있음(301), 있음(300)]",
                    끝교체="없음",글자복구='성공("'+'A'*1024+'")')
    return "\n".join(parts),expected


def check():
    with TemporaryDirectory(dir=ROOT/"tmp") as path:
        home=Path(path)
        source,expected=program()
        src,package,obc=forms(BIN,home,"integer",source)
        old=home/"old.obc"
        execute(PARENT,"build",package,old)
        assert old.read_bytes()==obc.read_bytes()
        values=[]
        for name,want in expected.items():
            for tool in (PARENT,BIN):
                reply=execute(tool,"run",obc,name)
                assert reply==want,(name,want[:75],reply[:75])
            values.append(dict(name=name,result=sha256(want.encode()).hexdigest()))
        for item in (src,package,obc):
            for name in ("두갈래","바꾸기확인","합산","보존","글자복구","대조하기"):
                assert execute(BIN,"run",item,name)==expected[name],(item,name)
            entire=json.loads(execute(BIN,"run",item,"seq16"))
            assert entire==list(range(1,4098))
            for i in (1,256,257,4097):
                response=execute(BIN,"run",item,"찾아보기","--arg",i)
                assert response==f"있음({entire[i-1]})"
        for name,expected in DEMO:
            assert execute(BIN,"run",EXAMPLE,name)==expected
        return dict(binary=digest(BIN),previous=digest(PARENT),source=digest(src),package=digest(package),
                    object=digest(obc),checks=values,memberReads=12,paths=18,sample=digest(EXAMPLE))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=check()
    path=BASE/"list-cases.json"
    if "--record" in sys.argv:
        driver.sealed(path,data)
    assert data==read(path)
    print("PASS",len(data["checks"]),data["paths"],data["memberReads"])
