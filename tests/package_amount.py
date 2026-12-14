"""Distribute the read-only results using the same verified Omnis calculator."""
from hashlib import sha256
from unittest.mock import patch
import sys
import trial_amount as t
import package_approval as archive
import batch_amount as batch
from package_approval import SCRIPT
from page_amount import VIEW

KIT=t.OUT/archive.KIT.name
GUIDE=archive.GUIDE.replace("옴니스 131","옴니스 135").replace(
    "1. 위치를", "두 번째 방식은 사용자가 요구한 금액과 편집 내용을 저장 전에 대조합니다.\n"
    "‘금액을 대조한 요청만’을 선택하면 실제 검사에 도달한 요청과 원문에서 찾은 숫자를 볼 수 있습니다.\n\n1. 위치를")
script=SCRIPT.read_bytes()
assert script.count("옴니스 131".encode())==1
script=script.replace("옴니스 131".encode(),"옴니스 135".encode())
original=archive.artifacts

def artifacts(home,native):
    files=original(home,native)
    files[SCRIPT.name]=script
    for p in (batch.IMAGE,batch.PKG,home/"기존제안134.csv",home/"기존제안135.csv"):
        files[p.name]=p.read_bytes()
    for p in batch.FILES:
        files["원문/"+p.name]=p.read_bytes()
    source=t.read(home/"comparison.json")
    notes=["","기존 검사에서 저장했던 제안만 그대로 대조하기",
           "새 AI 호출이나 실험 점수에 포함되지 않습니다. 기존 검사에서 저장하지 않은 시도는 들어 있지 않습니다.",
           "CSV의 순번은 해당 파일에서 1부터 세며, 과제 번호와의 관계는 제안근거.json에 있습니다.",
           "일치는 원문 속 금액 조건에 대한 판단이며 올바른 편집 전체를 뜻하지 않습니다."]
    files["제안근거.json"]=archive.encode(source)
    for number,key in [(134,"prior"),(135,"current")]:
        n=source[key]["totals"]["예정"]
        notes.append(f".\\omnis.exe fold-rows .\\제안대조표.obc 대조시작 대조누적 대조완료 --read-file .\\기존제안{number}.csv --arg {n} --require-ok")
    files["먼저읽기.txt"]+="\n".join(notes).encode()
    return files

original_check=archive.exercise
def exercise(folder,native):
    checks=original_check(folder,native)
    program=folder/t.BIN.name
    image=folder/batch.IMAGE.name
    dest=folder/"금액다시계산.obc"
    archive.cmd(program,"build",folder/batch.PKG.name,dest)
    assert t.digest(dest)==t.digest(image)
    info=t.read(folder/"제안근거.json")
    for number,key in [(134,"prior"),(135,"current")]:
        file=folder/f"기존제안{number}.csv"
        assert t.digest(file)==info[key]["csv"]
        totals=info[key]["totals"]
        assert batch.audit(file,image,totals["예정"],program)==totals
    return checks

def check(record=False):
    with patch.multiple(archive,OUT=t.OUT,KIT=KIT,GUIDE=GUIDE,VIEW=VIEW,artifacts=artifacts,exercise=exercise):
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
