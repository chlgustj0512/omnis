"""Read the direct source build. Nothing in build-pages.ps1 imports this test."""
from pathlib import Path
from hashlib import sha256
import json,os
from build_states import direct_address
import build_dense as previous
from build_dense import ROOT,execute,digest

BASE=ROOT/"output/pages-0.23"
BUILD=Path(os.environ.get("OMNIS_PAGES_BUILD",ROOT/"build/pages130b")).resolve()
DEST=BUILD/"second"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/current"
SOURCE=INPUT/"정수변환.omni"
PROOF="39760dbc9432787681450bff572569a7a443786f194acf4fd24751c951276b70"


def verify_generation(folder=BUILD):
    doc=json.loads((folder/"rebuild.json").read_text("utf8"))
    assert doc["format"]=="omnis-source-build/1" and doc["generations"]==2
    assert doc["seed"]==digest(folder/"seed.exe")
    keys=set("generator.omni contracts.omni 전체주소.omni generator.obc contracts.obc profile.obc spans.obc quantities.obc contrast.obc logic.obc rules.obc fields.obc join.obc order.obc relocation.obc address_id.h generated_fields.h gate_words.h 호출.bin omnis.exe".split())
    keys.update("gates_front.inc gates_net.inc readback_words.inc readback_imports.inc stage/bootstrap/lower/standalone.inc stage/seed/main.c stage/bootstrap/portable/board.inc stage/bootstrap/lower/expr_link.c stage/bootstrap/portable/board.c compiler.c doctor.obc view.obc doctor.json views.json component_ids.h".split())
    keys.update("상태원문.omni stateview.obc stateviews.json rv_fixed.inc rv64.inc rv_board.inc".split())
    keys.update("base/rv64.inc base/rv_board.inc base/stage/bootstrap/lower/expr_link.c states.inc state_read.inc rom_origins.inc 읽기원문.omni romview.obc romviews.json".split())
    keys.update("prev/gates_front.inc 목록원문.omni denseview.obc denseviews.json dense_main.c".split())
    if not previous.direct_readers(doc):
        keys.update("renew.inc dense_project.inc dense_probes.inc spans.inc contrast.inc wiring_generator.c dense_vm.c word_vm.inc".split())
    keys.update("묶음원문.omni pageview.obc pageviews.json prior20/gates_front.inc prior20/dense_main.c".split())
    if previous.direct_readers(doc):
        if not direct_address(doc):
            assert doc["verified"]["pageview.obc"]=="78eaf832ee38fe511da51f7ea58b4172defd47ca7a42ff8d91079237c8425935"
    else:
        keys.update("prior20/dense_vm.c prior20/wiring_generator.c prior20/word_vm.inc".split())
    targets=previous.rewritten_targets(doc)
    keys.update(targets)
    historical=previous.legacy_dense(doc)
    if historical:
        keys.update("gc.inc core_execute.inc dense_tasks.inc dense_audit.inc dense_responsibility.inc result_at.inc flat_list.inc prior20/gc.inc".split())
    if direct_address(doc):
        assert len(keys)==60
    else:
        keys.update("address_vm.c base/address_vm.c prev/address_vm.c".split())
        assert len(keys)==(82 if historical else 74)+len(targets)-(11 if previous.direct_readers(doc) else 0)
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
    redirections={v[8:] for v in doc["verified"] if v.startswith("prior20/")}
    changed={"denseviews.json","omnis.exe",*redirections}
    for name in redirections:
        assert doc["verified"]["prior20/"+name]==old["verified"][name]
    assert (DEST/"묶음원문.omni").read_bytes()==(DEST/"목록원문.omni").read_bytes()+b"\n"+(ROOT/"src/pages/묶음조립.omni").read_bytes()
    for name,h in old["verified"].items():
        assert (doc["verified"][name]==h)==(name not in changed),name
    views=json.loads((DEST/"views.json").read_text("utf8"))
    assert len(views)==10
    views.extend(json.loads((DEST/"stateviews.json").read_text("utf8")))
    assert len(views)==(13 if direct_address(doc) else 14)
    views.extend(json.loads((DEST/"romviews.json").read_text("utf8")))
    assert len(views)==(19 if direct_address(doc) else 21)
    views.extend(json.loads((DEST/"denseviews.json").read_text("utf8")))
    assert len(views)==previous.view_count(doc)
    views.extend(json.loads((DEST/"pageviews.json").read_text("utf8")))
    assert len(views)==previous.view_count(doc, pages=True)
    for i,row in enumerate(views):
        src=(DEST if row["source"].startswith(("prev/","base/","prior20/")) else ROOT/"src")/row["source"]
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
