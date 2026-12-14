"""Portable runner and examples. Validate the extracted files using an empty PATH."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import sys
from build_current import ROOT,BASE,BIN,DEST,INPUT,digest,execute
from check_current import EXAMPLE,ENTRIES,driver,read,SAMPLE,verify_case

ZIP=BASE/"OMNIS_정수변환_Windows-x64.zip"
REPORT=BASE/"kit.json"
HELP=r"""옴니스 · 같은 비트열을 읽는 두 가지 방법

Windows x64용 실습판입니다. 원문에서 실행기를 만드는 일은 별도의 원문 빌드 묶음에서 확인할 수 있습니다.
여기서는 압축을 풀고 PowerShell 7로 두 명령을 실행합니다.

.\omnis.exe run 넘나들기.omni 음수
.\omnis.exe run 넘나들기.omni 양수

11111111을 부호 있는 8비트로 읽으면 -1이고, 부호 없이 읽으면 255입니다.
숫자 255를 부호 있는 8비트로 바꿀 때와 비트를 그대로 다시 읽을 때의 동작은 다릅니다.

.\omnis.exe run 넘나들기.omni 검사실패
.\omnis.exe run 넘나들기.omni 경계밖

검사실패는 무부호 64비트 최댓값을 부호 있는 8비트로 바꿔 보므로 실패("E_RANGE")가 나옵니다.
경계밖은 일반 실행기로 9223372036854775808이 나옵니다.
아래 명령은 시험 보드의 일반 정수 한도를 직접 확인합니다. 두 번째 명령에서 E_RV_RANGE가 나오는 것이 정상입니다.
파일을 다시 만들 때는 새 파일명을 사용합니다.

.\omnis.exe build 넘나들기.omni 경계.bin --rv64 경계밖
.\omnis.exe run-rv64 경계.bin
.\omnis.exe verify-rv64 경계.bin 넘나들기.omni 경계밖

마지막 명령은 어느 함수의 어느 줄에서 멈췄는지도 확인합니다.
"""


def check(record=False):
    assert digest(BASE/"omnis.exe")==digest(BIN)
    parts={"omnis.exe":BIN.read_bytes(),"먼저읽기.txt":HELP.encode("utf-8-sig"),
           EXAMPLE.name:EXAMPLE.read_bytes(),"전체주소.omni":(DEST/"전체주소.omni").read_bytes(),
           "전체주소.obc":(DEST/"relocation.obc").read_bytes()}
    with TemporaryDirectory(dir=ROOT/"tmp") as temp:
        w=Path(temp)
        archive=w/ZIP.name if record and not ZIP.exists() else ZIP
        if archive!=ZIP:
            with ZipFile(archive,"x") as z:
                for name,b in sorted(parts.items()):
                    z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),b,compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as z:
            assert z.testzip() is None and sorted(z.namelist())==sorted(parts)
            assert all(z.read(k)==v for k,v in parts.items())
            z.extractall(w)
        tool=w/"omnis.exe"
        execute(tool,"build",w/"전체주소.omni",w/"다시.obc")
        assert digest(w/"다시.obc")==digest(w/"전체주소.obc")
        answers=[]
        for name,want,refuse in ENTRIES:
            src=w/EXAMPLE.name
            raw=w/(name+".bin")
            assert execute(tool,"run",src,name)==want
            execute(tool,"build",src,raw,"--rv64",name)
            if refuse:
                execute(tool,"run-rv64",raw,fail="E_RV_RANGE")
                execute(tool,"verify-rv64",raw,src,name,fail="E_RV_RANGE")
            else:
                assert execute(tool,"run-rv64",raw)==want
            answers.append(dict(entry=name,ordinary=want,board="E_RV_RANGE" if refuse else want,
                                checks=1,file=digest(src),image=digest(raw)))
        if archive!=ZIP:
            with ZIP.open("xb") as out:
                out.write(archive.read_bytes())
    data=dict(zip=digest(ZIP),binary=digest(BIN),answers=answers)
    if record:
        driver.sealed(REPORT,data)
    assert data==read(REPORT)
    return data


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    print(check("--record" in sys.argv)["zip"])
