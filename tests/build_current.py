"""Read the direct source build. Nothing in build-current.ps1 imports this test."""
from pathlib import Path
from hashlib import sha256
import json,os
import build_frames as previous
from build_frames import ROOT,execute,digest

BASE=ROOT/"output/current-0.23"
BUILD=Path(os.environ.get("OMNIS_CURRENT_BUILD",ROOT/"build/current125")).resolve()
DEST=BUILD/"second"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/current"
SOURCE=INPUT/"정수변환.omni"
PROOF="afecc381045c3a841630ff37abea2e118450a124db8ad9b5518779d186ee2758"


def verify_generation(folder=BUILD):
    doc=json.loads((folder/"rebuild.json").read_text("utf8"))
    assert doc["format"]=="omnis-source-build/1" and doc["generations"]==2
    assert doc["seed"]==digest(folder/"seed.exe")
    keys=set("generator.omni contracts.omni 전체주소.omni generator.obc contracts.obc profile.obc spans.obc quantities.obc contrast.obc logic.obc rules.obc fields.obc join.obc order.obc relocation.obc address_id.h generated_fields.h gate_words.h 호출.bin omnis.exe".split())
    assert set(doc["verified"])==keys and len(keys)==20
    for p,h in doc["verified"].items():
        assert digest(folder/"first"/p)==digest(folder/"second"/p)==h,p
    assert digest(folder/"omnis.exe")==doc["verified"]["omnis.exe"]
    return doc


def verify_predecessor():
    assert digest(previous.BASE/"verification.json")==PROOF
    doc=verify_generation()
    assert digest(PARENT)==digest(previous.BIN)
    for name in ("contracts.obc","generator.obc","logic.obc","profile.obc","spans.obc","quantities.obc",
                 "contrast.obc","gate_words.h","generated_fields.h","fields.obc"):
        assert doc["verified"][name]==digest(previous.DEST/name),name
    assert (DEST/"전체주소.omni").read_bytes()==previous.combined()+b"\n"+SOURCE.read_bytes()
    assert digest(DEST/"relocation.obc")!=digest(previous.DEST/"relocation.obc")
    return doc


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    print(verify_predecessor()["verified"]["omnis.exe"])
