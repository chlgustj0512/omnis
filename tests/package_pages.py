"""Stand-alone examples with the same OBC and a fresh run of every revision."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import sys,json
from build_pages import BASE,BIN,ROOT,digest,execute
from versions_pages import DEMO
from memory_pages import EXAMPLE,values
from check_frames import driver,read

KIT=BASE/"OMNIS_목록판본_Windows-x64.zip"
GUIDE=r"""옴니스 10-2-2-21 · 목록의 한 자리만 고치기

Windows x64에서 압축을 모두 풀고 이 폴더를 PowerShell에서 엽니다.

.\omnis.exe doctor
.\omnis.exe run 목록판본.omni 네판

숫자 1부터 50,000까지를 담은 목록에서 마지막 값만 세 번 바꿉니다.
원본과 수정한 세 판의 끝을 차례로 읽으면 다음과 같습니다.

[있음(50000), 있음(-1), 있음(-2), 있음(-3)]

.\omnis.exe run 목록판본.omni 큰수

원본의 65번째 값은 65입니다. 수정본의 64~66번째 값은
64, 123456789012345678901234567890, 66입니다.

.\omnis.exe run 목록판본.obc 판본 --arg 50000 --arg 800

원본과 사본 800개를 모두 보관한 다음 각 판의 마지막 값을 보여 줍니다.
첫 값은 50000이고 끝은 -800입니다. 숫자를 더 작게 바꿔도 됩니다.
첫 인수는 양의 정수로 지정하세요. .omni는 원문이고 .obc는 이 원문을 번역한 결과입니다.
위의 예제는 실행 중의 목록을 사용합니다. 종료 후에도 저장되는 편집 이력과는 별개입니다.
"""

def check(record=False):
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="판본 실습 ") as d:
        folder=Path(d)
        obj=folder/"목록판본.obc"
        execute(BIN,"build",EXAMPLE,obj)
        files={p.name:p.read_bytes() for p in (BIN,EXAMPLE,obj)}
        files["먼저읽기.txt"]=GUIDE.encode("utf-8-sig")
        if record and not KIT.exists():
            with ZipFile(KIT,"x") as z:
                for name,data in sorted(files.items()):
                    z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),data,compress_type=ZIP_DEFLATED)
        place=folder/"열기"
        with ZipFile(KIT) as z:
            assert sorted(z.namelist())==sorted(files)
            assert z.testzip() is None and all(z.read(k)==v for k,v in files.items())
            z.extractall(place)
        tool=place/"omnis.exe"
        assert json.loads(execute(tool,"doctor","--json"))["ok"]
        for name in (EXAMPLE.name,obj.name):
            for key,want in DEMO.items():
                assert execute(tool,"run",place/name,key)==want
            assert execute(tool,"run",place/name,"판본","--arg",50000,"--arg",800)==values(50000,800)
        return dict(archive=digest(KIT),binary=digest(tool),example=digest(EXAMPLE),object=digest(obj),runs=6)

if __name__=="__main__":
    if not __debug__: raise SystemExit("Assertions required")
    data=check("--record" in sys.argv)
    p=BASE/"kit.json"
    if "--record" in sys.argv: driver.sealed(p,data)
    assert read(p)==data
    print("PASS",data)
