"""Check that the board files in the end-user kit are reproducible from its two examples."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from tempfile import TemporaryDirectory
import sys,json
from build_states import BASE,BIN,ROOT,digest,execute
from sums_states import SENSOR,CONTACT,SAMPLES,machine,read,driver

ZIP=BASE/"OMNIS_네가지상태_Windows-x64.zip"
GUIDE="""옴니스 10-2-2-18 · 시험 보드에서 0과 없음 구분하기

Windows x64에서 압축을 모두 풀고 이 폴더의 PowerShell에서 실행합니다.
보드 폴더에는 아래 프로그램 열두 개를 기계어로 번역한 파일이 들어 있습니다.

.\\omnis.exe doctor
.\\omnis.exe run 센서.omni 영점
.\\omnis.exe run-rv64 보드\\영점.elf
.\\omnis.exe verify-rv64 보드\\영점.elf 센서.omni 영점

마지막 명령은 원문을 다시 번역해서 기계어와도 대조합니다.
‘영점’을 ‘빈칸’, ‘대기중’, ‘끊김’으로 바꾸면 차이를 볼 수 있습니다.
‘영점안내’, ‘빈칸안내’, ‘대기안내’, ‘실패안내’는 상태별로 다른 문구를 표시합니다.

.\\omnis.exe run 연락처.omni 등록예제
.\\omnis.exe run-rv64 보드\\미확인예제.elf
.\\omnis.exe build 센서.omni 새결과.elf --rv64 대기중
.\\omnis.exe run-rv64 새결과.elf

기존 출력 파일을 덮어쓰지 않습니다. 새 이름을 지정하세요.
이 파일은 옴니스의 OM-RV1 시험 보드용입니다. 실물 보드에서 검증하지 않았습니다.
"""


def check(record=False):
    results=read(BASE/"state-cases.json")["samples"]
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="보드 실습 ") as tmp:
        w=Path(tmp)
        if record and not ZIP.exists():
            entries={SENSOR.name:SENSOR.read_bytes(),CONTACT.name:CONTACT.read_bytes(),"먼저읽기.txt":GUIDE.encode("utf-8-sig"),
                     "omnis.exe":BIN.read_bytes()}
            for src,name,want in SAMPLES:
                out=w/(name+".elf")
                execute(BIN,"build",src,out,"--rv64",name)
                entries["보드/"+out.name]=out.read_bytes()
            with ZipFile(ZIP,"x") as z:
                for k,v in sorted(entries.items()):
                    z.writestr(ZipInfo(k,(2026,12,14,0,0,0)),v,compress_type=ZIP_DEFLATED)
        kit=w/"검산"
        with ZipFile(ZIP) as z:
            assert z.testzip() is None and len(z.namelist())==16
            z.extractall(kit)
        tool=kit/"omnis.exe"
        assert digest(tool)==digest(BIN)
        assert (kit/"먼저읽기.txt").read_text("utf-8-sig")==GUIDE
        assert json.loads(execute(tool,"doctor","--json"))["ok"]
        for (src,name,want),row in zip(SAMPLES,results,strict=True):
            assert digest(kit/src.name)==digest(src)==row["source"]
            image=kit/"보드"/(name+".elf")
            assert digest(image)==row["image"]
            assert machine(image.read_bytes()[4096:])["result"]==want
            assert execute(tool,"verify-rv64",image,kit/src.name,name)==want
    return dict(archive=digest(ZIP),binary=digest(BIN),members=16,results=results)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    data=check("--record" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(BASE/"kit.json",data)
    assert read(BASE/"kit.json")==data
    print(data["archive"],len(data["results"]))
