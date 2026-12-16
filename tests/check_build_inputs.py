"""Audit the handoff between the source bootstrap and the current compiler."""
from pathlib import Path
import argparse
import json
import os
import re
import subprocess

from check_refactor import ROOT, digest, read


# These generator inputs once arrived as line-edited copies from the
# bootstrap. Even an older approved cache must not shadow current sources.
GENERATOR_INPUTS = {
    "targets/arithmetic/arithmetic_vm.inc", "targets/constants/constant_vm.inc", "targets/current/conversion_vm.inc",
    "targets/elf/header_vm.inc", "targets/frames/frames_vm.inc", "targets/profile/origin_vm.inc",
    "targets/widths/width_vm.inc", "targets/blocks/graph_vm.inc", "states/state_vm.inc", "rom/rom_vm.inc",
}


def include_map(zig, stage, meta):
    """Use the pinned preprocessor to resolve quoted headers, including nested ones.

    Keep only project paths. System headers, tool directories and personal paths
    do not belong in this report. Embedded rule bytes are checked separately.
    """
    src = ROOT / "src"
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(ROOT / ".tools/zig-cache/global"),
               ZIG_LOCAL_CACHE_DIR=str(ROOT / ".tools/zig-cache/local"))
    command = [zig, "cc", "-target", "x86_64-windows-gnu", "-mcpu=x86_64", "-O2", "-E", "-H"]
    flags = ["-std=c11", "-DOMNIS_PORTABLE=1", f"-I{stage}", *["-Isrc/" + h for h in meta["includes"]]]
    embedded = ["-std=c23", f"--embed-dir={stage}", "-Isrc", "-Isrc/bootstrap/portable"]
    result = {}
    for unit in meta["units"]:
        source = stage / unit[6:] if unit.startswith("stage:") else src / unit
        mode = embedded if unit == "assembly/data.c" else flags
        scan = subprocess.run([*command, *mode, source], cwd=ROOT, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120)
        assert scan.returncode == 0, (unit, scan.stderr[-500:])
        headers = []
        for line in scan.stderr.decode("utf8").splitlines():
            match = re.fullmatch(r"(\.+) (.+)", line)
            if not match:
                continue
            path = (ROOT / match[2]).resolve()
            if path.is_relative_to(src):
                key = path.relative_to(src).as_posix()
            elif path.is_relative_to(stage):
                key = "stage:" + path.relative_to(stage).as_posix()
            else:
                continue
            headers.append((len(match[1]), key))
        result[unit] = headers
    for unit in ("compiler/compiler.c", "stage:address_vm.c"):
        names = {key for _, key in result[unit]}
        for shared in ("gates_front.inc", "core_execute.inc", "core_ir.inc"):
            assert "compiler/" + shared in names, (unit, shared)
        assert {"seed/file_resources.inc", "seed/reader_review.inc"} <= names, unit
    # The seed, public compiler and generator share the task audit,
    # logical value inspection and garbage collector. Only the latter
    # two use packed, paged storage. Check the actual resolved paths.
    checker = "bootstrap/portable/checker.c"
    for unit in ("compiler/compiler.c", "stage:address_vm.c", checker):
        names = {key for _, key in result[unit]}
        for name in ("tasks", "task_audit", "task_responsibility", "result_at", "gc"):
            assert "seed/" + name + ".inc" in names, (unit, name)
        assert ("seed/core_execute.inc" in names) == (unit == checker)
        for name in ("dense/flat_list.inc", "pages/page_tree.inc"):
            assert (name in names) == (unit != checker), (unit, name)
    # The public query needs the scope analysis. Neither internal VM
    # should compile an additional copy of this user-facing operation.
    for unit in ("compiler/compiler.c", "stage:address_vm.c", "bootstrap/portable/checker.c"):
        names = {key for _, key in result[unit]}
        for reader_file in ("seed/reader_scopes.inc", "seed/reader_overlap.inc", "seed/reader_loops.inc"):
            assert (reader_file in names) == (unit == "compiler/compiler.c"), unit
    generator = {key for _, key in result["stage:address_vm.c"]}
    assert GENERATOR_INPUTS <= generator, GENERATOR_INPUTS - generator
    reached = set(result) | {key for rows in result.values() for _, key in rows}
    assert "stage:stage/bootstrap/lower/expr_link.c" in reached
    reached.add("compiler/expr_link.c")  # identical copy checked below
    assert set(meta["current"]) <= reached, set(meta["current"]) - reached
    return result


def check(dest, zig=None):
    meta = read(dest / "rebuild.json")
    base = dest / "base"
    inputs = read(base / "rebuild.json")["verified"]
    src = ROOT / "src"
    compiler = src / "compiler"
    files = {f.relative_to(src).as_posix() for f in compiler.rglob("*") if f.is_file()}
    files.update({
        "bootstrap/bind/layout_vm.inc", "bootstrap/bind/local_vm.h", "bootstrap/bind/source_vm.inc",
        "bootstrap/lower/flow_link.inc", "bootstrap/lower/member_names.inc", "bootstrap/lower/root_names.inc",
        "bootstrap/lower/source_rows.inc", "bootstrap/portable/layout.inc", "seed/bytecode.inc",
        "seed/core_revisions.inc", "seed/package.inc", "seed/records.inc",
        "dense/flat_list.inc", "pages/page_tree.inc", "seed/gc.inc", "seed/core_execute.inc",
        "seed/tasks.inc", "seed/task_audit.inc", "seed/task_responsibility.inc", "seed/result_at.inc",
        "seed/tree_edit.inc", "trace/emit_visits.inc",
        "trace/visits.inc", "values/compare.inc",
        "seed/file_resources.inc", "seed/reader_review.inc", "seed/reader_scopes.inc", "seed/reader_overlap.inc", "seed/reader_loops.inc", "bootstrap/portable/readback.inc", "trace/memory_budget.inc",
    })
    files.update(GENERATOR_INPUTS)
    assert set(meta["current"]) == files
    for key in files:
        assert digest(src / key) == meta["current"][key].lower(), key
    imports = set(meta["imports"])
    assert len(imports) == len(meta["imports"]) and imports <= inputs.keys()
    assert not imports.intersection({"compiler.c", "gates_front.inc", "embedded.o", "dense_vm.c",
                                     "core_execute.inc", "core_ir.inc", "rv64.inc", "dense_main.c",
                                     "dense_tasks.inc", "dense_audit.inc", "dense_responsibility.inc",
                                     "gc.inc", "result_at.inc", "flat_list.inc"})
    assert not any(key.startswith("targets/") or key in ("conversion_vm.inc", "state_vm.inc", "rom_vm.inc")
                   for key in imports)
    images = {key for key in imports if key.endswith(".obc")}
    assert images == {name + ".obc" for name in ("generator", "profile", "contracts", "quantities",
                                                 "spans", "contrast", "logic", "relocation", "doctor")}
    assert meta["host"] == inputs["omnis.exe"]
    assert meta["includes"][0] == "compiler"
    generated = {"groups_data.h", "scope_rules.h", "모으기.obc", "scope.obc",
                 "embedded.o", "omnis.exe", "stage/bootstrap/lower/expr_link.c"}
    maps = []
    for name in ("first", "second"):
        stage = dest / name
        staged = {p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()}
        assert staged == imports | generated, (name, staged ^ (imports | generated))
        for key in imports:
            assert digest(stage / key) == inputs[key] == digest(base / name / key), (name, key)
        assert digest(stage / "stage/bootstrap/lower/expr_link.c") == digest(compiler / "expr_link.c")
        assert digest(stage / "scope.obc") == meta["scope"]
        assert digest(stage / "모으기.obc") == meta["groups"]
        for unit in meta["units"]:
            assert (stage / unit[6:] if unit.startswith("stage:") else src / unit).is_file(), unit
        if zig:
            maps.append(include_map(zig, stage.resolve(), meta))
    if zig:
        assert maps[0] == maps[1], "compiler input trees differ"
        report = dest / "compiler-includes.json"
        content = json.dumps(maps[0], ensure_ascii=False, indent=2) + "\n"
        if report.exists():
            assert report.read_bytes() == content.encode(), report
        else:
            with report.open("xb") as out:
                out.write(content.encode())
        print("두 세대의 프로젝트 헤더 경로 일치 · compiler-includes.json")
    print("현재 컴파일러 · 두 세대의 조립 입력, 원문 지문, 규칙과 실행 파일 구성 대조")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("dest", type=Path)
    cli.add_argument("--zig", type=Path)
    args = cli.parse_args()
    check(args.dest.resolve(strict=True), args.zig.resolve(strict=True) if args.zig else None)
