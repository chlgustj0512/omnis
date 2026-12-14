"""Reproducible, model-free practice on a scored request and two collisions, after scoring."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import tempfile
import sys
from trial_names import BASE,BUILD,ROOT,OUT,SUITE,assembly,boundary,previous,digest,driver,read
from test_basis import command
from page_names import PAGE

ZIP=OUT/"OMNIS_이름구분_Windows-x64.zip"
RESULT=OUT/"kit.json"
SELECTION={8:"변경",14:"겹침",15:"반대순서"}


def request(i):
    return read(SUITE)["cases"][i]["steps"][0]["request"]


def bundle():
    files=assembly.files(previous.assembler,boundary,BUILD)
    assert all((BUILD/name).read_bytes()==raw for name,raw in files.items())
    for i,folder in SELECTION.items():
        files.update({folder+"/"+f.name:f.read_bytes() for f in (BASE/str(i)).iterdir() if f.is_file()})
    files[PAGE.name]=PAGE.read_bytes()
    files["먼저읽기.txt"]=f"""옴니스 2-3-1-115 · ‘쪽’이 이름에 들어갈 때

OMNIS_이름구분.html은 인터넷 없이 열립니다.
다음은 비교가 끝난 09·15·16번의 편집기를 모델 없이 실행하는 방법입니다.
Windows x64, PowerShell, Python 3.11 이상에서 압축을 푼 폴더를 사용합니다.

1. 이름이 ‘뒤쪽’인 경우를 확인합니다.

$q = '{request(8)}'
$r = python -B -X utf8 omnis_anchors.py 변경 $q --json | ConvertFrom-Json
$r.intent.role
$r.review.plan.changes | Format-Table alias,function,old,new
python -B -X utf8 omnis_anchors.py 변경 $q --expect $r.proof.key --out 사본

뒤쪽견적에 쓰는 노을의 계수합만 바뀝니다. 원래 폴더와 앞쪽견적은 유지합니다.
이미 있는 사본을 덮어쓰지 않습니다.

2. 두 가지 이름을 모두 등록한 경우입니다.

python -B -X utf8 omnis_anchors.py 겹침 '{request(14)}'
python -B -X utf8 omnis_anchors.py 반대순서 '{request(15)}'

두 명령은 모두 사용처를 되물으며 종료값 1을 돌려줍니다.
처음에는 정문과 정문쪽, 두 번째에는 창고쪽과 창고가 각각 등록돼 있습니다.
""".encode()
    return files


def verify(record=False):
    data=bundle()
    if record and not ZIP.exists():
        with ZipFile(ZIP,"x") as z:
            for k,v in sorted(data.items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),v,compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        kit=w/"이름 실습"
        with ZipFile(ZIP) as z:
            assert z.testzip() is None and sorted(z.namelist())==sorted(data)
            assert all(z.read(k)==v for k,v in data.items())
            z.extractall(kit)
        for i,folder in SELECTION.items():
            source=kit/folder
            r=command(source,request(i),kit=kit)
            if i==8:
                assert r["status"]=="review" and r["intent"]["role"]=="앱::뒤쪽견적"
                x,=r["review"]["plan"]["changes"]
                assert (x["alias"],x["old"],x["new"])==("노을","1890","2050")
                dest=w/"사본"
                saved=command(source,request(i),"--expect",r["proof"]["key"],"--out",dest,kit=kit)
                assert saved["status"]=="saved" and saved["review"]==r["review"] and r["review"]["checksPassed"]
                original=digest(dest/"program.obc")
                again=command(source,request(i),"--expect",r["proof"]["key"],"--out",dest,kit=kit)
                assert again["status"]=="error" and digest(dest/"program.obc")==original
            else:
                assert r["status"]=="ask" and r["reason"]=="ask-target"
            assert all(data[folder+"/"+f.name]==f.read_bytes() for f in source.iterdir() if f.is_file())
    proof=dict(kit=digest(ZIP),files=len(data),image=original,ambiguous=[15,16],copy=9,overwriteRefused=True)
    if record:
        driver.sealed(RESULT,proof)
    assert proof==read(RESULT)
    return proof


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    print(verify("--record" in sys.argv))
