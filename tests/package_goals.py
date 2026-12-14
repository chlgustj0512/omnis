"""Small native kit. Exercise the actual commands in the extracted folder."""
from check_goals import *
from check_goals_map import PAGE
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
PDF=ROOT/"output/pdf/OMNIS_목표검산_0.23-dev.pdf"
GUIDE=OUT/"먼저읽기.txt"
ARCHIVE=OUT/"OMNIS_목표검산_Windows-x64.zip"
DEMOS={"보관":store,"점수":game}

def lines(name):
    if name=="보관":
        src=["$p = '보관/program.omni'",
             "$a = @('--lock','보관/omnis.lock','--library','보관/unit1.ons')",
             "$b = @('--case','앱::냉장','--arg','1','--arg','1','--by','목표::하루마다','--with','6')",
             "$b += @('--case','앱::냉장','--arg','2','--arg','3','--by','목표::하루마다','--with','6')",
             "$b += @('--case','앱::입고','--arg','1','--protect')",
             "$old = 46", "$new = 52"]
        last="./omnis.exe run 보관사본/program.obc 앱::냉장 --arg 2 --arg 3"
    else:
        src=["$p = '점수/program.omni'",
             "$a = @('--lock','점수/omnis.lock','--library','점수/unit1.ons','--library','점수/unit2.ons')",
             "$b = @('--case','판::표시','--arg','참','--arg','4','--arg','100','--by','목표::추가보너스','--with','4','--with','3')",
             "$b += @('--case','판::표시','--arg','논리.모름','--arg','4','--arg','100','--keep')",
             "$b += @('--case','판::연습','--arg','4','--arg','100','--protect')",
             "$old = 5", "$new = 8"]
        last="./omnis.exe run 점수사본/program.obc 판::표시 --arg 참 --arg 4 --arg 100"
    return src+[
        "$g = ./omnis.exe goals $p @a @b | ConvertFrom-Json",
        "$g.cases | Format-Table entry,before,goal",
        "$f = ./omnis.exe find-goals $p --basis $g.basis --replace $old $new @a @b | ConvertFrom-Json",
        "$f.candidates | Format-Table alias,function,site,position,pass",
        "if ($f.matches -ne 1) { throw '후보가 하나가 아닙니다.' }",
        "$s = $f.candidates | Where-Object { $_.pass }",
        "$op = @('--session',$g.session,'--set',$s.site,$old,$new,'--at',$s.position)",
        "$v = ./omnis.exe preview-goals $p --basis $g.basis @a @op @b | ConvertFrom-Json",
        "if (!$v.checksPassed) { throw '목표 검사를 다시 확인하세요.' }",
        "$v.plan.changes | Format-Table alias,function,old,new",
        "$v.results | Format-Table actual,sameState,pass",
        f"./omnis.exe save-goals $p --basis $g.basis @a @op --expect $v.ticket --out {name}사본 @b",
        last]
def guide():
    intro="""옴니스 0.23 개발판    |    바꾸고 싶은 동작부터 확인하기

OMNIS_목표검산.html을 열면 사례와 요청별 결과를 볼 수 있습니다.
Windows x64에서 압축을 풀고 그 폴더의 PowerShell 7에서 실습하세요.
옴니스는 포함된 omnis.exe 하나로 실행됩니다. 인터넷, AI 모델, Python은 필요 없습니다.
각 예제의 program.omni에 있는 목표 함수는 원본에서만 실행합니다.
목표를 확인하고, 후보를 찾아 보고, 검토가 끝난 뒤 사본을 만듭니다.

--keep은 해당 입력의 결과가 그대로인지 봅니다.
--protect는 선택한 함수가 변경할 곳에 의존하는지도 확인합니다.
조건을 바꾸면 처음부터 다시 검토하세요. matches가 1이어도 명시한 사례만 확인한 것입니다.
unit*.omni는 읽기용 원본입니다. 사본에서 바뀌는 것은 고정 ID를 담은 .ons 꾸러미입니다.

"""
    for folder,title,expected in (("보관","1. 냉장 보관료를 하루 6원 올리기","2일에 3상자면 276원이 288원이 됩니다. 입고비는 그대로입니다."),
                                    ("점수","2. 본 경기에서만 4연속 보너스 3점 더하기","125점이 128점이 됩니다. 연습 점수와 판정 대기 상태는 그대로입니다.")):
        cmds=lines(folder)
        intro+=title+"\n"+expected+"\n\n먼저 여기까지 실행하세요.\n\n"+"\n".join(cmds[:-2])
        intro+="\n\n목표값, 선택된 함수와 값, 모든 검사의 pass가 맞을 때만 다음 두 줄을 실행하세요.\n기존 폴더에 덮어쓰지 않습니다.\n\n"+"\n".join(cmds[-2:])+"\n\n"
    return intro.encode()
def files():
    result={"omnis.exe":OUT/"omnis.exe",GUIDE.name:GUIDE,PDF.name:PDF,PAGE.name:PAGE}
    for folder in DEMOS:
        for src in (OUT/folder).iterdir():result[folder+"/"+src.name]=src
    return result
def make():
    for name,fn in DEMOS.items():
        if not (OUT/name).exists():fn(OUT/name)
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for label,src in sorted(files().items()):
                z.writestr(ZipInfo(label,(2026,12,13,0,0,0)),src.read_bytes(),compress_type=ZIP_DEFLATED)
def inspect(w):
    assert guide()==GUIDE.read_bytes()and digest(OUT/"omnis.exe")==digest(EXE)
    for name,fn in DEMOS.items():
        fn(w/name)
        assert signature(w/name)==signature(OUT/name)
    home=w/"목표 실습"
    items=files()
    with ZipFile(ARCHIVE)as z:
        assert len(z.namelist())==len(items)and z.testzip()is None
        assert all(z.read(k)==v.read_bytes()for k,v in items.items())
        z.extractall(home)
    values={}
    for name,want in [("보관","288"),("점수","성공(확인(있음(128)))")]:
        cmd="$ErrorActionPreference='Stop'\n"+"\n".join(lines(name))
        p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",cmd],
                         cwd=home,capture_output=True,timeout=90)
        assert not p.returncode and not p.stderr,(p.returncode,p.stdout[-500:],p.stderr)
        out=p.stdout.decode().strip().splitlines()
        assert out[-1]==want,out[-2:]
        result=json.loads(out[-2])
        assert result["checksPassed"]and digest(home/(name+"사본")/"program.obc")==result["plan"]["imageSha256"]
        values[name]=dict(value=want,ticket=result["ticket"])
    assert all(digest(home/k)==digest(v)for k,v in items.items())
    return dict(examples=values,files=len(items),bytes=ARCHIVE.stat().st_size,archive=digest(ARCHIVE))
if __name__=="__main__":
    assert __debug__
    make()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r);print("PASS",r)
