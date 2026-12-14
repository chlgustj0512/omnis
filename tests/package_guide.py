"""Package and exercise the independent public preview with the latest executable."""
import ast
import json
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import os
import subprocess
import sys
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import trial_guide as t
from test_reach import dev
from trial_guide import ROOT, SRC, OUT, NAMES, ENGINE, f, prior, literal, digest, read, seal

ZIP=OUT/"OMNIS_편집미리보기_Windows-x64.zip"
DATA=OUT/"kit.json"
TOOL=SRC.parent
HELP="""옴니스 편집 미리보기 · 2-3-1-118
Windows x64와 Python 3.11 이상을 대상으로 만들었습니다. 개발 PC 시험은 Python 3.14입니다.
압축을 먼저 풀어 주세요. 모든 파일을 한 폴더에 유지합니다.

1. 고정 동작으로 먼저 보기

미리보기.cmd를 열면 예제에서 동부 금액만 9원에서 12원으로 변경할 위치를 보여 줍니다.
예제는 실제 모델을 부르지 않으며 파일을 저장하지 않습니다.
터미널에서 직접 보려면 해당 폴더에서 다음 명령을 실행합니다.

python -I -B -X utf8 review.py --demo

2. 직접 만든 요청으로 시험하기

별도 설치한 로컬 Ollama에 qwen2.5-coder:7b가 준비되어 있어야 합니다.
아래 명령은 요청과 프로젝트에서 조회한 내용만 127.0.0.1의 11434번 포트로 보냅니다.
그 서비스의 설정을 신뢰하는 경우에만 사용하세요. 모델을 자동으로 내려받지 않습니다.
아래 명령은 PowerShell에서 한 줄로 실행합니다.

python -I -B -X utf8 review.py --local --method repeat --source 예제/program.omni --lock 예제/omnis.lock --library 예제/unit1.ons --library 예제/unit2.ons --request "동부만 한 개당 9원을 12원으로 올려 줘."

focus는 사용처로 후보를 좁힙니다. repeat는 같은 목록을 다시 볼 때 다음 동작도 알려 줍니다.
name은 정확히 한 위치를 뜻하는 전체 함수 이름도 짧은 표지와 함께 받습니다.
각 방식은 별도 선택입니다. 숫자나 사용처를 잘못 제안할 수 있으니 내용을 확인하세요.
가져온 두 꾸러미, 구별되는 두 사용처, 정수 한 곳을 위한 실험입니다.
여러 문장, 여러 프로젝트를 동시에 바꾸거나 임의의 동작을 검증하는 기능은 없습니다.

3. 사본을 명시적으로 만들 때

대화형 터미널에서 위 명령 끝에 --copy-to 새사본 을 추가하면 저장 전에 위치와 영향을 보여 줍니다.
저장할 때만 사본저장을 입력합니다. 기존 폴더는 사용할 수 없습니다. 원본 파일은 유지합니다.
모델에는 승인 권한이 없습니다. --stdio 모드는 메시지·도구 연결 전용으로 저장을 허용하지 않습니다.
사본은 갱신한 꾸러미와 연결표, 앱 원문 및 빌드 결과입니다. 꾸러미 제작 원문은 수정하지 않습니다.
코드가 빌드되어도 의도와 일치하는지는 따로 검토해야 합니다.

4. 옴니스 자체 이름 판별기

아래 명령은 Python이나 모델 없이 실행합니다. 같은 이름이 두 번 나오면 거절합니다.
PowerShell 7의 인자 전달 방식으로 작성했습니다.

.\\omnis.exe run names.obc 이름표::해석 --arg '"v"' --arg '"v"' --arg '["봄::단가"]' --arg '["s1"]' --arg '[true]' --arg '"봄::단가"'
"""


def files_in(p):
    return {x.relative_to(p).as_posix():digest(x) for x in p.rglob("*") if x.is_file()}


def payload(folder):
    # Only the two standalone graph walkers are needed, with no project or
    # publishing adapters. Keep exactly their existing, verified bodies.
    original=Path(f.flow.client.__file__).read_text("utf8")
    funcs=[ast.get_source_segment(original,node) for node in ast.parse(original).body
           if isinstance(node,ast.FunctionDef) and node.name in ("edges","callers")]
    assert len(funcs)==2
    flow="from collections import defaultdict\n\n"+"\n\n".join(funcs)+"\n"
    p=folder/"example"
    f.build(p,dict(dev(),roles=["동부접수","서부접수"]))
    parts={f"예제/{x.name}":x.read_bytes() for x in p.iterdir() if x.is_file()}
    for path in [ENGINE,NAMES,prior.IMAGE,prior.SOURCE,SRC/"이름표.omni",SRC/"review.py",
                 SRC/"assist.py",TOOL/"usage_focus.py",TOOL/"reach_view.py",
                 Path(literal.ui.__file__),Path(literal.ui.base.__file__)]:
        parts[path.name]=path.read_bytes()
    parts.update({"안내.txt":HELP.encode("utf-8-sig"),"public_calls.py":flow.encode(),
                  "미리보기.cmd":b'@echo off\r\ncd /d "%~dp0" || exit /b 1\r\npython -I -B -X utf8 review.py --demo\r\npause\r\n'})
    return parts


def verify(record=False):
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        folder=Path(d)
        p=folder/"한글 경로"
        parts=payload(folder)
        if record and not ZIP.exists():
            with ZipFile(ZIP,"x") as z:
                for path,data in sorted(parts.items()):
                    z.writestr(ZipInfo(path,(2026,12,13,0,0,0)),data,compress_type=ZIP_DEFLATED)
        with ZipFile(ZIP) as z:
            assert z.testzip() is None and sorted(z.namelist())==sorted(parts)
            assert all(z.read(k)==v for k,v in parts.items())
            z.extractall(p)
        old=files_in(p)
        args=[sys.executable,"-I","-B","-X","utf8",p/"review.py"]
        def invoke(*flags,text="",code=0):
            proc=subprocess.run([*args,*flags],cwd=p,encoding="utf8",input=text,capture_output=True,timeout=60)
            assert proc.returncode==code,(proc.returncode,proc.stdout,proc.stderr)
            return proc.stdout
        demo=invoke("--demo")
        assert "봄빛::" in demo and "9 → 12" in demo and "저장한 파일이 없습니다" in demo
        src,lock,*libs=literal.paths(p/"예제")
        def pipe(method,cmds):
            out=invoke("--stdio","--method",method,"--source",src,"--lock",lock,
                       "--library",libs[0],"--library",libs[1],"--request","동부만 9에서 12로 올려 줘",
                       text="".join(literal.ui.wire(a)+"\n" for a in cmds))
            final=json.loads(out.splitlines()[-1])
            assert not final["saved"]
            return final
        lst=dict(tool="list")
        edit=dict(tool="edit",target="봄빛::바른",old=9,new=12,at=1)
        full=pipe("name",[lst,edit])
        assert full["status"]=="review"
        change=full["proposal"]["change"]
        short=dict(edit,target="s"+str(change["site"]))
        assert pipe("repeat",[lst,lst,short])["proposal"]==full["proposal"]
        assert pipe("focus",[lst,short])["proposal"]==full["proposal"]
        assert pipe("name",[lst,dict(edit,target="여름빛::바른"),dict(tool="ask")])["status"]=="ask"
        dest=folder/"새 폴더"
        invoke("--demo","--copy-to",dest,code=2)
        assert not dest.exists()
        script=Path(__file__).with_name("publish_guide.py")
        proc=subprocess.run([*args[:-1],script,p,dest],capture_output=True,encoding="utf8",cwd=p,timeout=60)
        assert proc.returncode==0,(proc.stdout,proc.stderr)
        assert old==files_in(p)
        assert len(files_in(dest))==5
        result=dict(zip=digest(ZIP),binary=digest(p/"omnis.exe"),files=old,
                    change=change,published=files_in(dest),copyTest=json.loads(proc.stdout))
        if record:
            seal(DATA,result)
        assert read(DATA)==result
        return result


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(verify("--record" in sys.argv)["copyTest"])
