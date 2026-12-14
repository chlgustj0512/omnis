"""Distribute the read-only results using the same verified Omnis calculator."""
from hashlib import sha256
from unittest.mock import patch
import sys
import trial_retry as t
import package_approval as archive
from package_approval import SCRIPT
from page_retry import VIEW

KIT=t.OUT/archive.KIT.name
GUIDE=archive.GUIDE.replace("옴니스 131","옴니스 134").replace(
    "1. 위치를", "기존 값을 잘못 제출했을 때 두 번째 방식만 실제 값을 다시 알려 줍니다.\n"
    "‘재안내가 전달된 요청만’을 선택하면 AI가 실제로 다음 입력에서 안내를 받은 요청을 볼 수 있습니다.\n\n1. 위치를")
script=SCRIPT.read_bytes()
assert script.count("옴니스 131".encode())==1
script=script.replace("옴니스 131".encode(),"옴니스 134".encode())
original=archive.artifacts

def artifacts(home,native):
    files=original(home,native)
    files[SCRIPT.name]=script
    return files

def check(record=False):
    with patch.multiple(archive,OUT=t.OUT,KIT=KIT,GUIDE=GUIDE,VIEW=VIEW,artifacts=artifacts):
        data=archive.check(record)
    data["baseScript"]=data["script"]
    data["script"]=sha256(script).hexdigest()
    return data

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    data=check("--record" in sys.argv)
    if "--record" in sys.argv: t.seal(t.OUT/"kit.json",data)
    assert data==t.read(t.OUT/"kit.json")
    print(data)
