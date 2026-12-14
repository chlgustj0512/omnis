"""The UTF-8 utilities are an independent Omnis library. Neither currency nor a model is required."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json,sys,subprocess
from source_fixture import pin
from build_binding import SOURCES,ROOT,OUT,BIN,OLD,cmd,digest,read,seal

EXAMPLE=ROOT/"examples/values/원문찾기.omni"
KIT=OUT/"OMNIS_글자구간_Windows-x64.zip"
README="""옴니스 137 · 원문에서 찾아 표시하기

압축을 전부 푼 뒤 원문찾기.cmd를 열어 보세요.
Windows x64 실습입니다. 옴니스 실행기와 옴니스로 작성한 원문이 포함돼 있습니다.
모델, 인터넷, 외부 패키지나 Python 없이 동작합니다.

같은 문장에서 단어를 찾은 경우, 찾지 못한 경우, 시작 위치가 잘못된 경우를 구별합니다.
본문::찾아표시는 대소문자와 글자 구성이 같은 첫 번째 검색어에만 〈 〉를 표시합니다.
검색 과정에서 한글을 분해하거나 공백을 지우지 않습니다. 원본 파일을 바꾸지 않습니다.

PowerShell 7.5에서 직접 실행할 때
.\\omnis.exe run .\\원문찾기.obc 본문::찾아표시 --arg '"🍇 item 가격 10원"' --arg '"item"'
.\\omnis.exe run .\\원문찾기.obc 글자구간::찾기 --arg '"한A🙂"' --arg '"A"' --arg 0
.\\omnis.exe run .\\원문찾기.obc 글자구간::읽기 --arg '"한A🙂"' --arg 0 --arg 3

UTF-8 바이트 기준으로 ‘한’은 0부터 3 직전, ‘A’는 3부터 4 직전입니다.
반환되는 수는 화면에 보이는 글자를 센 값과 다를 수 있습니다.
여러 글자로 이루어진 이모지 조합이나 결합 문자 전체를 한 덩어리로 다루는 기능은 아닙니다.
위치를 계산할 때 사용한 텍스트와 읽을 텍스트의 판본이 같은지 호출자가 확인해야 합니다.

원문에서 다시 만들기
이전 파일을 덮어쓰지 않으므로 비어 있는 새 폴더를 준비합니다.
패키지 파일 이름이 다르면 실행 결과물이 달라질 수 있어 같은 파일 이름을 씁니다.
New-Item -ItemType Directory -Path .\\재현
.\\omnis.exe pack .\\재현\\원문찾기.ons .\\글자구간.omni .\\원문찾기.omni
.\\omnis.exe build .\\재현\\원문찾기.ons .\\재현\\다시.obc
Get-FileHash .\\재현\\다시.obc, .\\원문찾기.obc
"""
CMD=r'''@echo off
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
echo 옴니스  /  원문에서 처음 찾은 단어를 표시합니다.
echo.
echo [1] 영어와 한글이 섞인 문장에서 item을 찾습니다.
omnis.exe run 원문찾기.obc 본문::찾아표시 --arg "\"🍇 item 가격 10원\"" --arg "\"item\""
echo [2] 같은 문장에서 없는 단어를 찾습니다.
omnis.exe run 원문찾기.obc 본문::찾아표시 --arg "\"🍇 item 가격 10원\"" --arg "\"달러\""
echo [3] 한글의 중간 바이트에서 읽기를 시도합니다.
omnis.exe run 원문찾기.obc 글자구간::읽기 --arg "\"한A\"" --arg 1 --arg 3
echo.
pause
'''

def check(record=False):
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="본문 예제 ") as d:
        home=Path(d)
        module=home/SOURCES[3].name
        module.write_bytes((OUT/"source"/module.name).read_bytes())
        example=home/EXAMPLE.name
        example.write_bytes(pin(EXAMPLE.read_text("utf8"),"omnis-amount-read",6,False).encode())
        # A standalone package has a distinct identity, but keeps library node IDs.
        from source_fixture import fixed_id
        head=f'@package "{fixed_id("omnis-text-span")}" {{}}\n'
        module.write_bytes(head.encode()+module.read_bytes())
        package=home/"원문찾기.ons"
        image=home/"원문찾기.obc"
        cmd(BIN,"pack",package,module,example)
        cmd(BIN,"build",package,image)
        other=home/"before"
        other.mkdir()
        cmd(OLD,"pack",other/package.name,module,example)
        cmd(OLD,"build",other/package.name,other/image.name)
        assert digest(package)==digest(other/package.name) and digest(image)==digest(other/image.name)
        files={p.name:p.read_bytes() for p in (BIN,module,example,package,image)}
        files["먼저읽기.txt"]=README.encode("utf-8-sig")
        files["원문찾기.cmd"]=CMD.replace("\n","\r\n").encode()
        source="🍇 item 가격 10원"
        trials=[(source,"item","🍇 〈item〉 가격 10원"),(source,"원","🍇 item 가격 10〈원〉"),
          (source,"달러",None),(source,"","error"),("한한한","한한","〈한한〉한"),
          ("같은 모양 é","é",None),("가격","가격","〈가격〉"),("","단어",None)]
        def invoke(name,*args):
            parts=[v for arg in args for v in ("--arg",json.dumps(arg,ensure_ascii=False))]
            return cmd(BIN,"run",image,name,*parts)
        for msg,term,want in trials:
            raw=invoke("본문::찾아표시",msg,term)
            if want is None:assert raw=="성공(없음)"
            elif want=="error":assert raw=='실패("E_EMPTY")'
            else:assert raw=="성공(있음("+json.dumps(want,ensure_ascii=False)+"))",raw
        assert invoke("글자구간::읽기","한A",1,3)=='실패("E_UTF8_BOUNDARY")'
        assert invoke("글자구간::찾기","한A🙂","A",0)=="성공(있음(3))"
        assert invoke("글자구간::읽기","한A🙂",0,3)=='성공("한")'
        archive=home/"source.zip"
        with ZipFile(archive,"x") as z:
            for k,v in sorted(files.items()):
                z.writestr(ZipInfo(k,(2026,12,14,0,0,0)),v,compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as z:
            assert z.testzip() is None and all(z.read(k)==v for k,v in files.items())
            z.extractall(home/"단독")
        test=home/"단독"
        run=subprocess.run(["cmd.exe","/d","/c","원문찾기.cmd"],cwd=test,input=b"\r\n",capture_output=True,timeout=30)
        assert not run.returncode and not run.stderr and all(v in run.stdout.decode("utf8") for v in ("〈item〉","성공(없음)","E_UTF8_BOUNDARY"))
        fresh=test/"재현"
        fresh.mkdir()
        cmd(test/"omnis.exe","pack",fresh/package.name,test/module.name,test/example.name)
        cmd(test/"omnis.exe","build",fresh/package.name,fresh/"다시.obc")
        assert digest(fresh/package.name)==digest(package) and digest(fresh/"다시.obc")==digest(image)
        if record and not KIT.exists():KIT.write_bytes(archive.read_bytes())
        assert digest(KIT)==digest(archive)
        return dict(archive=digest(KIT),image=digest(image),source=digest(package),examples=len(trials),rangeCalls=3)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    data=check(record)
    path=OUT/"text.json"
    if record and not path.exists():seal(path,data)
    assert read(path)==data
    print("PASS",data)
