"""Build a lesson with the public Omnis record types from a locked module."""
from trial_segments import *
from check_segments import DEMO,UNFAMILIAR
from source_fixture import pin
import package_behavior as prior
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import shutil,subprocess

GUIDE=OUT/"먼저읽기.txt"
BOOK=OUT/"수강료"
LESSON=OUT/"구간실습"
PAGE=OUT/"OMNIS_세구간편집.html"
ARCHIVE=OUT/"OMNIS_세구간편집_Windows-x64.zip"

def steps():
    return ["./omnis.exe run 구간실습/실습.obc 실습::비교 --arg 8",
            "./omnis.exe run 구간실습/실습.obc 실습::비교 --arg 12",
            "./omnis.exe run 구간실습/실습.obc 실습::선택하기 --arg 0 --arg 5",
            "./omnis.exe run 구간실습/실습.obc 실습::선택하기 --arg 5 --arg 0",
            "./omnis.exe run 구간실습/실습.obc 실습::선택하기 --arg 3 --arg 2"]
def interactive():
    return ["$a = @('--source','수강료/program.omni','--lock','수강료/omnis.lock')",
            "$a += @('--library','수강료/unit1.ons','--library','수강료/unit2.ons')",
            "python -I -X utf8 ./omnis_intervals.py @a --request '"+DEMO["request"]+"'"]

def guide():
    return ("""23. 구간별 수강료와 계산식 검사    |   OMNIS_세구간편집.html

A. 압축을 푼 폴더에서 PowerShell로 실행합니다. 인터넷, Python, AI 모델 없이
옴니스만으로 동작합니다. 첫 두 명령에서 인원수를 바꿔 볼 수 있습니다.

    """+"\n    ".join(steps())+"""

처음 두 줄은 원래 요금, 단가를 5원 올린 요금, 기본료를 5원 올린 요금 순서입니다.
8명은 성공([81, 121, 86]), 12명은 성공([79, 79, 79])입니다.
5명부터 11명까지는 한 명에 9원씩, 기본료 9원입니다. 두 금액이 같아도 변화는 다릅니다.
선택하기의 첫 수는 단가 차이, 다음 수는 기본료 차이입니다.
결과 [2]는 기본료를 올리는 둘째 식, [1]은 단가를 올리는 첫째 식입니다.
[]는 두 후보 중에서 이 조건을 충족하는 식이 없다는 뜻입니다.

구간실습 폴더에는 실습.omni, 연결된 기준.ons와 잠금, 기준.omni가 들어 있습니다.
기준.omni는 구간대조.omni의 각 노드에 고정 식별자를 붙인 원본입니다.
실습은 옴니스의 공개 자료형과 함수를 가져옵니다. 다시 빌드하려면 빈 경로에 씁니다.

    ./omnis.exe build 구간실습/실습.omni 새실습.obc --lock 구간실습/omnis.lock --library 구간실습/기준.ons

B. 선택 사항입니다. 자연어 요청에서 위치까지 찾아 제안하려면 Python 3.11 이상에서
다음 명령을 실행합니다. 원본과 사본 모두 저장하지 않습니다.

    """+"\n    ".join(interactive())+"""

status가 review이면 interpretation에서 용도와 금액을 먼저 확인하세요.
low는 수량의 시작값을 포함하고 high는 끝값을 포함하지 않습니다. 범위 끝의 null은
해당 방향에 수량 제한이 없다는 JSON 표현입니다. 옴니스의 값 상태와는 별개입니다.
effect는 계산 방식, differences는 인원별 요금 차이입니다.
실험 후 추가한 보호 규칙은 ‘한 번’과 ‘수량에 곱함’이 충돌할 때 멈춥니다.
omnis_segments.py는 실험용입니다. 공개 사용은 omnis_intervals.py로 합니다.
probes는 전후 실행 결과입니다. ask는 질문, unsupported는 적용할 수 없는 조건,
stale은 판본 변경입니다. 숫자만 일치해도 사람의 의도까지 보장하지 않습니다.

기본 설정은 로컬 규칙만 사용합니다. 금액의 뜻을 모를 때만 모델과 검토하려면
--local-model qwen2.5-coder:7b 또는 --local-model llama3.1:8b를 지정합니다.
별도로 설치한 로컬 모델에 요청과 사용처, 필요 시 앱 원문과 식이 전달됩니다.
--stdio는 같은 선택을 직접 입력합니다. 첫 명령의 요청을 다음과 같이 바꿔 보세요.

    python -I -X utf8 ./omnis_intervals.py @a --request '"""+UNFAMILIAR+"""' --stdio

한 번 더하는 등록비를 선택하려면 {"tool":"fixed"}를 입력합니다.
판단하기 어렵다면 {"tool":"ask"}로 멈춥니다. 이 예제와 아래 22절의 두 구간 예제는
서로 다른 프로젝트입니다. 제안 검토와 파일 저장은 별도 단계입니다.

""").encode()+prior.guide()
def lesson(w):
    w.mkdir(exist_ok=True)
    def ensure(name,content):
        f=w/name
        if not f.exists():f.write_bytes(content)
        assert f.read_bytes()==content
        return f
    text=(OUT/"구간대조.omni").read_text("utf8").strip()
    p=ensure("기준.omni",pin(text,"segment-demo",1,True).encode())
    src=ensure("실습.omni",(ROOT/"src/tools/구간실습.omni").read_bytes())
    pkg=w/"기준.ons";lock=w/"omnis.lock";out=w/"실습.obc"
    if not pkg.exists():prev.checked(EXE,"pack",pkg,p)
    if not lock.exists():prev.checked(EXE,"lock",lock,pkg,"구간","검사")
    if not out.exists():prev.checked(EXE,"build",src,out,"--lock",lock,"--library",pkg)
    return files(w)

def samples():
    data=[]
    for x in range(17):
        actual=prev.checked(EXE,"run",LESSON/"실습.obc","실습::비교","--arg",str(x)).stdout.decode().strip()
        v=expected(DEMO,DEMO["values"],x)[0]
        row=[v,v+5*x,v+5]if 5<=x<12 else [v]*3
        assert actual==f"성공({row})",actual
        data.append(row)
    return data
def prepare():
    lesson(LESSON)
    if not BOOK.exists():materialize(BOOK,DEMO)
    save("demo",dict(rows=samples(),lesson=files(LESSON),book=files(BOOK)))
def sources():
    result=prior.sources()
    result.update({p.name:p for p in (EXE,GUIDE,PAGE,OUT/"segments.obc",OUT/"구간대조.omni",
        *(OUT/k for k in ("omnis_review.py","omnis_literals.py","omnis_behavior.py","omnis_segments.py","omnis_intervals.py")))})
    for folder in (LESSON,BOOK):
        for p in folder.iterdir():
            assert p.is_file()
            result[folder.name+"/"+p.name]=p
    return result
def make():
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    assert GUIDE.read_bytes()==guide()
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)

def exercise(root):
    def pwsh(lines):
        script="$ErrorActionPreference='Stop'\n"+"\n".join(lines)+"\nif ($LASTEXITCODE) {throw 'example failed'}"
        result=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",script],cwd=root,capture_output=True,timeout=60)
        assert result.returncode==0 and not result.stderr,(result.stderr,result.stdout[-300:])
        return result.stdout.decode().splitlines()
    rows=pwsh(steps())
    assert rows==["성공([81, 121, 86])","성공([79, 79, 79])","[2]","[1]","[]"]
    build,=[l.strip()for l in guide().decode().split("22. 단가")[0].splitlines()if l.strip().startswith("./omnis.exe build")]
    pwsh([build])
    assert digest(root/"새실습.obc")==digest(LESSON/"실습.obc")
    direct=json.loads(pwsh(interactive())[-1])
    assert direct["status"]=="review"and not direct["saved"]and len(direct["probes"])==20
    cmd=interactive()[:2]+["""'{"tool":"fixed"}' | """+interactive()[-1].replace(DEMO["request"],UNFAMILIAR)+" --stdio"]
    assisted=json.loads(pwsh(cmd)[-1])
    assert assisted["route"]=="model"and direct["route"]=="rules"
    assert assisted==dict(direct,route="model")
    assert all(x["difference"]==5 for x in direct["differences"])and direct["differences"]
    deny=json.loads(pwsh([*cmd[:2],cmd[2].replace('"fixed"','"unit"')])[-1])
    assert not deny["saved"]and deny["status"]=="ask"and deny["reason"]=="E_QUANTITY"
    return dict(native=rows,ticket=direct["ticket"],entries=len(direct["probes"]))

def inspect(w):
    items=sources()
    with ZipFile(ARCHIVE)as z:
        assert len(z.namelist())==len(items)and z.testzip()is None
        assert all(z.read(k)==p.read_bytes()for k,p in items.items())
        root=w/"구간 확인";z.extractall(root)
    result=exercise(root)
    assert all(digest(root/k)==digest(p)for k,p in items.items())
    assert lesson(w/"재빌드")==files(LESSON)
    return dict(example=result,archive=digest(ARCHIVE),files=len(items),size=ARCHIVE.stat().st_size)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    prepare()
    if "--demo"not in sys.argv:
        make()
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
        save("package",r)
        print("PASS",r["files"],r["size"])
