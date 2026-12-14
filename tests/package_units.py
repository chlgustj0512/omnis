"""Rebuild and exercise the standalone Windows kit from an extracted archive."""
from check_measured import *
from regress_units import copy_same
import package_segments as previous
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED

LESSON=OUT/"단위실습"
GUIDE=OUT/"먼저읽기.txt"
PDF=ROOT/"output/pdf/OMNIS_단위검사_0.23-dev.pdf"
ARCHIVE=OUT/"OMNIS_단위검사_Windows-x64.zip"
def steps():
    return ["./omnis.exe units 단위실습/program.ons --check 단위실습/program.units --out 새계산.obc",
            "./omnis.exe run 새계산.obc 정산::주문액 --arg 3",
            "./omnis.exe run 새계산.obc 정산::합산 --arg 2 --arg 3",
            "./omnis.exe run 새계산.obc 운동::속력 --arg 2 --arg 3"]
def interactive():
    return ["$a = @('--source','수강료/program.omni','--lock','수강료/omnis.lock')",
            "$a += @('--library','수강료/unit1.ons','--library','수강료/unit2.ons')",
            "python -I -X utf8 ./omnis_measured.py @a --policy 수강료/terms.json --request '"+REQUEST+"'"]
def guide():
    return ("""24. 숫자가 같아도 단위는 다릅니다    |    OMNIS_단위검사_0.23-dev.pdf

A. 압축을 푼 폴더의 PowerShell에서 아래 네 줄을 한 번씩 실행하세요.
첫 줄은 단위를 확인한 뒤 새 파일을 만듭니다. 이미 같은 이름의 파일이 있으면
덮어쓰지 않습니다. 이 경우 다른 이름을 정해 네 줄에 같은 이름을 넣으세요.

    """+"\n    ".join(steps())+"""

두 번째 명령은 66원 + 66원/상자 × 3상자 = 264원입니다.
세 번째는 주문 두 건의 합 462원입니다. 마지막은 속력 2/3으로 정확한 분수입니다.
앞의 계산과 단위 검사에는 Python, AI 모델, 인터넷이 필요 없습니다.

단위실습/program.omni에서 계산식을 보고 program.units에서 단위를 확인하세요.
숫자 왼쪽의 긴 글자는 옴니스가 고정하는 문장 식별자입니다. ?는 실행 전에
단위를 하나로 정할 수 있을 때만 허용합니다. 1은 별도 단위가 없는 수입니다.
첫 명령의 powers가 {"원":1,"상자":-1}이면 상자당 원입니다. 순서는 무관합니다.

직접 확인하려면 단위실습/program.units를 복사해 단가 자리($.R.L)의 ?를 원으로
바꿔 보세요. 첫 명령에 복사한 표와 새 출력 이름을 사용하면 E_UNIT_MISMATCH로
멈춥니다. 빈 표를 만들려면 다음을 실행하세요.

    ./omnis.exe units 단위실습/program.ons --template 빈표.units

B. 선택 실습입니다. Python 3.11 이상에서 아래 세 줄로 수강료 검토를 실행합니다.
용어표에 등록비는 한 번 받는 돈으로 명시돼 있습니다. 프로젝트 파일은 변경하지 않습니다.

    """+"\n    ".join(interactive())+"""

status가 review이면 differences를 확인하세요. 5명부터 11명까지 5원씩만 늘어납니다.
등록비를 수강단가로 바꾸면 8명일 때 40원이 늘어납니다. 체험반은 보호 중입니다.
terms.json이 없거나 파일이 바뀌면 검토가 중단됩니다. saved는 항상 false입니다.
23절은 용어표를 쓰지 않는 기존 검토 방법입니다. 두 결과를 구별하세요.

""").encode()+previous.guide()
def prepare():
    OUT.mkdir(exist_ok=True)
    copy_same(EXE,OUT/"omnis.exe")
    copy_same(SOURCE,OUT/SOURCE.name)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        w=Path(d)
        project(PREV/"수강료",w/BOOK.name)
        lesson(w/LESSON.name)
        for folder in (BOOK,LESSON):
            for path in (w/folder.name).iterdir():copy_same(path,folder/path.name)
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    assert GUIDE.read_bytes()==guide()
def sources():
    items=previous.sources()
    for p in (OUT/"omnis.exe",GUIDE,OUT/SOURCE.name,PDF):items[p.name]=p
    for folder in (BOOK,LESSON):
        for p in folder.iterdir():
            assert p.is_file()
            items[folder.name+"/"+p.name]=p
    return items
def make():
    prepare()
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
def inspect(w):
    items=sources()
    with ZipFile(ARCHIVE)as z:
        assert len(z.namelist())==len(items) and z.testzip()is None
        assert all(z.read(k)==path.read_bytes()for k,path in items.items())
        root=w/"옴니스 실습";z.extractall(root)
    def pwsh(commands):
        script="$ErrorActionPreference='Stop'\n"+"\n".join(commands)+"\nif ($LASTEXITCODE) {throw 'failed'}"
        result=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",script],cwd=root,capture_output=True,timeout=60)
        assert result.returncode==0 and not result.stderr,(result.stderr,result.stdout[-200:])
        return result.stdout.decode().splitlines()
    rows=pwsh([*steps(),"./omnis.exe units 단위실습/program.ons --template 빈표.units"])
    assert rows[1:]==["264","462","2/3"]
    assert json.loads(rows[0])["inferred"]==7
    assert digest(root/"빈표.units")==digest(LESSON/"blank.units")
    result=json.loads(pwsh(interactive())[-1])
    sample=json.loads((OUT/"contract-review.json").read_bytes())
    assert result["status"]=="review"and result["reviewHash"]==sample["controls"]["reviewHash"]and not result["saved"]
    assert all(t["difference"]==5 for t in result["differences"])and len(result["probes"])==20
    legacy=previous.exercise(root)
    assert all(digest(root/k)==digest(path)for k,path in items.items())
    return dict(files=len(items),size=ARCHIVE.stat().st_size,archive=digest(ARCHIVE),native=rows[1:],preview=result["reviewHash"],legacy=legacy)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    prepare()
    if "--prepare"not in sys.argv:
        make()
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
        save("package",r)
        print("PASS",r["files"],r["size"])
