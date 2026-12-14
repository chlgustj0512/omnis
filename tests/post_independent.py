"""Post-trial regression only. Keep all 36 assignments and their costs untouched."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from trial_independent import (ROOT,BASE,OUT,SRC,SUITE,LOG,read,digest,driver,module,previous,run)
from test_basis import command
from check_batch import many

ORIGINAL=BASE/"1"
ZIP=OUT/"OMNIS_이름경계_Windows-x64.zip"
REPORT=OUT/"post.json"
boundary=module("role_boundary",SRC/"role_boundary.py")
Q=read(SUITE)["cases"][1]["steps"][0]["request"]

PARSER_TEST=r"""
import omnis_anchors as editor
import json
tail=" 청소할 때마다 정화조 수와 상관없이 1620ml에서 1360ml로 줄여 주세요."
cases=[
    ("북쪽은",["남쪽","북쪽"],"북쪽"),
    ("북쪽은",["북쪽","남쪽"],"북쪽"),
    ("동부쪽은",["동부","서부"],"동부"),
    ("동부쪽은",["동부쪽","서부"],"동부쪽"),
    ("동부쪽은",["동부","동부쪽"],None),
    ("동부쪽은",["동부쪽","동부"],None),
    ("동부에서는",["동부","서부"],"동부"),
    ("동부는",["동부","서부"],"동부"),
    ("북쪽은 남쪽은",["남쪽","북쪽"],None),
    ("북쪽은",["동부","서부"],None),
]
for prefix,names,expected in cases:
    meta=dict(roles=["앱::"+n+"견적" for n in names],axes=["정화조수","청소횟수"],names=["산들","가람"])
    index={k:[v+"::산출"] for k,v in zip(meta["roles"],meta["names"])}
    q=prefix+tail
    f=editor.parse_request(q,meta,index)
    if expected:
        assert f and f["role"]=="앱::"+expected+"견적",(prefix,names,f)
        assert q[slice(*f["ranges"][0])]==expected
    else:
        assert not f,(prefix,names,f)
print(len(cases))
"""


def bundle():
    files=boundary.files(previous.assembler,previous.BUILD)
    files.update({"실습/"+p.name:p.read_bytes() for p in ORIGINAL.iterdir() if p.is_file()})
    files["먼저읽기.txt"]=f"""옴니스 2-3-1-114 · 이름이 ‘쪽’으로 끝나는 경우

비교가 끝난 뒤 02번을 개발 사례로 다시 쓴 실습판입니다. 원래 점수는 유지했습니다.
모델 없이 옴니스 편집기가 사용자 문장에서 이름과 수량을 구별하는 과정만 실행합니다.
Windows x64, PowerShell, Python 3.11 이상에서 압축을 푼 폴더를 사용합니다.

$q = '{Q}'
$r = python -B -X utf8 omnis_anchors.py 실습 $q --json | ConvertFrom-Json
$r.intent.role
$r.evidence.condition | Format-List active,ignored
$r.review.plan.changes | Format-Table alias,function,old,new

북쪽견적, 청소할 때마다, 정화조 수와 상관없이, 가람 산출 1620 → 1360을 확인합니다.
검토값을 사용해 새 폴더에만 저장합니다. 실습 폴더와 남쪽견적은 유지합니다.

python -B -X utf8 omnis_anchors.py 실습 $q --expect $r.proof.key --out 사본
.\\omnis.exe run 사본/program.obc 앱::북쪽견적 --arg 2 --arg 3
.\\omnis.exe run 사본/program.obc 앱::남쪽견적 --arg 2 --arg 3

2개를 3회 청소할 때 북쪽의 총량만 780ml 줄어듭니다. 같은 저장 경로를 덮어쓰지 않습니다.
""".replace("\r\n","\n").encode()
    return files


def pack():
    with ZipFile(ZIP,"x") as archive:
        for name,raw in sorted(bundle().items()):
            archive.writestr(ZipInfo(name,(2026,12,13,0,0,0)),raw,compress_type=ZIP_DEFLATED)


def inspect(w):
    kit=w/"이름 시험"
    data=bundle()
    with ZipFile(ZIP) as archive:
        assert sorted(archive.namelist())==sorted(data) and archive.testzip() is None
        assert all(archive.read(k)==v for k,v in data.items())
        archive.extractall(kit)
    src=kit/"실습"
    env=dict(os.environ,PATH="")
    check=subprocess.run([sys.executable,"-B","-X","utf8","-c",PARSER_TEST],env=env,cwd=kit,
                         capture_output=True,timeout=30)
    assert check.returncode==0,check.stderr.decode()
    old=command(src,Q,kit=previous.BUILD)
    assert old["status"]=="ask" and old["reason"]=="ask-basis"
    result=command(src,Q,kit=kit)
    assert result["status"]=="review",result
    key=result["proof"]["key"]
    wrong=command(src,Q.replace("북쪽","남쪽"),"--expect",key,"--out",w/"wrong",kit=kit)
    assert wrong["status"]=="error" and "E_EXPECT" in wrong["text"] and not (w/"wrong").exists()
    dest=w/"사본"
    saved=command(src,Q,"--expect",key,"--out",dest,kit=kit)
    assert saved["status"]=="saved" and result["review"]==saved["review"] and saved["review"]["checksPassed"]
    item,=saved["review"]["plan"]["changes"]
    assert (item["alias"],item["function"],item["old"],item["new"])==("가람","산출","1620","1360")
    evidence=saved["evidence"]
    assert evidence["request"]["results"][0]["text"]=="북쪽"
    assert evidence["condition"]["active"]=="청소할 때마다"
    exe=kit/"omnis.exe"
    args=run.anchor.core.flags(src)
    before=w/"original.obc"
    after=dest/"program.obc"
    subprocess.run([exe,"build",args[0],before,*args[1:]],env=env,capture_output=True,check=True,timeout=45)
    names=["앱::남쪽견적","앱::북쪽견적"]
    cases=[(name,[str(x),str(y)]) for x in (0,1,2,7) for y in (0,1,3,9) for name in names]
    a,b=[many(p,cases,exe=exe) for p in (before,after)]
    for (name,(x,y)),first,last in zip(cases,a,b,strict=True):
        delta=int(last["value"])-int(first["value"])
        assert delta==(0 if name==names[0] else -260*int(y))
    assert all((src/p.name).read_bytes()==p.read_bytes() for p in ORIGINAL.iterdir() if p.is_file())
    return dict(log=digest(LOG),kit=digest(ZIP),parserTests=int(check.stdout),before=old["status"],after=saved["status"],
                source=digest(before),copy=digest(after),inputs=len(cases),runs=len(cases)*2,
                wrongProofRejected=True,usedForScoring=False)


def check(record=False):
    if record and not ZIP.exists():
        pack()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        data=inspect(Path(d))
    if record and not REPORT.exists():
        driver.sealed(REPORT,data)
    assert data==read(REPORT)
    return data


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    print(check("--record" in sys.argv))
