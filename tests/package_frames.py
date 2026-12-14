"""A self-contained call-frame exercise, built and checked from the extracted ZIP."""
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import sys
from build_frames import ROOT,BASE,BIN,DEST,combined,digest,execute
from check_frames import read,driver,SAMPLE

ZIP=BASE/"OMNIS_함수호출_Windows-x64.zip"
REPORT=BASE/"kit.json"
from check_frames import EXAMPLE,ENTRIES
HELP=r"""옴니스 · 시험 보드 10-2-2-15 · 성공한 0과 계산 실패

압축을 푼 폴더에서 PowerShell 7로 실행하는 예제입니다.
입력 두 개를 이름으로 구분합니다. 뒤에 적은 first가 첫째 값입니다.

.\omnis.exe run 전달예제.omni main
.\omnis.exe run 전달예제.omni 순서
.\omnis.exe run 전달예제.omni 입력실패
.\omnis.exe run 전달예제.omni 계산실패

0에서 0을 빼면 성공(0), 9에서 2를 빼면 성공(7)입니다.
부호 없는 8비트에 -1을 담거나 1에서 2를 빼면 범위 오류 E_RANGE가 납니다.
아래 명령으로 같은 예제를 보드용 기계어로 실행합니다. 새 파일명을 씁니다.

.\omnis.exe build 전달예제.omni 전달.bin --rv64 순서
.\omnis.exe run-rv64 전달.bin

호출을 받을 때의 임시 공간과 보낼 때의 순서를 정하는 규칙도 옴니스로 실행할 수 있습니다.

.\omnis.exe run 전체주소.obc 주소::함수틀 --arg 2 --arg 0 --arg 4 --arg 0 --arg 1 --arg '[0,1]'
.\omnis.exe run 전체주소.obc 주소::호출순서 --arg 2 --arg 0 --arg 1 --arg '[9,0]'
"""


def check(record=False):
    if record and not (BASE/"omnis.exe").exists():
        (BASE/"omnis.exe").write_bytes(BIN.read_bytes())
    assert digest(BASE/"omnis.exe")==digest(BIN)
    parts={"omnis.exe":BIN.read_bytes(),"먼저읽기.txt":HELP.encode("utf-8-sig"),SAMPLE.name:SAMPLE.read_bytes(),
           EXAMPLE.name:EXAMPLE.read_bytes(),"전체주소.omni":combined(),"전체주소.obc":(DEST/"relocation.obc").read_bytes()}
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        temp=Path(d)
        path=temp/"호출 검사"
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
        for name,want in ENTRIES.items():
            raw=path/(name+".bin")
            execute(exe,"build",source,raw,"--rv64",name)
            assert execute(exe,"run",source,name)==execute(exe,"run-rv64",raw)==want
            verify[name]=dict(result=want,raw=digest(raw))
        assert execute(exe,"go",path/SAMPLE.name)=="140"
        execute(exe,"build",path/"전체주소.omni",path/"다시.obc")
        assert digest(path/"다시.obc")==digest(path/"전체주소.obc")
        def rule(name,*args):
            return execute(exe,"run",path/"전체주소.obc","주소::"+name,*[x for arg in args for x in ("--arg",arg)])
        pair=rule("함수틀",2,0,4,0,1,"[0,1]")
        narrowed=rule("호출순서",2,0,1,"[9,0]")
        assert pair=="성공([3, 7, 112, 10, 12, 1, 10, 0, 0, 2, 11, 9, 21])"
        assert narrowed=="성공([0, 10, 12, 0, 0, 0, 11, 21, 1, 10, 0])"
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
