"""Read the direct source build. Nothing in build-verified.ps1 imports this test."""
from pathlib import Path
from hashlib import sha256
import json,os
from bootstrap_host import direct_seed, predecessor, verify_direct
from bootstrap_host import host_outputs, host_view_count
import build_current as previous
from build_current import ROOT,execute,digest

BASE=ROOT/"output/verified-0.23"
BUILD=Path(os.environ.get("OMNIS_VERIFIED_BUILD",ROOT/"build/verified126")).resolve()
DEST=BUILD/"second"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/current"
SOURCE=INPUT/"정수변환.omni"
PROOF="8d1155c906cd3b08467a9bafa71e27c4699e508ba739cf920c6e0ff7dd6a3ead"


def verify_generation(folder=BUILD):
    doc=json.loads((folder/"rebuild.json").read_text("utf8"))
    assert doc["format"]=="omnis-source-build/1" and doc["generations"]==2
    assert doc["seed"]==digest(folder/"seed.exe")
    if direct_seed(doc):
        return verify_direct(folder, doc, "host")
    keys=set("generator.omni contracts.omni 전체주소.omni generator.obc contracts.obc profile.obc spans.obc quantities.obc contrast.obc logic.obc rules.obc fields.obc join.obc order.obc relocation.obc address_id.h generated_fields.h gate_words.h 호출.bin omnis.exe".split())
    keys.update(host_outputs(doc))
    assert set(doc["verified"])==keys and len(keys)==25+host_view_count(doc)
    for p,h in doc["verified"].items():
        assert digest(folder/"first"/p)==digest(folder/"second"/p)==h,p
    assert digest(folder/"omnis.exe")==doc["verified"]["omnis.exe"]
    return doc


def verify_predecessor():
    doc=verify_generation()
    old=predecessor(previous,doc,PROOF)
    for name,h in old["verified"].items():
        assert (doc["verified"][name]==h)==(name!="omnis.exe"),name
    if direct_seed(doc):
        return doc
    views=json.loads((DEST/"views.json").read_text("utf8"))
    assert len(views)==host_view_count(doc)
    for i,row in enumerate(views):
        src=ROOT/"src"/row["source"]
        filename=row["output"]
        receipt=row["receipt"]
        assert digest(src)==row["inputHash"]
        assert receipt["sha256"]==doc["verified"][filename]
        assert receipt["bytesRead"]==src.stat().st_size and receipt["files"]==1
        assert receipt["bytesWritten"]==(DEST/filename).stat().st_size
        if i < host_view_count(doc) - 1:
            assert receipt["sha256"]==digest(previous.DEST/filename)
    assert views[0]["receipt"]["chunks"]==328
    return doc


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    generation=verify_predecessor()
    BASE.mkdir(exist_ok=True)
    from check_frames import driver
    driver.sealed(BASE/"rebuild.json",generation)
    print(generation["verified"]["omnis.exe"])
