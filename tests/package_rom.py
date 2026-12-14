"""Check that the board files in the end-user kit are reproducible from all three examples."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from tempfile import TemporaryDirectory
import sys,json
from build_rom import BASE,BIN,ROOT,digest,execute
from sums_rom import SENSOR,CONTACT,SAMPLES as OLD,machine,raw_image,read,driver
from strings_rom import EXAMPLE,SAMPLES as NEW
SAMPLES=OLD+NEW

ZIP=BASE/"OMNIS_글자읽기_Windows-x64.zip"
GUIDE="""옴니스 10-2-2-19 · 한글과 기호의 바이트 읽기

Windows x64에서 압축을 모두 풀고 이 폴더의 PowerShell에서 실행합니다.
보드 폴더에는 아래 프로그램 열여덟 개를 기계어로 번역한 파일이 들어 있습니다.

.\\omnis.exe doctor
.\\omnis.exe run 글자예제.omni 전체길이
.\\omnis.exe run-rv64 보드\\한글시작.elf
.\\omnis.exe verify-rv64 보드\\끝너머.elf 글자예제.omni 끝너머
.\\omnis.exe map-rv64 글자예제.omni 마지막

“A가🪐”는 화면에서 세 글자이고 UTF-8로 저장하면 8바이트입니다.
0부터 센 1번 자리는 가의 첫 바이트로 234입니다. 8번 자리는 없어서 없음이 나옵니다.
마지막 예제에서 text의 references는 2, unique는 1입니다. 두 곳에서 같은 내용을 읽습니다.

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
    results=read(BASE/"state-cases.json")["samples"]+read(BASE/"strings.json")["sample"]
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="보드 실습 ") as tmp:
        w=Path(tmp)
        if record and not ZIP.exists():
            entries={EXAMPLE.name:EXAMPLE.read_bytes(),SENSOR.name:SENSOR.read_bytes(),CONTACT.name:CONTACT.read_bytes(),"먼저읽기.txt":GUIDE.encode("utf-8-sig"),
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
            assert z.testzip() is None and len(z.namelist())==23
            z.extractall(kit)
        tool=kit/"omnis.exe"
        assert digest(tool)==digest(BIN)
        assert (kit/"먼저읽기.txt").read_text("utf-8-sig")==GUIDE
        assert json.loads(execute(tool,"doctor","--json"))["ok"]
        for (src,name,want),row in zip(SAMPLES,results,strict=True):
            assert digest(kit/src.name)==digest(src)==row["source"]
            image=kit/"보드"/(name+".elf")
            assert digest(image)==row["image"]
            assert machine(raw_image(image.read_bytes()))["result"]==want
            assert execute(tool,"verify-rv64",image,kit/src.name,name)==want
    return dict(archive=digest(ZIP),binary=digest(BIN),members=23,results=results)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    data=check("--record" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(BASE/"kit.json",data)
    assert read(BASE/"kit.json")==data
    print(data["archive"],len(data["results"]))
