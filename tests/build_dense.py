"""Read the direct source build. Nothing in build-dense.ps1 imports this test."""
from pathlib import Path
from hashlib import sha256
import json,os
from bootstrap_host import direct_seed, predecessor, verify_direct, archived_join
from bootstrap_host import direct_rv, host_outputs, host_view_count
from build_states import direct_address, direct_board, state_outputs, state_receipts, state_view_count
import build_rom as previous
from build_rom import ROOT,execute,digest

BASE=ROOT/"output/dense-0.23"
BUILD=Path(os.environ.get("OMNIS_DENSE_BUILD",ROOT/"build/dense129b")).resolve()
DEST=BUILD/"second"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/current"
SOURCE=INPUT/"정수변환.omni"
PROOF="62f3eb822c02fdc56129f8bbd1035d428a3ffd8644d768194d37133b181d1439"


def legacy_dense(doc):
    # Historical archives include the line-based task and storage rewrites.
    return doc["verified"].get("denseview.obc") in {
        "c6aa0d5b4747c12d8d0dbf057ec5858b8ba3fc515fba1ccfd5140810a8189865",
        "f6ecfa433f9690406919eb32607763268f3a9873ea9ffbe10a3263254cd32623",
    }


def direct_readers(doc):
    return direct_address(doc) or doc["verified"].get("denseview.obc")=="691a2f481bcdaff1399ca4d5f0e168c66db5d9ca3e589d9d233c5707bf45aa1d"


def rewritten_targets(doc):
    # The earlier archives contain generated copies of ten VM inputs.
    if legacy_dense(doc) or doc["verified"].get("denseview.obc")=="da250054db59477250745bebdac5903ac65fe54f29dd2681ef7298fd5deaa29a":
        return set("targets/arithmetic/arithmetic_vm.inc targets/constants/constant_vm.inc conversion_vm.inc targets/elf/header_vm.inc targets/frames/frames_vm.inc targets/profile/origin_vm.inc targets/widths/width_vm.inc targets/blocks/graph_vm.inc state_vm.inc rom_vm.inc".split())
    assert direct_readers(doc) or doc["verified"].get("denseview.obc")=="95999fb86461430c02e840715387ab533fc9e9da57ae0d44ddc324b6b184fa13"
    return set()


def view_count(doc, pages=False):
    """Cumulative rules, including all earlier assembly stages."""
    if direct_seed(doc):
        return 0
    if direct_address(doc):
        return state_view_count(doc, rom=True) + (4 if pages else 2)
    if direct_readers(doc):
        return 26 if pages else 24
    older = (45, 38) if legacy_dense(doc) else (37, 32)
    return older[0 if pages else 1] + len(rewritten_targets(doc))


def verify_generation(folder=BUILD):
    doc=json.loads((folder/"rebuild.json").read_text("utf8"))
    assert doc["format"]=="omnis-source-build/1" and doc["generations"]==2
    assert doc["seed"]==digest(folder/"seed.exe")
    if direct_seed(doc):
        return verify_direct(folder, doc, "dense")
    keys=set("generator.omni contracts.omni 전체주소.omni generator.obc contracts.obc profile.obc spans.obc quantities.obc contrast.obc logic.obc rules.obc fields.obc join.obc order.obc relocation.obc address_id.h generated_fields.h gate_words.h 호출.bin omnis.exe".split())
    keys.update(host_outputs(doc))
    keys.update(state_outputs(doc, rom=True))
    keys.update("prev/gates_front.inc 목록원문.omni denseview.obc denseviews.json dense_main.c".split())
    if not direct_readers(doc):
        keys.update("renew.inc dense_project.inc dense_probes.inc spans.inc contrast.inc wiring_generator.c dense_vm.c word_vm.inc".split())
    targets=rewritten_targets(doc)
    keys.update(targets)
    historical=legacy_dense(doc)
    if historical:
        keys.update("gc.inc core_execute.inc dense_tasks.inc dense_audit.inc dense_responsibility.inc result_at.inc".split())
    if direct_address(doc):
        expected=30 if direct_rv(doc) else 40
        assert len(keys)==(expected+host_view_count(doc) if direct_board(doc) else 55)
    else:
        keys.update("address_vm.c base/address_vm.c prev/address_vm.c".split())
        assert len(keys)==(72 if historical else 66)+len(targets)-(8 if direct_readers(doc) else 0)
    assert set(doc["verified"])==keys
    for p,h in doc["verified"].items():
        assert digest(folder/"first"/p)==digest(folder/"second"/p)==h,p
    assert digest(folder/"omnis.exe")==doc["verified"]["omnis.exe"]
    return doc


def verify_predecessor():
    doc=verify_generation()
    old=predecessor(previous,doc,PROOF)
    if direct_seed(doc):
        assert doc["verified"].keys()==old["verified"].keys()
        changed={k for k,h in old["verified"].items() if doc["verified"][k]!=h}
        assert changed=={"omnis.exe","host-plan.json"},changed
        return doc
    changed={"views.json","omnis.exe","gates_front.inc"}
    redirected=["gates_front.inc"]
    if not direct_address(doc):
        changed.update(("romviews.json","address_vm.c"))
        redirected.append("address_vm.c")
    for name in redirected:
        assert doc["verified"]["prev/"+name]==old["verified"][name]
    joined=DEST/"목록원문.omni"
    if direct_rv(doc):
        assert digest(joined)=="a05858f2a84e0b20acf02068845eea13dd2e43e970cbd4f0dd89a9faf4554440"
    else:
        archived_join(joined,(DEST/"읽기원문.omni").read_bytes(),
                      "8b54403474379223337211ebab50dcf556de8f48b9e228d86d0bc984932562bb")
    for name,h in old["verified"].items():
        assert (doc["verified"][name]==h)==(name not in changed),name
    views=json.loads((DEST/"views.json").read_text("utf8"))
    assert len(views)==host_view_count(doc)
    views.extend(state_receipts(DEST, doc, "stateviews.json"))
    assert len(views)==state_view_count(doc)
    views.extend(state_receipts(DEST, doc, "romviews.json"))
    assert len(views)==state_view_count(doc, rom=True)
    views.extend(json.loads((DEST/"denseviews.json").read_text("utf8")))
    assert len(views)==view_count(doc)
    for i,row in enumerate(views):
        src=(DEST if row["source"].startswith(("prev/","base/")) else ROOT/"src")/row["source"]
        filename=row["output"]
        receipt=row["receipt"]
        assert digest(src)==row["inputHash"]
        assert receipt["sha256"]==doc["verified"][filename]
        assert receipt["bytesRead"]==src.stat().st_size and receipt["files"]==1
        assert receipt["bytesWritten"]==(DEST/filename).stat().st_size
        if i < host_view_count(doc) - 1:
            assert receipt["sha256"]==digest(previous.DEST/filename.removeprefix("prev/"))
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
