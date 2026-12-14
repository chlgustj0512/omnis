"""Exercise the new arithmetic selector in the previous self-contained board kit."""
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from unittest.mock import patch
from pathlib import Path
import sys,json
import package_constants as old
from build_arithmetic import ROOT,BASE,DEST,BIN,combined,digest,execute
from check_arithmetic import SAMPLE,read,wire

ZIP=BASE/"OMNIS_정수연산_Windows-x64.zip"
REPORT=BASE/"kit.json"
HELP=r"""옴니스 시험 보드 · 10-2-2-13 정수 연산이 명령으로 바뀌는 과정

압축을 풀고 PowerShell 7에서 다음을 실행합니다.

.\omnis.exe run 전체주소.obc 주소::정수연산 --arg '"+"' --arg 0
.\omnis.exe run 전체주소.obc 주소::정수연산 --arg '"%"' --arg 0
.\omnis.exe run 전체주소.obc 주소::정수연산 --arg '"<"' --arg 1

첫 인수는 연산 기호입니다. 둘째 인수 0은 부호 있는 수, 1은 부호 없는 수의 비교입니다.
결과를 여섯 칸씩 읽으면 명령 종류, 결과를 넣을 곳, 세부 연산, 왼쪽 값, 오른쪽 값, 추가 정보입니다.
51은 두 칸의 값으로 계산하고 19는 작은 상수를 씁니다.
99는 다음 계산으로 넘어갈 조건을 포함합니다. 실패하면 마지막 칸의 오류를 보고합니다.
오류 3은 보드의 정수 범위 초과, 10은 0으로 나눈 나머지입니다.
일반 옴니스 정수는 이 시험 보드의 범위를 넘어도 정확한 계산을 지원합니다.

"""+old.HELP.split("\n",1)[1]


def check(record=False):
    with patch.multiple(old,BASE=BASE,BIN=BIN,DEST=DEST,combined=combined,ZIP=ZIP,REPORT=REPORT,HELP=HELP):
        result=old.check(record)
    with TemporaryDirectory(dir=ROOT/"tmp") as folder:
        d=Path(folder)
        with ZipFile(ZIP) as z:
            z.extractall(d)
        for row in read(BASE/"arithmetic.json")["rows"]:
            got=execute(d/"omnis.exe","run",d/"전체주소.obc","주소::정수연산",
                        "--arg",wire(row["op"]),"--arg",row["unsigned"])
            assert got=="성공("+str(row["plan"])+")"
    return result


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(check("--record" in sys.argv)["zip"])
