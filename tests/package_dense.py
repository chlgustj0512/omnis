"""A stand-alone kit with executable examples and the real maximum-size source."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import sys,json
from build_dense import BASE,BIN,ROOT,digest,execute
from lists_dense import DEMO
from large_dense import EXAMPLE,length_program,HUGE
from check_frames import driver,read
from sums_rom import machine,raw_image

KIT=BASE/"OMNIS_큰목록_Windows-x64.zip"
GUIDE=r"""옴니스 10-2-2-20 · 정수 목록과 큰 글자

Windows x64에서 압축을 모두 푼 다음 이 폴더를 PowerShell에서 엽니다.

.\omnis.exe doctor
.\omnis.exe run 목록예제.omni 두갈래
.\omnis.exe run 목록예제.omni 바꾸기확인
.\omnis.exe run 목록예제.omni 마지막

‘두갈래’는 300개를 담은 목록의 두 사본에 서로 다른 수를 추가합니다.
원래 목록의 301번째는 없음, 왼쪽은 있음(-2147483648),
오른쪽은 있음(123456789012345678901234567890)입니다.
‘바꾸기확인’에서는 원본의 1이 유지되고 사본의 같은 자리만 2147483648로 바뀝니다.
‘마지막’은 정수 50,000개 중 맨 끝 값인 있음(50000)을 보여 줍니다.

.\omnis.exe run-rv64 한도.elf
.\omnis.exe run 한도.obc
.\omnis.exe verify-rv64 한도.elf 한도.omni

모두 982856이 나옵니다. 첫 명령은 시험 보드 파일을 실행하고,
둘째는 중간 코드를 실행합니다. 셋째는 원문을 다시 번역해 보드 파일의 명령과 글자를 확인합니다.
한도.omni의 세 번째 줄에는 영문 b가 982,856개 있습니다.
이 예제는 글자와 길이 정보 8바이트를 합쳐 보드의 읽기 전용 글자 영역을 모두 채웁니다.
글자 하나의 크기와 원문 파일 전체 크기는 다릅니다. 실제 반도체에서 측정한 결과는 없습니다.
"""


def check(record=False):
    edge=read(BASE/"large.json")["edges"][2]
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="큰 목록 검산 ") as tmp:
        home=Path(tmp)
        if record and not KIT.exists():
            source=home/"한도.omni"
            source.write_bytes(length_program(HUGE))
            for ext,flags in [(".elf",["--rv64"]),(".obc",[])]:
                execute(BIN,"build",source,source.with_suffix(ext),*flags)
            files={p.name:p.read_bytes() for p in [BIN,EXAMPLE,source,source.with_suffix(".elf"),source.with_suffix(".obc")]}
            files["먼저읽기.txt"]=GUIDE.encode("utf-8-sig")
            assert digest(source.with_suffix(".elf"))==edge["after"]
            assert digest(source.with_suffix(".obc"))==edge["object"]
            with ZipFile(KIT,"x") as z:
                for name,data in sorted(files.items()):
                    z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),data,compress_type=ZIP_DEFLATED)
        place=home/"열기"
        with ZipFile(KIT) as z:
            assert sorted(z.namelist())==sorted(["omnis.exe","목록예제.omni","한도.omni","한도.elf","한도.obc","먼저읽기.txt"])
            assert z.testzip() is None
            z.extractall(place)
        tool=place/"omnis.exe"
        assert digest(tool)==digest(BIN) and digest(place/EXAMPLE.name)==digest(EXAMPLE)
        assert (place/"먼저읽기.txt").read_text("utf-8-sig")==GUIDE
        assert json.loads(execute(tool,"doctor","--json"))["ok"]
        for key,want in DEMO:
            assert execute(tool,"run",place/EXAMPLE.name,key)==want
        file=place/"한도.elf"
        assert digest(file)==edge["after"]
        assert digest(place/"한도.omni")==edge["source"]
        assert digest(place/"한도.obc")==edge["object"]
        assert execute(tool,"run",place/"한도.obc")==execute(tool,"run-rv64",file)==str(HUGE)
        assert machine(raw_image(file.read_bytes()))["result"]==str(HUGE)
        assert execute(tool,"verify-rv64",file,place/"한도.omni")==str(HUGE)
        return dict(archive=digest(KIT),members={p.name:digest(p) for p in sorted(place.iterdir())},examples=len(DEMO))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=check("--record" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(BASE/"kit.json",data)
    assert read(BASE/"kit.json")==data
    print(data["archive"])
