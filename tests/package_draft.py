"""Distribute the read-only results using the same verified Omnis calculator."""
from hashlib import sha256
from unittest.mock import patch
import sys
import trial_draft as t
import cost_draft
import package_approval as archive
from package_approval import SCRIPT
from page_draft import VIEW

KIT=t.OUT/archive.KIT.name
GUIDE=archive.GUIDE.replace("옴니스 131","옴니스 136").replace(
    "1. 위치를", "두 번째 방식은 조회한 후보와 금액이 하나이고 대조를 통과할 때만 검토안을 제시합니다.\n"
    "‘검토안을 전달한 요청만’을 선택하면 모델에게 제안 명령이 전달된 요청만 볼 수 있습니다.\n\n1. 위치를")
GUIDE+="\n추가검사.csv와 추가검산.json은 계산 경로가 낯선 4개 요청의 별도 기록입니다.\n편집실측.ps1은 본 실험 128회만 계산하며, 추가 16회는 별도로 검산했습니다.\n"
script=SCRIPT.read_bytes()
assert script.count("옴니스 131".encode())==1
script=script.replace("옴니스 131".encode(),"옴니스 136".encode())
script=script.replace("질문으로 올바르게 멈춘 수입니다.".encode(),"직접 조회 방식의 확인된 비용만 표시합니다. 21번 2회차의 중단된 모델 호출 1회, 최소 0.895초, 토큰 수 미상은 별도입니다.".encode())
script=script.replace("방식=$arm; 집단=$집단;".encode(),"방식=$arm; 집단=$집단; 기록누락=($집단 -ceq '질문' -and $arm -ceq '기존');".encode())
GUIDE+="질문 집단 기존 방식의 비용은 응답 기록이 있는 호출만 셌습니다. 중단된 호출 1회는 추가로 최소 0.895초가 들었고, 토큰 수는 확인할 수 없습니다. 전체 비용은 costs.json에 따로 표시했습니다.\n"
original=archive.artifacts

def artifacts(home,native):
    files=original(home,native)
    for p in (cost_draft.ROWS,cost_draft.PROOF):files[p.name]=p.read_bytes()
    files["costs.json"]=(t.OUT/"costs.json").read_bytes()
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
