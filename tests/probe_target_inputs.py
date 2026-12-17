"""Optional clean rebuild with one leading newline in direct compiler inputs."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from check_build_inputs import ADDRESS_UNIT, BOARD_INPUTS, BOOTSTRAP_RV, CIRCUIT_INPUTS, GENERATOR_INPUTS, GENERATOR_READERS, LINK_INPUTS, PROJECT_READERS, ROOT, digest


def compare(build, other, keys):
    for key in keys:
        assert digest(build / key) == digest(other / key), key


def probe(build, work, zig, previous, readers=False, address=False, board=False, links=False, circuit=False, rv=False):
    keys = GENERATOR_INPUTS | GENERATOR_READERS | PROJECT_READERS if readers else GENERATOR_INPUTS
    if circuit:
        keys = keys | CIRCUIT_INPUTS | {"compiler/expr_link.c"}
    if links:
        keys = keys | LINK_INPUTS
    if board:
        keys = keys | BOARD_INPUTS
    if address:
        keys = keys | {ADDRESS_UNIT}
    original = {key: digest(ROOT / "src" / key) for key in keys}
    if previous:
        # The old generation rewrote these files before compiling them.
        old = json.loads((previous / "base/first/denseviews.json").read_bytes())
        copies = {row["source"]: row["output"] for row in old if row["source"] in GENERATOR_INPUTS}
        assert copies.keys() == GENERATOR_INPUTS
        for name in ("first", "second"):
            for source, target in copies.items():
                assert digest(previous / "base" / name / target) == original[source], source
        print(f"이전 조립본과 현재 원문 · {len(copies)}개, 두 세대 일치", flush=True)

    if work.is_relative_to(ROOT / "src"):
        raise ValueError("Choose a new directory outside src")
    work.mkdir()
    for script in ("build-sources.ps1", "build-pages.ps1"):
        shutil.copyfile(ROOT / script, work / script)
    shutil.copytree(ROOT / "src", work / "src", ignore=shutil.ignore_patterns("__pycache__"))
    for key in original:
        path = work / "src" / key
        path.write_bytes(b"\n" + path.read_bytes())
    if rv:
        for key in BOOTSTRAP_RV:
            path = work / "src" / key
            path.write_bytes(b"\n" + path.read_bytes())
    trial = work / "trial"
    command = ["pwsh", "-NoProfile", "-File", work / "build-sources.ps1",
               "-ZigPath", zig, "-Destination", trial]
    with (work / "build.log").open("xb") as log:
        subprocess.run(command, cwd=work, stdout=log, check=True)
    meta = json.loads((trial / "rebuild.json").read_bytes())
    assert len(meta["compiler"]) == 2 and meta["compiler"][0] == meta["compiler"][1]
    for key, before in original.items():
        assert digest(ROOT / "src" / key) == before
        assert before != meta["current"][key].lower() == digest(work / "src" / key)
    compare(build, trial, ("base/seed.exe", "base/omnis.exe", "first/omnis.exe", "second/omnis.exe", "omnis.exe"))
    if rv:
        for key in BOOTSTRAP_RV:
            assert (work / "src" / key).read_bytes() == b"\n" + (ROOT / "src" / key).read_bytes()
        assert json.loads((trial / "base/rebuild.json").read_bytes()) == json.loads((build / "base/rebuild.json").read_bytes())
        print("초기 기기 변환·고정 폭·파일 출력 원문 첫 줄 이동 후 두 세대 검증 목록 일치")
    print(f"원문 {len(original)}개 첫 줄 이동 후 재빌드 · 초기 제작기와 두 세대 실행기 일치")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="unmodified clean build")
    parser.add_argument("work", type=Path, help="new directory for the copy, build and log")
    parser.add_argument("--previous", type=Path, help="optional clean build before removing the ten rewrites")
    parser.add_argument("--zig", type=Path, default=ROOT / ".tools/zig-x86_64-windows-0.17.0/zig.exe")
    parser.add_argument("--readers", action="store_true", help="also shift the nine shared command and generator inputs")
    parser.add_argument("--address", action="store_true", help="also shift the address generator compilation unit")
    parser.add_argument("--board", action="store_true", help="also shift board, ROM and state inputs")
    parser.add_argument("--links", action="store_true", help="also shift the shared parser and host adapters")
    parser.add_argument("--circuit", action="store_true", help="also shift the circuit and wiring sources")
    parser.add_argument("--rv", action="store_true", help="also shift the three bootstrap-only RV inputs")
    args = parser.parse_args()
    probe(args.build.resolve(strict=True), args.work.resolve(), args.zig.resolve(strict=True), args.previous, args.readers, args.address, args.board, args.links, args.circuit, args.rv)
