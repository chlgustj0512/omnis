"""Verify an extracted board kit, including its own Omnis address implementation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import json, sys
from build_constants import ROOT,BASE,BIN,DEST,digest,combined,execute
from check_constants import SAMPLE,driver,read

ZIP=BASE/"OMNIS_상수명령_Windows-x64.zip"
REPORT=BASE/"kit.json"
HELP=r"""옴니스 시험 보드 · 10-2-2-12 정수 한 개를 만드는 명령 확인하기

압축을 푼 뒤 PowerShell 7에서 다음 명령을 한 줄씩 실행합니다.
Windows x64판이며 대상 프로세서의 동작을 소프트웨어로 모사하는 시험 보드입니다.

.\omnis.exe go 연속득점.omni
.\omnis.exe build 연속득점.omni 점수.elf --rv64
.\omnis.exe verify-rv64 점수.elf 연속득점.omni
.\omnis.exe run-rv64 점수.elf --stats

결과는 140입니다. 같은 경로에 이미 점수.elf가 있다면 새 이름을 사용하세요.

$결과 = .\omnis.exe profile-rv64 점수.elf 연속득점.omni | ConvertFrom-Json
$결과.ranges | Sort-Object instructions -Descending | Select-Object -First 8 | Format-Table kind,function,origin,instructions

허용된 보드에서 실제로 처리한 명령 수는 426개입니다. 동작 시간과는 다른 값입니다.
statement는 원문에 연결한 구간, frame은 함수 준비, startup은 시작 준비입니다.
arithmetic은 수를 정확히 계산하는 공통 구간입니다. 사용하지 않은 곳은 0개로 표시합니다.
원문에서 다시 만든 기계어가 파일과 다르면 실행 전 멈춥니다.

.\omnis.exe inspect-rv64 점수.elf

entry는 첫 명령의 보드 주소 65536입니다. offset은 파일에서 명령이 시작되는 위치 4096입니다.
flags 값 5는 읽기와 실행 허용을 의미합니다. fileBytes와 memoryBytes는 같은 크기입니다.
머리 형식 검사 뒤에는 원문과 일치하는지 verify-rv64로 확인하세요.

주소 계산기를 옴니스 원문에서 다시 만들고 독립 실행할 수도 있습니다.

.\omnis.exe build 전체주소.omni 새주소.obc
.\omnis.exe run 새주소.obc 주소::연결표 --arg 64 --arg '[0,40,0,1,4,16,2,8,20,3,12,32]'

.\omnis.exe run 새주소.obc 주소::상수명령 --arg 4194305

4194305를 만드는 명령은 [0,1,1,11,1,11,0,1]입니다. 두 숫자씩 읽습니다.
[0,1]은 1을 더합니다. [1,11]은 이진수의 자리를 11칸 옮겨 2048을 곱합니다.
0에서 시작해 1, 2048, 4194304, 4194305가 됩니다.
0부터 18446744073709551615까지의 정수를 직접 입력할 수 있습니다.
옴니스 실행기의 일반 정수 범위는 이 보드 부품의 범위와 별개입니다.

.\omnis.exe run 새주소.obc 주소::실행머리 --arg 256 --arg '[65536,4096]'

실행머리는 명령 256바이트에 해당하는 앞 120바이트를 만듭니다.
연결표 입력은 전체 크기와 여러 연결입니다. 연결 한 개는 종류, 출발 위치, 도착 위치 순서입니다.
종류 0은 무조건 이동, 1은 같음, 2는 다름, 3은 이상입니다.
결과 [0, 0, 1, 5, -40, 12, 12, 20]의 앞 네 개는 조건 부호이고 뒤 네 개는 이동 거리입니다.
"""


def check(record=False):
    if record and not (BASE/"omnis.exe").exists():
        (BASE/"omnis.exe").write_bytes(BIN.read_bytes())
    assert digest(BASE/"omnis.exe")==digest(BIN)
    parts={"omnis.exe":BIN.read_bytes(),"먼저읽기.txt":HELP.encode("utf-8-sig"),
           SAMPLE.name:SAMPLE.read_bytes(),"전체주소.omni":combined(),"전체주소.obc":(DEST/"relocation.obc").read_bytes()}
    if record and not ZIP.exists():
        with ZipFile(ZIP,"x") as z:
            for name,data in sorted(parts.items()):
                z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),data,compress_type=ZIP_DEFLATED)
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        path=Path(d)/"옴니스 명령 분포"
        with ZipFile(ZIP) as z:
            assert z.testzip() is None and sorted(z.namelist())==sorted(parts)
            assert all(z.read(n)==v for n,v in parts.items())
            z.extractall(path)
        binary=path/"omnis.exe"
        src=path/SAMPLE.name
        image=path/"점수.elf"
        assert execute(binary,"go",src)=="140"
        execute(binary,"build",src,image,"--rv64")
        assert execute(binary,"verify-rv64",image,src)=="140"
        assert digest(image)==read(BASE/"branches.json")["cases"][0]["sha"]
        stats=json.loads(execute(binary,"run-rv64",image,"--stats"))
        assert stats["value"]=="140"
        explanation=json.loads(execute(binary,"explain-rv64",src))
        head=[item for item in explanation["instructions"] if item["form"]=="B"]
        assert head and head==read(BASE/"branches.json")["cases"][0]["branches"][:len(head)]
        copy=path/"새주소.obc"
        execute(binary,"build",path/"전체주소.omni",copy)
        assert digest(copy)==digest(path/"전체주소.obc")
        profile=json.loads(execute(binary,"profile-rv64",image,src))
        assert profile==read(BASE/"profiles.json")["examples"][0]["report"]
        h=json.loads(execute(binary,"inspect-rv64",image))
        assert h==read(BASE/"images.json")["modes"][0]["header"]
        for row in read(BASE/"constants.json")["examples"]:
            assert execute(binary,"run",copy,"주소::상수명령","--arg",row["value"])=="성공("+str(row["plan"])+")"
        for number in ["-1","18446744073709551616"]:
            assert execute(binary,"run",copy,"주소::상수명령","--arg",number)=='실패("E_RV_CONSTANT")'
        vals=execute(binary,"run",copy,"주소::실행머리","--arg",h["fileBytes"],"--arg","[65536,4096]")
        assert vals=="성공("+str(list(image.read_bytes()[:120]))+")"
        vals=execute(binary,"run",copy,"주소::연결표","--arg",64,"--arg","[0,40,0,1,4,16,2,8,20,3,12,32]")
        assert vals=="성공([0, 0, 1, 5, -40, 12, 12, 20])"
    result=dict(binary=digest(BIN),zip=digest(ZIP),stats=stats,ranges=len(profile["ranges"]),header=h,first=head[0],files=sorted(parts))
    if record:
        driver.sealed(REPORT,result)
    assert result==read(REPORT)
    return result


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(check("--record" in sys.argv))
