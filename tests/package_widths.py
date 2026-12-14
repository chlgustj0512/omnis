"""A self-contained fixed-width exercise, built and checked from the extracted ZIP."""
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import sys
from build_widths import ROOT,BASE,BIN,DEST,combined,digest,execute
from check_widths import read,driver,SAMPLE

ZIP=BASE/"OMNIS_고정폭_Windows-x64.zip"
REPORT=BASE/"kit.json"
EXAMPLE=ROOT/"examples/numbers/한칸.omni"
HELP=r"""옴니스 · 시험 보드 10-2-2-14 · 255에 1을 더하면

압축을 풀고 PowerShell 7에서 실행할 예제입니다. 외부 서비스와 모델을 사용하지 않습니다.
한칸.omni에서 같은 수를 일반 정수와 8비트 세 가지 방식으로 계산합니다.

.\omnis.exe run 한칸.omni 주함수
.\omnis.exe run 한칸.omni 순환예제
.\omnis.exe run 한칸.omni 포화예제
.\omnis.exe run 한칸.omni 일반예제

순서대로 범위 오류, 0, 255, 256이 나옵니다.
보드의 기계어로도 같은 예제를 실행할 수 있습니다. 출력은 새 파일명을 지정합니다.

.\omnis.exe build 한칸.omni 포화.bin --rv64 포화예제
.\omnis.exe run-rv64 포화.bin

아래 두 명령은 계산할 때 쓰는 기계어의 구성 순서를 여섯 숫자씩 보여 줍니다.
첫째 줄은 덧셈, 부호 없음, 윗자리까지 계산입니다. 마지막 인수 1은 아랫자리만 계산합니다.
둘째 줄은 너비 8, 부호 없음, 범위 검사입니다. 마지막 인수 0은 순환, 2는 포화,
3은 윗자리의 최상위 비트도 양수의 일부인 무부호 곱셈 포화입니다.

.\omnis.exe run 전체주소.obc 주소::두칸산술 --arg '"+"' --arg 1 --arg 0
.\omnis.exe run 전체주소.obc 주소::폭맞춤 --arg 8 --arg 1 --arg 1
"""


def check(record=False):
    if record and not (BASE/"omnis.exe").exists():
        (BASE/"omnis.exe").write_bytes(BIN.read_bytes())
    assert digest(BASE/"omnis.exe")==digest(BIN)
    parts={"omnis.exe":BIN.read_bytes(),"먼저읽기.txt":HELP.encode("utf-8-sig"),SAMPLE.name:SAMPLE.read_bytes(),
           EXAMPLE.name:EXAMPLE.read_bytes(),"전체주소.omni":combined(),"전체주소.obc":(DEST/"relocation.obc").read_bytes()}
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        temp=Path(d)
        path=temp/"폭 검사"
        archive=ZIP
        if record and not ZIP.exists():
            archive=temp/ZIP.name
            with ZipFile(archive,"x") as z:
                for name,data in sorted(parts.items()):
                    z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),data,compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as z:
            assert z.testzip() is None and sorted(z.namelist())==sorted(parts)
            assert all(z.read(n)==v for n,v in parts.items())
            z.extractall(path)
        exe=path/"omnis.exe"
        source=path/EXAMPLE.name
        verify={}
        for name,want in zip(("주함수","순환예제","포화예제","일반예제"),('실패("E_RANGE")','0','255','256')):
            raw=path/(name+".bin")
            execute(exe,"build",source,raw,"--rv64",name)
            assert execute(exe,"run",source,name)==execute(exe,"run-rv64",raw)==want
            verify[name]=dict(result=want,raw=digest(raw))
        assert execute(exe,"go",path/SAMPLE.name)=="140"
        execute(exe,"build",path/"전체주소.omni",path/"다시.obc")
        assert digest(path/"다시.obc")==digest(path/"전체주소.obc")
        def rule(name,*args):
            return execute(exe,"run",path/"전체주소.obc","주소::"+name,*[x for arg in args for x in ("--arg",arg)])
        pair=rule("두칸산술",'"+"',1,0)
        narrowed=rule("폭맞춤",8,1,1)
        assert pair=="성공([51, 7, 0, 5, 6, 0, 51, 12, 3, 7, 5, 0, 51, 10, 0, 0, 12, 0])"
        assert narrowed.endswith("35, 0, 3, 2, 12, 0])")
        if archive!=ZIP:
            with ZIP.open("xb") as out:
                out.write(archive.read_bytes())
    result=dict(zip=digest(ZIP),binary=digest(BIN),answers=verify,first=pair,second=narrowed)
    if record:
        driver.sealed(REPORT,result)
    assert result==read(REPORT)
    return result


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(check("--record" in sys.argv)["zip"])
