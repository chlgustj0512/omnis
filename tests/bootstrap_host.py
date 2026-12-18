"""Check archived host inputs without loading the historical benchmark suites."""

import hashlib
import json
from pathlib import Path
import subprocess

PLAN_IMAGE = "6a9a0efde22234a8136f79f8375b31d15099127723a62dbeb5511139bd9bd03a"
COMMON = ["targets/current/compiler.c", "seed/main.c", "bootstrap/lower/standalone.inc",
          "bootstrap/portable/readback_words.inc", "bootstrap/portable/readback_imports.inc", "assembly/doctor.inc"]
STORAGE = {"host": [], "dense": ["dense/flat_list.inc", "dense/dense_list.inc"],
           "pages": ["dense/flat_list.inc", "pages/page_tree.inc"]}
RECEIPTS = {"doctor.obc", "inputs.obc", "doctor.json", "host-plan.json", "component_ids.h"}
BASE_FILES = set("generator.omni contracts.omni 전체주소.omni generator.obc contracts.obc profile.obc spans.obc "
                 "quantities.obc contrast.obc logic.obc rules.obc fields.obc join.obc order.obc relocation.obc "
                 "address_id.h generated_fields.h gate_words.h 호출.bin omnis.exe".split())


def plan(profile):
    return {"profile": profile, "files": COMMON + STORAGE[profile]}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def direct_seed(doc):
    files = doc["verified"]
    if not {"inputs.obc", "host-plan.json"}.intersection(files):
        return False
    assert files.get("inputs.obc") == PLAN_IMAGE, "unknown host plan"
    assert set(files) == BASE_FILES | RECEIPTS, "mixed seed assembly generations"
    for key in STORAGE:
        if files["host-plan.json"] == digest(json.dumps(plan(key), separators=(",", ":")).encode()):
            return key
    raise AssertionError("unknown host profile")


def check_plan(stage, profile):
    image = stage / "inputs.obc"
    assert digest(image.read_bytes()) == PLAN_IMAGE
    receipt = json.loads((stage / "host-plan.json").read_bytes())
    assert receipt == plan(profile)
    rows = subprocess.check_output([stage / "omnis.exe", "run", image, "조립대상"], timeout=60)
    assert json.loads(rows) == [["host", *COMMON], ["dense", *STORAGE["dense"]], ["pages", *STORAGE["pages"]]]
    for path in receipt["files"]:
        assert (Path(__file__).resolve().parents[1] / "src" / path).is_file(), path
    shadows = {p.relative_to(stage).as_posix() for p in stage.rglob("*")
               if p.is_file() and p.suffix in {".c", ".inc", ".h"}} - BASE_FILES - RECEIPTS
    assert not shadows, shadows
    return receipt


def verify_direct(folder, doc, profile):
    assert direct_seed(doc) == profile
    for generation in ("first", "second"):
        stage = folder / generation
        for path, expected in doc["verified"].items():
            assert digest((stage / path).read_bytes()) == expected, path
        check_plan(stage, profile)
    assert digest((folder / "omnis.exe").read_bytes()) == doc["verified"]["omnis.exe"]
    return doc


RV_IMAGES = {
    "view.obc": "9cca4ac47524ea55fbab4ec10100a57ae4ca41a68861a21ea3bf7a5b24f5062c",
    "denseview.obc": "74842332d0f4f7d1c164234adb0516b0cbd7bbb5743f1a155f2deb3d24a64345",
    "pageview.obc": "b946e8ff98f0da03d5ca0f676fe4669d4b7fb8aff9d2b74d1263965a63154375",
}

CIRCUIT_IMAGES = {
    "view.obc": "95bfbe1792027a22dc9ca1a5579550f0244d1d155c8210ba989af2660639593e",
    "stateview.obc": "d01776f78e2a82797daee8a944b6efa19f6436a52595ae7ffa4c7587847edf7e",
    "romview.obc": "f2b6e26ebfe2addf93e3d381f744dd00d09cc2997c368b294e12c89a3b1dc2c2",
    "denseview.obc": "72f3bf0785e8db42985f2fd463231eac334e1c0abcdecb67a3244da9555ef899",
    "pageview.obc": "2315c8ec6f1844fbc288f520788fdece153fe23e1b6770d66113df894d969517",
}

LINK_IMAGES = {
    "view.obc": "26fbb5cc7c7dd72841e4fa9357a1c8db1f2964f407ca8d9f6d394e7a7f09e4e7",
    "stateview.obc": "5845b793ff863228d1f8a53fca22592239a1799915a2528c4d92588186fe4538",
    "romview.obc": "3b2a2e73f7e71ded5c3094de9ae5a6407a15989bb26f11ce11e3dfc90b97d82a",
    "denseview.obc": "c432fef9061ad20df3ffeac40da5100a2ebc49e24bb0ce68b82101c9c48a8444",
    "pageview.obc": "24fe319bffdc622171cad8b5138a0884664be46927f1d9dad5eecb6f94ebeefc",
}


def predecessor(previous, doc, proof):
    """Keep sealed-release checks for archived builds. A fresh chain
    compares its own independently validated executables and seed."""
    old = previous.verify_generation()
    if direct_seed(doc):
        assert old["verified"]["omnis.exe"] == previous.digest(previous.BIN)
    else:
        assert previous.digest(previous.BASE / "verification.json") == proof
        assert previous.digest(previous.BASE / "omnis.exe") == previous.digest(previous.BIN)
    assert old["seed"] == doc["seed"]
    return old


def archived_join(path, prefix, suffix_hash):
    # The archived rule source is already in the combined input. Check the
    # original parts without requiring those retired files in a new checkout.
    data = path.read_bytes()
    assert data.startswith(prefix + b"\n")
    assert digest(data[len(prefix) + 1:]) == suffix_hash


def matches_generation(doc, images, stage):
    files = doc["verified"]
    present = [files[k] == value for k, value in images.items() if k in files]
    assert not any(present) or all(present), f"mixed {stage} assembly generations"
    return any(present)


def direct_rv(doc):
    if direct_seed(doc):
        return True
    if not matches_generation(doc, RV_IMAGES, "RV"):
        return False
    # The three supported prefixes end after host, dense or pages. Old
    # stages must never be hidden by a new image, even in a partial build.
    files = doc["verified"]
    present = [k for k in RV_IMAGES if k in files]
    assert present == list(RV_IMAGES)[:len(present)], "mixed RV assembly generations"
    retired = {"stateview.obc", "romview.obc", "stateviews.json", "romviews.json",
               "상태원문.omni", "읽기원문.omni", "rv64.inc", "rv_fixed.inc", "base/rv64.inc",
               "stage/bootstrap/lower/expr_link.c", "base/stage/bootstrap/lower/expr_link.c"}
    assert retired.isdisjoint(files), "mixed RV assembly generations"
    return True


def direct_circuit(doc):
    return direct_rv(doc) or matches_generation(doc, CIRCUIT_IMAGES, "circuit")


def direct_links(doc):
    return direct_circuit(doc) or matches_generation(doc, LINK_IMAGES, "link")


def host_view_count(doc):
    if direct_seed(doc):
        return 0
    if direct_rv(doc):
        return 3
    if direct_circuit(doc):
        return 4
    return 8 if direct_links(doc) else 10


def host_outputs(doc):
    if direct_seed(doc):
        return RECEIPTS.copy()
    paths = {
        "gates_front.inc", "gates_net.inc", "stage/bootstrap/lower/standalone.inc", "stage/seed/main.c",
        "stage/bootstrap/portable/board.inc", "stage/bootstrap/lower/expr_link.c",
        "stage/bootstrap/portable/board.c", "compiler.c",
    }
    if direct_circuit(doc):
        paths -= {"gates_net.inc", "stage/seed/main.c",
                  "stage/bootstrap/portable/board.c", "stage/bootstrap/portable/board.inc"}
    if direct_rv(doc):
        paths.remove("stage/bootstrap/lower/expr_link.c")
    if not direct_links(doc):
        paths.update({"readback_words.inc", "readback_imports.inc"})
    assert len(paths) == host_view_count(doc)
    return paths | {"doctor.obc", "view.obc", "doctor.json", "views.json", "component_ids.h"}
