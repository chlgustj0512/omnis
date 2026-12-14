"""Distribution gate, including the exact PowerShell sample from the guide."""
from trial_rebind import *
from check_rebind_map import PAGE
from check_measured import REQUEST
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import package_units as prior_kit
import subprocess,shutil
GUIDE=OUT/"먼저읽기.txt"
PDF=ROOT/"output/pdf/OMNIS_사본편집_0.23-dev.pdf"
ARCHIVE=OUT/"OMNIS_사본편집_Windows-x64.zip"
def commands():
    return ["$q = '"+REQUEST+"'",
        "$a = @('--project', '수강료', '--request', $q)",
        "$p = python -I -X utf8 ./omnis_project.py @a | ConvertFrom-Json",
        "$p.differences | Format-Table",
        "python -I -X utf8 ./omnis_project.py @a --expect $p.copyKey --out 변경본",
        "./omnis.exe run 변경본/program.obc 앱::비교 --arg 8"]
def guide():
    lines=commands()
    return ("""25. 검토한 변경을 별도 사본으로 만들기     |    OMNIS_사본편집.html

이 폴더에서 OMNIS_사본편집.html을 열면 인터넷 없이 요청별 비교를 볼 수 있습니다.
첫 페이지에서 모델과 요청 종류를 고르세요. 아래로 내려가면 실제 문장, 검증한
범위, 프로젝트에 등록한 용어와 원래 코드를 볼 수 있습니다.

A. Windows x64에서 압축을 풀고 해당 폴더의 PowerShell 7에서 실행하세요.
이번 25절은 Python 3.11 이상과 옴니스 실행기를 씁니다. AI 모델과 인터넷은 필요 없습니다.
기존 24절의 단위 검사와 계산에는 Python이 필요 없습니다.

먼저 아래 네 줄을 실행합니다. 원본에 쓰지 않고 검토합니다.

    """+"\n    ".join(lines[:4])+"""

5명부터 11명까지 등록비가 5원씩만 늘고, 8명이라면 81원에서 86원이 되는지
확인하세요. 이 범위와 금액에 동의할 때만 같은 창에서 아래 두 줄을 실행하세요.

    """+"\n    ".join(lines[4:])+"""

마지막 줄의 [86, 81]은 정규반과 체험반 순서입니다. 새 계산기는 등록비가 바뀐
정규반과 변경이 금지된 체험반을 모두 포함합니다. 변경본이 이미 있으면 멈춥니다.
프로젝트 또는 요청이 달라졌다면 다시 검토하세요. 원본은 그대로 남습니다.

B. 변경본도 같은 방법으로 다시 열 수 있습니다.
첫째 줄에서 기존 금액을 14원, 새 금액을 16원으로 바꾸고 둘째 줄에서 수강료를
변경본으로 바꾸세요. 저장할 때는 변경본과 다른 새 폴더 이름을 사용하세요.
원본 소스는 program.omni와 모듈별 정규 꾸러미(.ons)입니다. 실습용으로 제공한
모듈의 읽기 예시(.omni)는 새 폴더에 복제하지 않습니다. 새 폴더에는 단위표,
용어표, 연결표와 실행 파일도 있습니다. 기존 폴더에 다른 자료가 있더라도 옮기지 않습니다.

C. 이 명령은 선택 기능입니다. 프로젝트에 terms.json과 각 .ons에 대응하는
.units가 있어야 합니다. 공개 명령은 등록된 용어 한 개와 수량·결과의 단위가
명시된 정수 계산에서 한 자리만 바꿉니다. ask, rejected, unsupported, stale이면
새 사본을 사용하지 마세요. 보류는 편집 성공으로 세지 않습니다.

""").encode()+prior_kit.guide()
def sources():
    result=prior_kit.sources()
    for path in (PDF,GUIDE,PAGE,OUT/"omnis_rebind.py",OUT/"omnis_project.py",EXE):result[path.name]=path
    return result
def make():
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    assert GUIDE.read_bytes()==guide()
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
def inspect(w):
    items=sources()
    assert GUIDE.read_bytes()==guide()
    with ZipFile(ARCHIVE)as z:
        assert len(z.namelist())==len(items)and z.testzip()is None
        assert all(z.read(k)==p.read_bytes()for k,p in items.items())
        home=w/"사본 실습";z.extractall(home)
    lines=commands()
    def invoke(extra):
        cmd="$ErrorActionPreference='Stop'\n"+"\n".join(extra)
        p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",cmd],cwd=home,capture_output=True,timeout=60)
        assert p.returncode==0 and not p.stderr,(p.returncode,p.stderr,p.stdout[:150])
        return p.stdout.decode().strip().splitlines()
    output=invoke(lines)
    assert output[-1]=="[86, 81]",output[-3:]
    receipt=json.loads(output[-2])
    assert receipt["status"]=="saved" and receipt["checkedProbes"]==20 and receipt["checkedUnits"]==10
    assert receipt["files"]==files(home/"변경본")
    second=lines.copy()
    second[0]=second[0].replace("14원으로","16원으로").replace("9원을","14원을")
    second[1]=second[1].replace("수강료","변경본")
    second[4:]=[x.replace("변경본","또다른사본")for x in second[4:]]
    output2=invoke(second)
    follow=json.loads(output2[-2])
    assert follow["before"]==receipt["after"]and output2[-1]=="[88, 81]"
    assert receipt["files"]==files(home/"변경본")
    assert all(digest(home/k)==digest(p)for k,p in items.items())
    return dict(files=len(items),size=ARCHIVE.stat().st_size,archive=digest(ARCHIVE),
                preview=receipt["copyKey"],first=output[-1],second=output2[-1])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    make()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r)
