"""Distribute a stand-alone executable and optional reference files. Check them after extraction."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import sys,json
from build_verified import BIN,BASE,DEST,ROOT,digest,execute
from check_frames import read,driver
from startup_verified import SAMPLE

ZIP=BASE/"OMNIS_구성검사_Windows-x64.zip"
GUIDE="""옴니스 10-2-2-17 · Windows x64

압축을 풀고 이 폴더의 PowerShell에서 실행하세요. 파일을 바꾸거나 설치하지 않습니다.

.\\omnis.exe doctor
    실행기에 들어 있는 파일 9개를 확인합니다.
.\\omnis.exe doctor --dir .\\구성
    따로 담은 사본을 읽어 내장된 기준과 비교합니다. 뒤에 --json을 붙이면 지문과 길이도 나옵니다.
.\\omnis.exe run .\\전달예제.omni 순서
    함수 호출과 결과 전달을 실행합니다. 예상 출력은 성공(7)입니다.

구성 폴더는 비교 연습용입니다. 실행기는 이 폴더에서 부품을 불러오지 않습니다.
사본을 변경해도 내장 부품은 그대로입니다. 진단은 배포자의 신원을 확인해 주지 않습니다.
오류가 나면 어느 파일에서 어떤 차이가 있었는지 확인하고, 보관한 정상 원문으로 다시 만드세요.
"""


def check(record=False):
    doc=read(DEST/"doctor.json")
    entries={"omnis.exe":BIN.read_bytes(),SAMPLE.name:SAMPLE.read_bytes(),"먼저읽기.txt":GUIDE.encode("utf-8-sig")}
    for item in doc["items"]:
        name=item["file"]
        entries["구성/"+name]=(DEST/name).read_bytes()
    if record and not ZIP.exists():
        with ZipFile(ZIP,"x") as z:
            for k,v in sorted(entries.items()):
                z.writestr(ZipInfo(k,(2026,12,14,0,0,0)),v,compress_type=ZIP_DEFLATED)
    with ZipFile(ZIP) as z,TemporaryDirectory(dir=ROOT/"tmp",prefix="실습 배포 ") as tmp:
        assert z.testzip() is None and sorted(entries)==sorted(z.namelist())
        assert all(z.read(k)==v for k,v in entries.items())
        folder=Path(tmp)
        z.extractall(folder)
        exe=folder/"omnis.exe"
        assert digest(exe)==digest(BIN)
        assert json.loads(execute(exe,"doctor","--json"))==doc
        assert json.loads(execute(exe,"doctor","--dir",folder/"구성","--json"))==dict(doc,mode="folder")
        answer=execute(exe,"run",folder/SAMPLE.name,"순서")
        assert answer=="성공(7)"
    return dict(archive=digest(ZIP),members=len(entries),answer=answer,binary=digest(BIN))


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    data=check("--record" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(BASE/"kit.json",data)
    assert read(BASE/"kit.json")==data
    print(data)
