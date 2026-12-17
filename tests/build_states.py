"""Read the direct source build. Nothing in build-states.ps1 imports this test."""
from pathlib import Path
from hashlib import sha256
import json,os
import build_verified as previous
from build_verified import ROOT,execute,digest

BASE=ROOT/"output/states-0.23"
BUILD=Path(os.environ.get("OMNIS_STATES_BUILD",ROOT/"build/states127d")).resolve()
DEST=BUILD/"second"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/current"
SOURCE=INPUT/"정수변환.omni"
PROOF="a20215ed35ba4afc35b40efd443212bef9c2e6fdbe8919d91ebf59f78e06c18d"


def direct_address(doc):
    """In newer archives the address unit is never staged or rewritten."""
    images = {
        "stateview.obc": "c218cb26a6258111d0031722823a04963bb206ae85f31df1e79819ac7328357e",
        "romview.obc": "d5eb7ba974e5522188586163bec24cc89f30ce753d127ef759db07b8dbd9b78a",
        "denseview.obc": "f6154c2f912bbe8880ab068383bb232fe47d2acdaf4b0812c141ece819c7be5f",
        "pageview.obc": "3d38af8a509a6073fbf433e66f9f9a62e4d56242e0cf254051147883eb37e203",
    }
    files = doc["verified"]
    present = [files[k] == value for k, value in images.items() if k in files]
    assert not any(present) or all(present), "mixed address assembly generations"
    return any(present)


def verify_generation(folder=BUILD):
    doc=json.loads((folder/"rebuild.json").read_text("utf8"))
    assert doc["format"]=="omnis-source-build/1" and doc["generations"]==2
    assert doc["seed"]==digest(folder/"seed.exe")
    keys=set("generator.omni contracts.omni 전체주소.omni generator.obc contracts.obc profile.obc spans.obc quantities.obc contrast.obc logic.obc rules.obc fields.obc join.obc order.obc relocation.obc address_id.h generated_fields.h gate_words.h 호출.bin omnis.exe".split())
    keys.update("gates_front.inc gates_net.inc readback_words.inc readback_imports.inc stage/bootstrap/lower/standalone.inc stage/seed/main.c stage/bootstrap/portable/board.inc stage/bootstrap/lower/expr_link.c stage/bootstrap/portable/board.c compiler.c doctor.obc view.obc doctor.json views.json component_ids.h".split())
    keys.update("상태원문.omni stateview.obc stateviews.json rv_fixed.inc rv64.inc rv_board.inc".split())
    if direct_address(doc):
        assert len(keys)==41
    else:
        keys.add("address_vm.c")
        assert len(keys)==42
    assert set(doc["verified"])==keys
    for p,h in doc["verified"].items():
        assert digest(folder/"first"/p)==digest(folder/"second"/p)==h,p
    assert digest(folder/"omnis.exe")==doc["verified"]["omnis.exe"]
    return doc


def verify_predecessor():
    assert digest(previous.BASE/"verification.json")==PROOF
    doc=verify_generation()
    assert digest(PARENT)==digest(previous.BIN)
    old=previous.verify_generation()
    assert old["seed"]==doc["seed"]
    changed={"전체주소.omni","relocation.obc","address_id.h","component_ids.h","doctor.obc","doctor.json","omnis.exe"}
    assert (DEST/"전체주소.omni").read_bytes()==(previous.DEST/"전체주소.omni").read_bytes()+b"\n"+(ROOT/"src/states/상태경로.omni").read_bytes()
    for name,h in old["verified"].items():
        assert (doc["verified"][name]==h)==(name not in changed),name
    views=json.loads((DEST/"views.json").read_text("utf8"))
    assert len(views)==10
    views.extend(json.loads((DEST/"stateviews.json").read_text("utf8")))
    assert len(views)==(13 if direct_address(doc) else 14)
    for i,row in enumerate(views):
        src=ROOT/"src"/row["source"]
        filename=row["output"]
        receipt=row["receipt"]
        assert digest(src)==row["inputHash"]
        assert receipt["sha256"]==doc["verified"][filename]
        assert receipt["bytesRead"]==src.stat().st_size and receipt["files"]==1
        assert receipt["bytesWritten"]==(DEST/filename).stat().st_size
        if i<9:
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
