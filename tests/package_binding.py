"""Package the original native cost calculator for the 64-session experiment."""
from unittest.mock import patch
from hashlib import sha256
import sys
import package_approval as base
import trial_binding as t
from page_binding import VIEW
from cost_approval import IMAGE,PACKAGE,CSV

KIT=t.OUT/base.KIT.name
SCRIPT=base.SCRIPT
GUIDE=base.GUIDE.replace("옴니스 131","옴니스 137").replace("‘보류 요청 보기’","‘질문 필요’").replace(
    "같은 변경을 아직 하면 안 되는 요청과 비교하세요.","저장 없이 확인해야 하는 별도 요청을 확인하세요.")
GUIDE+="\n기존은 136번의 검토안 기능, 후보는 항목 관계 대조를 추가한 방식입니다. 64회를 집계합니다.\n"
script=SCRIPT.read_bytes()
assert script.count(b"rows -ne 128")==1 and script.count("옴니스 131".encode())==1
script=script.replace(b"rows -ne 128",b"rows -ne 64").replace("옴니스 131".encode(),"옴니스 137".encode())
original=base.artifacts

def files(home,native):
    out=original(home,native)
    out[SCRIPT.name]=script
    return out

def check(record=False):
    reference=t.read(t.prev.OUT/"native.json")
    scores=t.read(t.OUT/"scores.json")
    for file in (PACKAGE,IMAGE):
        source=t.prev.OUT/file.name
        path=t.OUT/file.name
        if record and not path.exists():path.write_bytes(source.read_bytes())
        assert t.digest(path)==t.digest(source)==reference["files"][file.name]
    native=dict(reference,plans=scores["plans"],groups=scores["native"],
                files=dict(reference["files"],**{CSV.name:scores["csv"]}))
    path=t.OUT/"native.json"
    native.update(log=t.digest(t.LOG),manifest=t.digest(t.SUITE))
    if record and not path.exists():t.seal(path,native)
    assert t.read(path)==native
    with patch.multiple(base,OUT=t.OUT,KIT=KIT,GUIDE=GUIDE,VIEW=VIEW,artifacts=files):
        report=base.check(record)
    report["baseScript"]=report["script"]
    report["script"]=sha256(script).hexdigest()
    return report

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    report=check(record)
    path=t.OUT/"kit.json"
    if record and not path.exists():t.seal(path,report)
    assert report==t.read(path)
    print("PASS",report)
