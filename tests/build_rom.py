"""Read the direct source build. Nothing in build-rom.ps1 imports this test."""
from pathlib import Path
from hashlib import sha256
import json,os
from build_states import direct_address
import build_states as previous
from build_states import ROOT,execute,digest

BASE=ROOT/"output/rom-0.23"
BUILD=Path(os.environ.get("OMNIS_ROM_BUILD",ROOT/"build/rom128")).resolve()
DEST=BUILD/"second"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/current"
SOURCE=INPUT/"정수변환.omni"
PROOF="3a85e9815f946c1520e140e17833e2ec40300f3e1486282b9a566dae0f8e45d0"


def verify_generation(folder=BUILD):
    doc=json.loads((folder/"rebuild.json").read_text("utf8"))
    assert doc["format"]=="omnis-source-build/1" and doc["generations"]==2
    assert doc["seed"]==digest(folder/"seed.exe")
    keys=set("generator.omni contracts.omni 전체주소.omni generator.obc contracts.obc profile.obc spans.obc quantities.obc contrast.obc logic.obc rules.obc fields.obc join.obc order.obc relocation.obc address_id.h generated_fields.h gate_words.h 호출.bin omnis.exe".split())
    keys.update("gates_front.inc gates_net.inc readback_words.inc readback_imports.inc stage/bootstrap/lower/standalone.inc stage/seed/main.c stage/bootstrap/portable/board.inc stage/bootstrap/lower/expr_link.c stage/bootstrap/portable/board.c compiler.c doctor.obc view.obc doctor.json views.json component_ids.h".split())
    keys.update("상태원문.omni stateview.obc stateviews.json rv_fixed.inc rv64.inc rv_board.inc".split())
    keys.update("base/rv64.inc base/rv_board.inc base/stage/bootstrap/lower/expr_link.c states.inc state_read.inc rom_origins.inc 읽기원문.omni romview.obc romviews.json".split())
    if direct_address(doc):
        assert len(keys)==50
    else:
        keys.update("address_vm.c base/address_vm.c".split())
        assert len(keys)==52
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
    redirected=["rv64.inc","rv_board.inc","stage/bootstrap/lower/expr_link.c"]
    if not direct_address(doc):
        redirected.append("address_vm.c")
    for name in redirected:
        assert doc["verified"]["base/"+name]==old["verified"][name]
        changed.add(name)
    changed.update(("views.json","stateviews.json"))
    assert (DEST/"전체주소.omni").read_bytes()==(previous.DEST/"전체주소.omni").read_bytes()+b"\n"+(ROOT/"src/rom/글자배치.omni").read_bytes()
    for name,h in old["verified"].items():
        assert (doc["verified"][name]==h)==(name not in changed),name
    views=json.loads((DEST/"views.json").read_text("utf8"))
    assert len(views)==10
    views.extend(json.loads((DEST/"stateviews.json").read_text("utf8")))
    assert len(views)==(13 if direct_address(doc) else 14)
    views.extend(json.loads((DEST/"romviews.json").read_text("utf8")))
    assert len(views)==(19 if direct_address(doc) else 21)
    for i,row in enumerate(views):
        src=(DEST if row["source"].startswith("base/") else ROOT/"src")/row["source"]
        filename=row["output"]
        receipt=row["receipt"]
        assert digest(src)==row["inputHash"]
        assert receipt["sha256"]==doc["verified"][filename]
        assert receipt["bytesRead"]==src.stat().st_size and receipt["files"]==1
        assert receipt["bytesWritten"]==(DEST/filename).stat().st_size
        if i<9:
            assert receipt["sha256"]==digest(previous.DEST/filename.removeprefix("base/"))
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
