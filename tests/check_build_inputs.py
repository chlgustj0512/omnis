"""Audit the handoff between the source bootstrap and the current compiler."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest, read, run


IMAGES = {name + ".obc" for name in ("generator", "profile", "contracts", "quantities",
                                    "spans", "contrast", "logic", "relocation", "doctor")}
CLI_IMAGES = {"모으기.obc", "scope.obc"}
BOOTSTRAP_FILES = IMAGES | {"address_id.h", "component_ids.h", "gate_words.h", "generated_fields.h"}
SOURCE_RULES = {"generator.obc", "contracts.obc", "doctor.obc", "component_ids.h"}


# These generator inputs once arrived as line-edited copies from the
# bootstrap. Even an older approved cache must not shadow current sources.
GENERATOR_INPUTS = {
    "targets/arithmetic/arithmetic_vm.inc", "targets/constants/constant_vm.inc", "targets/current/conversion_vm.inc",
    "targets/elf/header_vm.inc", "targets/frames/frames_vm.inc", "targets/profile/origin_vm.inc",
    "targets/widths/width_vm.inc", "targets/blocks/graph_vm.inc", "states/state_vm.inc", "rom/rom_vm.inc",
}


ADDRESS_UNIT = "targets/current/address_vm.c"
# Each bootstrap and current consumer must resolve these sources exactly once.
SHARED_FRONTEND = (
    "seed/words.inc", "seed/expression_nodes.inc", "seed/arguments.inc",
    "seed/expressions.inc", "seed/text_call.inc", "seed/binding_types.inc", "seed/expression_types.inc",
)
HOST_LINK_INPUTS = {
    "bootstrap/lower/statement_words.inc", "bootstrap/portable/readback.inc", "bootstrap/portable/go.inc",
    "bootstrap/portable/readback_words.inc", "bootstrap/portable/readback_imports.inc",
}
LINK_INPUTS = HOST_LINK_INPUTS | {"seed/imports.inc"}
CIRCUIT_INPUTS = {
    "bootstrap/portable/board.c", "bootstrap/portable/board.inc", "bootstrap/portable/gates_seed.h",
    "bootstrap/portable/wiring_host.inc", "bootstrap/portable/gates.inc", "seed/circuit.inc",
}
# Bootstrap-only sources must not replace the live target or expression linker.
BOOTSTRAP_RV = {"targets/current/rv64.inc", "targets/current/rv_fixed.inc", "bootstrap/lower/expr_link.c"}
BOARD_INPUTS = {
    "targets/current/rv_board.inc", "targets/profile/origins.inc", "states/states.inc",
    "states/state_read.inc", "rom/rom_image.inc", "rom/rom_emit.inc",
}

# Generated list readers must never intercept source-relative includes.
# Track both sides independently: the private generator has its own heap.
PROJECT_READERS = {
    "bootstrap/portable/renew.inc", "bootstrap/portable/project_items.inc", "bootstrap/portable/probes.inc",
    "bootstrap/portable/spans.inc", "bootstrap/portable/contrast.inc",
}
GENERATOR_READERS = {
    "bootstrap/portable/wiring_generator.c", "bootstrap/portable/generator.c",
    "bootstrap/lower/generator_vm.c", "bootstrap/lower/word_vm.inc",
}


def project_path(path, stage):
    path = (ROOT / path).resolve()
    if path.is_relative_to(ROOT / "src"):
        return path.relative_to(ROOT / "src").as_posix()
    if path.is_relative_to(stage):
        return "stage:" + path.relative_to(stage).as_posix()
    return None


def dependencies(path, stage):
    """Read a single Zig -MT omnis rule, including #embed files missing from -H."""
    target, sep, rule = path.read_text(encoding="utf8").partition(":")
    assert sep and target == "omnis", path
    rule = rule.replace("\\\n", " ")
    result = set()
    # Clang emits forward slashes for Windows depfiles, backslash escapes
    # spaces and #, and doubles $ for Make. Never persist absolute paths.
    # Only ASCII make separators split paths. Unicode whitespace is literal.
    for word in re.findall(r"(?:\\[ \t#]|[^ \t\r\n])+", rule):
        name = re.sub(r"\\([ \t#])", r"\1", word).replace("$$", "$")
        key = project_path(name, stage)
        if key:
            result.add(key)
    return result


def inventory(stage, meta, trees, inputs):
    """Reverse index of direct compile inputs, with one digest per project file."""
    imports = {"stage:" + f for f in meta["imports"]}
    entries = {}
    for unit, rows in trees.items():
        expected = {unit} | {path for _, path in rows}
        if unit == "assembly/data.c":
            expected.update("stage:" + file for file in IMAGES)
        if unit == "compiler/compiler.c":
            expected.update("stage:" + file for file in CLI_IMAGES)
        assert inputs[unit] == expected, (unit, sorted(inputs[unit] ^ expected))
        for key in sorted(expected):
            if key not in entries:
                if key.startswith("stage:"):
                    path = stage / key[6:]
                    origin = "bootstrap" if key in imports else "staged"
                else:
                    path, origin = ROOT / "src" / key, "source"
                entries[key] = {"origin": origin, "sha256": digest(path), "units": []}
            entries[key]["units"].append(unit)
    assert imports <= entries.keys(), sorted(imports - entries.keys())
    return {"format": "omnis-compiler-inputs/1", "files": dict(sorted(entries.items()))}


def verify_report(path, data):
    expected = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()
    if path.exists():
        assert path.read_bytes() == expected, path
    else:
        with path.open("xb") as out:
            out.write(expected)


def runner_flags(stage, meta):
    return ["-std=c23", f"--embed-dir={stage}", "-DOMNIS_PORTABLE=1", "-DOMNIS_SOURCE_COMPILER=1",
            f'-DOM_GROUPS_DIGEST="{meta["groups"]}"', f'-DOM_SCOPE_DIGEST="{meta["scope"]}"',
            f"-I{stage}", *["-Isrc/" + h for h in meta["includes"]]]


def include_map(zig, stage, meta):
    """Use the pinned preprocessor to resolve quoted headers, including nested ones.

    Keep only project paths. System headers, tool directories and personal paths
    do not belong in this report. Embedded rule bytes are checked separately.
    """
    src = ROOT / "src"
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(ROOT / ".tools/zig-cache/global"),
               ZIG_LOCAL_CACHE_DIR=str(ROOT / ".tools/zig-cache/local"))
    command = [zig, "cc", "-target", "x86_64-windows-gnu", "-mcpu=x86_64", "-O2", "-E", "-H"]
    flags = runner_flags(stage, meta)
    embedded = ["-std=c23", f"--embed-dir={stage}", "-Isrc", "-Isrc/bootstrap/portable"]
    result, inputs = {}, {}
    for unit in meta["units"]:
        source = stage / unit[6:] if unit.startswith("stage:") else src / unit
        mode = embedded if unit == "assembly/data.c" else flags
        with TemporaryDirectory() as folder:
            depfile = Path(folder) / "inputs.d"
            scan = subprocess.run([*command, *mode, "-MMD", "-MT", "omnis", "-MF", depfile, source],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120)
            assert scan.returncode == 0, (unit, scan.stderr[-500:])
            inputs[unit] = dependencies(depfile, stage)
        headers = []
        for line in scan.stderr.decode("utf8").replace("\r\n", "\n").split("\n"):
            match = re.fullmatch(r"(\.+) (.+)", line)
            if not match:
                continue
            key = project_path(match[2], stage)
            if key:
                headers.append((len(match[1]), key))
        result[unit] = headers
    for unit in ("compiler/compiler.c", ADDRESS_UNIT):
        names = {key for _, key in result[unit]}
        for shared in ("gates_front.inc", "core_execute.inc", "core_ir.inc"):
            assert "compiler/" + shared in names, (unit, shared)
        assert {"seed/file_resources.inc", "seed/file_read_windows.inc",
                "seed/reader_review.inc", "seed/fold_file.inc"} <= names, unit
        assert ("trace/memory_cli.inc" in names) == (unit == "compiler/compiler.c"), unit
        assert ("compiler/front/entry_contract.inc" in names) == (unit == "compiler/compiler.c"), unit
        assert ("compiler/front/linked_value.inc" in names) == (unit == "compiler/compiler.c"), unit
        assert ("compiler/front/task_review.inc" in names) == (unit == "compiler/compiler.c"), unit
        assert ("compiler/front/type_origins.inc" in names) == (unit == "compiler/compiler.c"), unit
    for unit, rows in result.items():
        paths = [key for _, key in rows]
        for files, consumer in ((PROJECT_READERS, "compiler/compiler.c"), (GENERATOR_READERS, ADDRESS_UNIT)):
            for key in files:
                assert paths.count(key) == int(unit == consumer), (unit, key)
    # The seed, public compiler and generator share the task audit,
    # logical value inspection and garbage collector. Only the latter
    # two use packed, paged storage. Check the actual resolved paths.
    checker = "bootstrap/portable/checker.c"
    for unit in ("compiler/compiler.c", ADDRESS_UNIT, checker):
        names = {key for _, key in result[unit]}
        assert "seed/upgrade_review.inc" in names, unit
        assert "seed/imports.inc" in names, unit
        expected_host = HOST_LINK_INPUTS if unit == "compiler/compiler.c" else set()
        assert names & HOST_LINK_INPUTS == expected_host, (unit, names & HOST_LINK_INPUTS)
        if unit == "compiler/compiler.c":
            assert BOARD_INPUTS <= names, BOARD_INPUTS - names
        else:
            assert not names & BOARD_INPUTS, (unit, names & BOARD_INPUTS)
        assert "states/ram_emit.inc" not in names, unit
        assert ("compiler/front/upgrade_contracts.inc" in names) == (unit == "compiler/compiler.c"), unit
        for name in ("tasks", "task_audit", "task_responsibility", "result_at", "gc",
                     "result_flow", "result_owners", "result_rules", "record_results"):
            assert "seed/" + name + ".inc" in names, (unit, name)
        assert ("seed/core_execute.inc" in names) == (unit == checker)
        assert ("compiler/frame_plan.inc" in names) == (unit != checker)
        for name in ("dense/flat_list.inc", "pages/page_tree.inc"):
            assert (name in names) == (unit != checker), (unit, name)
    # The public query needs the scope analysis. Neither internal VM
    # should compile an additional copy of this user-facing operation.
    for unit in ("compiler/compiler.c", ADDRESS_UNIT, "bootstrap/portable/checker.c"):
        names = {key for _, key in result[unit]}
        for shared in (*SHARED_FRONTEND, "seed/ons_json.inc", "ir/operations.inc", "ir/lower.inc",
                       "ir/verify.inc", "ir/frame_roots.inc"):
            assert sum(key == shared for _, key in result[unit]) == 1, (unit, shared)
        assert "ir/instructions.inc" in names, unit
        assert ("targets/virt/entry_inputs.inc" in names) == (unit == "compiler/compiler.c"), unit
        # Preflight and publication now run beside the only live row parser.
        for key in ("stream/transform_contract.inc", "stream/transform.inc"):
            assert sum(item == key for _, item in result[unit]) == int(unit == ADDRESS_UNIT), (unit, key)
        for key in ("compiler/front/fold_pace.inc", "compiler/front/row_review.inc", "seed/fold_rows.inc",
                    "seed/fold_files.inc", "compiler/front/driver_contract.inc"):
            assert (key in names) == (unit == ADDRESS_UNIT), (unit, key)
        for key in ("compiler/front/pace_clock.inc", "compiler/front/cooperate.inc",
                    "compiler/front/turns.inc", "compiler/front/worker_team.inc"):
            assert (key in names) == (unit != "bootstrap/portable/checker.c"), unit
        for key in ("compiler/front/blocks.inc", "compiler/front/block_timer.inc"):
            assert (key in names) == (unit == "compiler/compiler.c"), unit
        for reader_file in ("seed/reader_scopes.inc", "seed/reader_overlap.inc", "seed/reader_loops.inc",
                            "seed/reader_limits.inc"):
            assert (reader_file in names) == (unit == "compiler/compiler.c"), unit
    generator = {key for _, key in result[ADDRESS_UNIT]}
    assert GENERATOR_INPUTS <= generator, GENERATOR_INPUTS - generator
    reached = set(result) | {key for rows in result.values() for _, key in rows}
    for unit, rows in result.items():
        names = [key for _, key in rows]
        for key in CIRCUIT_INPUTS | {"compiler/expr_link.c", "ir/expr_plan.inc"}:
            expected = unit == "compiler/compiler.c" or (
                key == "seed/circuit.inc" and unit in (ADDRESS_UNIT, checker))
            assert names.count(key) == int(expected), (unit, key, names.count(key))
    assert BOOTSTRAP_RV.isdisjoint(reached), BOOTSTRAP_RV & reached
    assert "compiler/rv64.inc" in reached
    report = inventory(stage, meta, result, inputs)
    verify_sources(meta, report["files"])
    return result, report


def verify_sources(meta, entries):
    # A complete union alone cannot detect a header reported for the wrong
    # consumer. Compare the seven sets and hashes to the independent -H / -MMD scan.
    expected = {unit: [] for unit in meta["units"]}
    current, staged = {}, {}
    for key, row in entries.items():
        target = current if row["origin"] == "source" else staged
        target[key.removeprefix("stage:")] = row["sha256"]
        for unit in row["units"]:
            expected[unit].append(key)
    for name, want in (("current", current), ("staged", staged)):
        actual = {key: value.lower() for key, value in meta[name].items()}
        assert actual.keys() == want.keys(), (name, sorted(actual.keys() ^ want.keys()))
        for key, value in want.items():
            assert actual[key] == value, (name, key)
    assert meta["dependencies"].keys() == expected.keys()
    for unit, keys in expected.items():
        assert meta["dependencies"][unit] == sorted(keys, key=lambda key: key.encode("utf-16-be")), unit


def check_bootstrap(meta, inputs):
    # Two valid archives may share both the compiler and the imported files.
    # Bind this audit to the complete generation used by build-sources.ps1.
    pairs = "\n".join(f"{key}={inputs[key]}" for key in sorted(inputs, key=lambda k: k.encode("utf-16-be")))
    assert hashlib.sha256(pairs.encode("utf8")).hexdigest() == meta["bootstrap"], "wrong bootstrap manifest"
    src = ROOT / "src"
    approved = (src / "assembly/approved-bases.sha256").read_text(encoding="ascii").splitlines()
    assert all(re.fullmatch(r"[a-f0-9]{64}", key) for key in approved)
    assert len(approved) == len(set(approved)) and meta["bootstrap"] in approved, "unapproved bootstrap"


def check_rule_inputs(dest):
    # Interleave a competing writer at the two actual tool calls, without a timing race.
    with TemporaryDirectory(dir=dest) as tmp:
        home = Path(tmp)
        files = {"app.omapp": "omnis-inputs/1\r\nsource main.omni\r\nmodule Calc sub.omni\r\n",
                 "main.omni": "1 function main\n1-1 output integer\n1-2 return Calc::answer()\n",
                 "sub.omni": "2 function answer\n2-1 output integer\n2-2 return 1\n"}
        for name, text in files.items():
            (home / name).write_bytes(text.encode("utf-8-sig"))
        script = home / "build.ps1"
        script.write_text("""param($Rules,$Compiler)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
. $Rules
$source=$PSScriptRoot
$record=[ordered]@{}
function Invoke-CompetingWrite {
    $names=if ($args[0] -eq 'read-source') { 'app.omapp' } else { 'app.omapp','main.omni','sub.omni' }
    foreach ($name in $names) {
        try { [IO.File]::Open((Join-Path $source $name),'Open','Write','ReadWrite').Dispose() }
        catch [IO.IOException] { if (($_.Exception.HResult -band 65535) -eq 32) { continue }; throw }
        throw "unprotected $name"
    }
    & $Compiler @args
}
New-OmnisProgram Invoke-CompetingWrite $source $record first app.omapp
$record | ConvertTo-Json -Compress
$part=Join-Path $source 'sub.omni'
[IO.File]::AppendAllText($part,[char]10)
try { New-OmnisProgram $Compiler $source $record second sub.omni; throw 'replaced shared input' }
catch { if ($_.Exception.Message -cne 'E_RULE_INPUT sub.omni') { throw } }
[IO.File]::Open($part,'Open','ReadWrite','None').Dispose()
""", encoding="utf8")
        expected = {name: digest(home / name).upper() for name in files}
        exe = dest / "omnis.exe"
        result = run("pwsh", "-NoProfile", "-NonInteractive", "-File", script,
                     ROOT / "src/assembly/source-rules.ps1", exe)
        assert json.loads(result) == expected and not (home / "second.obc").exists()
        assert run(exe, "run", home / "first.obc", "main") == "1"


def read_headers(stage):
    return [[f, (stage / f).read_bytes().decode("utf8")] for f in
            ("component_ids.h", "address_id.h", "gate_words.h", "generated_fields.h")]


def check_header_write(dest, headers, *, bootstrap=False):
    # A bad final header used to leave three files in a failed stage.
    # Exercise the actual host writer with independently altered results.
    with TemporaryDirectory(dir=dest) as tmp:
        home = Path(tmp)
        script, data, output = home / "write.ps1", home / "headers.json", home / "stage"
        output.mkdir()
        data.write_text(json.dumps(headers), encoding="utf8")
        control = home / "valid"
        control.mkdir()
        script.write_text("""param($Rules,$Data,$Stage,$Control,[switch]$Bootstrap)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
. $Rules
foreach ($fault in 'content','duplicate','missing') {
    $rows=Get-Content -LiteralPath $Data -Raw | ConvertFrom-Json -NoEnumerate
    if ($fault -eq 'content') { $rows[-1][1]+='x' }
    if ($fault -eq 'duplicate') { $rows[-1]=$rows[0] }
    if ($fault -eq 'missing') { $rows=$rows[0..2] }
    try { Write-OmnisHeaders $Stage $rows -Bootstrap:$Bootstrap; throw "accepted $fault" }
    catch { if (!$_.Exception.Message.StartsWith('E_BOARD_TABLE')) { throw } }
    if (Get-ChildItem -LiteralPath $Stage -Force) { throw "partial write for $fault" }
}
$rows=Get-Content -LiteralPath $Data -Raw | ConvertFrom-Json -NoEnumerate
$pins=if ($Bootstrap) { $omnisTablePins.Bootstrap } else { $omnisTablePins.Current }
$last=$rows[-1][0]
$approved=$pins[$last]
$pins[$last]=$approved.Insert(10,[char]0x200B)
try { Write-OmnisHeaders $Stage $rows -Bootstrap:$Bootstrap; throw 'accepted invisible character' }
catch { if ($_.Exception.Message -cne "E_TABLE_POLICY $last") { throw } }
finally { $pins[$last]=$approved }
Write-OmnisHeaders $Control $rows -Bootstrap:$Bootstrap
""", encoding="utf8")
        run("pwsh", "-NoProfile", "-NonInteractive", "-File", script,
            ROOT / "src/assembly/source-rules.ps1", data, output, control, *(["-Bootstrap"] if bootstrap else []))
        assert not list(output.iterdir())
        assert {p.name: p.read_bytes() for p in control.iterdir()} == {
            name: text.encode("utf8") for name, text in headers}


def check_source_rules(dest, meta, inputs, src):
    if "bridge" in meta:
        bridge = meta["bridge"]
        assert set(bridge["imports"]) == BOOTSTRAP_FILES
        assert digest(dest / "bridge/omnis.exe") == bridge["compiler"].lower()
        assert bridge["staged"].keys() == BOOTSTRAP_FILES | CLI_IMAGES
        for file, identity in bridge["staged"].items():
            assert digest(dest / "bridge" / file) == identity.lower()
            if file in BOOTSTRAP_FILES:
                assert identity.lower() == inputs[file]
    rules = meta["renew"]
    if "programs" in rules:
        # The current compiler must not read the bootstrap component list.
        expected = {"assembly/현재구성.omni"}
        programs = rules["programs"]
        expected_plan = {
            "profile": "bootstrap/lower/실행규격.omni", "spans": "bootstrap/원문구간.omni",
            "quantities": "tools/수량근거.omni", "contrast": "bootstrap/구별입력.omni",
            "logic": "bootstrap/wiring/회로출력.omni", "relocation": "주소.omapp",
            "doctor": "assembly/상태판정.omni", "rules": "bootstrap/gates/회로규칙.omni",
            "fields": "targets/rv64/명령배치.omni",
            "모으기": "stdlib/groups/모으기.omni", "scope": "values/관찰범위.omni",
        }
        assert list(programs.items()) == [("tables", "기기표.omapp"), *expected_plan.items()]
        expected.update(programs.values())
        expected.update({"assembly/기기표.omni", "assembly/제작표.omni"})
        # Recover the address input order independently from the original board plan.
        order = json.loads(run(dest / "omnis.exe", "run", src / "targets/current/대상목록.omni", "대상목록"))
        paths = ["targets/" + p for p in order] + ["states/상태경로.omni", "rom/글자배치.omni"]
        assert (src / "주소.omapp").read_text(encoding="utf8").splitlines() == (
            ["omnis-inputs/1"] + ["원문 " + path for path in paths])
        expected.update(paths)
    else:
        expected = {"assembly.omapp", "assembly/현재구성.omni", "rom/구성검사.omni"}
    assert set(rules["manifest"]) == expected
    for file, expected in rules["manifest"].items():
        assert digest(src / file) == expected.lower()
    report = rules["receipt"]
    assert report["format"] == "omnis-rebuild-sources/1" and report["passes"] == 2
    assert set(report["files"]) == {"첫조립.obc", "조립.obc", "generator.obc", "contracts.obc"}
    # Read the actual plans back, including the overlapping inputs of the two compilers.
    for name in ("first", "second"):
        exe = dest / name / "omnis.exe"
        parts = dest / (name + "-parts")
        assert {p.name for p in parts.iterdir()} == report["files"].keys()
        for file, expected in report["files"].items():
            assert digest(parts / file) == expected
        order = [json.loads(run(exe, "run", parts / image, fn)) for image, fn in (
            ("첫조립.obc", "첫목록"), ("조립.obc", "생성기목록"), ("조립.obc", "검사기목록"))]
        assert order == report["order"] and list(map(len, order)) == report["plans"]
        builtins = json.loads(run(exe, "builtins"))
        for file in ("generator.obc", "contracts.obc"):
            assert builtins[file] == report["files"][file] == digest(dest / name / file)
        if "programs" in rules:
            stage = dest / name
            items = json.loads(run(exe, "doctor", "--json"))["items"]
            assert {item["file"] for item in items} == IMAGES
            tables = stage / "tables.obc"
            assert digest(tables) == rules["tables"]
            assert json.loads(run(exe, "run", tables, "제작목록")) == [list(row) for row in expected_plan.items()]
            # Check the source table against the running image and actual files,
            # including doctor itself. A duplicate in place of a component must fail.
            observed = [[i["file"], str((stage / i["file"]).stat().st_size), digest(stage / i["file"])]
                        for i in items]
            for item, (_, size, sha) in zip(items, observed, strict=True):
                assert item["actualSha256"] == item["expectedSha256"] == sha
                assert item["actualBytes"] == item["expectedBytes"] == int(size)
            assert json.loads(run(exe, "run", tables, "구성입력")) == [
                [i["file"], i["label"], str(i["actualBytes"]), i["actualSha256"]] for i in items]
            materials = ["rules.obc", "fields.obc"]
            assert json.loads(run(exe, "run", tables, "표재료")) == materials
            extra = [[f, str((stage / f).stat().st_size), digest(stage / f)] for f in materials]
            headers = read_headers(stage)

            def bundle(rows):
                return json.loads(run(exe, "run", tables, "제작표", "--arg", json.dumps(observed),
                                      "--arg", json.dumps(rows)))

            assert bundle(extra) == headers
            assert bundle(extra[::-1]) == headers
            assert bundle([extra[0], extra[0]]) == [["E_COMPONENT_SOURCE fields.obc"]]
            assert bundle([extra[0], [*extra[1][:2], "invalid"]]) == [["E_TABLE_HASH"]]
            if name == "second":
                check_header_write(dest, headers)
                check_rule_inputs(dest)
            # Windows writes CRLF to the console. Keep the program's final
            # LF and remove only the extra newline printed by the run command.
            header = subprocess.run([exe, "run", tables, "구성표", "--arg", json.dumps(observed)],
                                    check=True, capture_output=True, encoding="utf8")
            assert not header.stderr and header.stdout.endswith("\n\n")
            assert header.stdout[:-1].encode() == (stage / "component_ids.h").read_bytes()
            observed[-1] = observed[0]
            assert run(exe, "run", tables, "구성표", "--arg", json.dumps(observed)) == (
                "E_COMPONENT_SOURCE " + items[-1]["file"])
            assert bundle(extra) == [["E_COMPONENT_SOURCE " + items[-1]["file"]]]
            for image, header in (("rules", "gate_words.h"), ("fields", "generated_fields.h"),
                                  ("relocation", "address_id.h")):
                identity = digest(stage / (image + ".obc"))
                assert f'"{identity}"' in (stage / header).read_text(encoding="utf8").splitlines()[0]
            for file in ("fields.obc", "rules.obc"):
                assert digest(stage / file) == digest(dest / "first" / file)
    paths = {"lower/첫조립.omni"}.union(*report["order"])
    assert paths == report["inputs"].keys() and len(paths) == report["sources"]
    for path in paths:
        source = (src / "bootstrap" / path).resolve(strict=True)
        assert source.relative_to(src / "bootstrap").as_posix() == path
        assert digest(source) == report["inputs"][path]
    print(f"원문 제작 · {len(paths)}개 원문과 두 세대의 조립 순서, 내장 생성기·검사기 일치")


def check_input_plan(dest, meta, base, zig):
    plan = meta["inputPlan"]
    source = "assembly/컴파일입력.omni"
    assert plan["manifest"] == {source: digest(ROOT / "src" / source).upper()}
    stages = (["bridge"] if "bridge" in meta else []) + ["first", "second"]
    assert list(plan["images"]) == stages
    expected = [meta["units"][:-1], ["assembly/data.c"], meta["includes"]]
    assert meta["units"][-1] == "assembly/data.c"
    # The bridge uses the historical compiler's bytecode dialect. Replay each
    # plan with its actual producer, including a single approved start image.
    previous = dest / "start.exe"
    for stage in stages:
        if stage == "bridge" or "renew" not in meta:
            previous = base / ("first" if stage == "bridge" else stage) / "omnis.exe"
        reader = dest / stage / "input-reader.obc"
        assert digest(reader) == plan["images"][stage].lower()
        producer = previous
        assert json.loads(run(producer, "run", reader, "컴파일목록")) == expected
        previous = dest / stage / "omnis.exe"
    if not zig:
        return

    # Use real header names as the oracle. Neither parser gets to choose how
    # the compiler escaped them or which Unicode spaces separate filenames.
    with TemporaryDirectory(dir=dest) as directory:
        home = Path(directory).resolve()
        names = ["한 글#$'.h", "a\u00a0b.h", "c\u3000d.h", "e\u2028f.h"]
        for name in names:
            (home / name).write_bytes(b"\n")
        unit = home / "names.c"
        unit.write_bytes("".join(f'#include "{name}"\n' for name in names).encode())
        rule, extra, out = home / "unit.d", home / "tail.d", home / "paths"
        env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(ROOT / ".tools/zig-cache/global"),
                   ZIG_LOCAL_CACHE_DIR=str(ROOT / ".tools/zig-cache/local"))
        subprocess.run([zig, "cc", "-MM", "-MT", "omnis", "-MF", rule, unit],
                       env=env, check=True, timeout=120)
        assert dependencies(rule, home) == {"stage:" + p for p in [unit.name, *names]}
        args = [producer, "fold-files", reader, "의존시작", "의존누적", "의존완료",
                "--read-file", rule, "--read-file", extra, "--write-text", out]
        # Split an escape pair between 512-byte reads.
        prefix = b"omnis: " + b"a"*504
        extra.write_bytes(prefix + b"\\ b \\\n c$$d\n")
        receipt = json.loads(run(*args))
        expected = "".join((home / p).as_posix() + "\n" for p in [unit.name, *names])
        assert out.read_bytes() == (expected + "\n" + "a"*504 + " b\nc$d\n\n").encode()
        assert receipt["files"] == 2 and receipt["sha256"] == digest(out)
        out.unlink()
        for malformed in (b"", b"other: a\n", b"omnis: a \\\n", b"omnis: a\nomnis: b\n"):
            extra.write_bytes(malformed)
            failed = subprocess.run(args, capture_output=True, timeout=30)
            assert failed.returncode == 1 and not out.exists()
            error = json.loads(failed.stdout)
            assert (error["file"], error["error"]) == (2, "E_INPUT_RULE")


def check(dest, zig=None, prepared=None, compiler_input=None):
    meta = read(dest / "rebuild.json")
    base = prepared if prepared else dest / "base"
    src = ROOT / "src"
    if compiler_input:
        assert not prepared and not base.exists() and not (dest / "bridge").exists()
        assert "bridge" not in meta and "bootstrap" not in meta and "programs" in meta["renew"]
        approved = (src / "assembly/approved-compilers.sha256").read_text(encoding="ascii").splitlines()
        assert digest(dest / "start.exe") == digest(compiler_input) == meta["host"] in approved
        inputs = {"omnis.exe": meta["host"]}
    else:
        inputs = read(base / "rebuild.json")["verified"]
        check_bootstrap(meta, inputs)
        if not prepared:
            # The manifest and header builder stay in the bootstrap. Older
            # approved caches need neither of these intermediate programs.
            stage = base / "first"
            for tool in ("components.obc", "headers.obc"):
                assert (stage / tool).read_bytes() == (base / "second" / tool).read_bytes()
            rows = json.loads(run(stage / "omnis.exe", "run", stage / "components.obc", "구성목록"))
            parts = read(stage / "doctor.json")["items"]
            assert {i["file"] for i in parts} == IMAGES and parts[-1]["file"] == "doctor.obc"
            assert rows == [[i["file"], i["label"], str(i["actualBytes"]), i["actualSha256"]]
                            for i in parts[:-1]]
            check_header_write(dest, read_headers(stage), bootstrap=True)
        if "renew" in meta:
            assert "bridge" in meta
    # The paths protected by the old audit remain mandatory, including every
    # source in the public compiler tree. New shared includes need no manual listing.
    compiler = src / "compiler"
    files = {f.relative_to(src).as_posix() for f in compiler.rglob("*") if f.is_file()}
    files.update({
        "bootstrap/bind/layout_vm.inc", "bootstrap/bind/local_vm.h", "bootstrap/bind/source_vm.inc",
        "bootstrap/lower/flow_link.inc", "bootstrap/lower/member_names.inc", "bootstrap/lower/root_names.inc",
        "bootstrap/lower/source_rows.inc", "bootstrap/portable/layout.inc", "seed/bytecode.inc", "seed/obc_flow.inc",
        "seed/core_revisions.inc", "seed/package.inc", "seed/records.inc",
        "seed/result_flow.inc", "seed/result_owners.inc", "seed/result_rules.inc", "seed/record_results.inc",
        "dense/flat_list.inc", "pages/page_tree.inc", "seed/gc.inc", "seed/core_execute.inc", "seed/core_dump.inc",
        "seed/tasks.inc", "seed/task_audit.inc", "seed/task_responsibility.inc", "seed/result_at.inc",
        "seed/tree_edit.inc", "trace/emit_visits.inc",
        "trace/visits.inc", "values/compare.inc",
        *SHARED_FRONTEND, "seed/reader_limits.inc",
        "seed/fold_file.inc", "seed/fold_files.inc", "seed/fold_rows.inc", "trace/memory_cli.inc", "seed/file_resources.inc", "seed/upgrade_review.inc", "seed/reader_review.inc", "seed/reader_scopes.inc", "seed/reader_overlap.inc", "seed/reader_loops.inc", "trace/memory_budget.inc",
    })
    files.update(CIRCUIT_INPUTS | LINK_INPUTS | BOARD_INPUTS | GENERATOR_INPUTS | PROJECT_READERS | GENERATOR_READERS | {ADDRESS_UNIT})
    assert files <= meta["current"].keys(), files - meta["current"].keys()
    assert set(meta["units"]) == meta["dependencies"].keys()
    reached = set()
    for unit, keys in meta["dependencies"].items():
        assert unit in keys and len(keys) == len(set(keys)), unit
        reached.update(keys)
    assert reached == meta["current"].keys() | {"stage:" + k for k in meta["staged"]}
    for key, value in meta["current"].items():
        path = (src / key).resolve(strict=True)
        assert path.relative_to(src).as_posix() == key and digest(path) == value.lower(), key
    imports = set(meta["imports"])
    assert len(imports) == len(meta["imports"]) and imports <= inputs.keys()
    assert not imports.intersection({"readback_words.inc", "readback_imports.inc",
                                     "rv_board.inc", "rom_origins.inc", "states.inc", "state_read.inc",
                                     "address_vm.c", "compiler.c", "gates_front.inc", "embedded.o", "dense_vm.c",
                                     "core_execute.inc", "core_ir.inc", "rv64.inc", "dense_main.c",
                                     "dense_tasks.inc", "dense_audit.inc", "dense_responsibility.inc",
                                     "gc.inc", "result_at.inc", "flat_list.inc",
                                     "renew.inc", "dense_project.inc", "dense_probes.inc", "contrast.inc",
                                     "spans.inc", "wiring_generator.c", "word_vm.inc"})
    assert not any(key.startswith("targets/") or key in ("conversion_vm.inc", "state_vm.inc", "rom_vm.inc")
                   for key in imports)
    if "renew" in meta:
        assert imports == (set() if "programs" in meta["renew"] else BOOTSTRAP_FILES - SOURCE_RULES)
        check_source_rules(dest, meta, inputs, src)
    else:
        assert imports == BOOTSTRAP_FILES and "bridge" not in meta
    assert meta["host"] == inputs["omnis.exe"]
    assert meta["includes"][0] == "compiler"
    generated = CLI_IMAGES | {"embedded.o", "omnis.exe", "read-check.obc", "input-reader.obc"}
    if "programs" in meta.get("renew", {}):
        generated.update({"rules.obc", "fields.obc", "tables.obc"})
    probe = meta["readCheck"]
    assert digest(src / "assembly/읽기검사.omni") == probe["source"].lower()
    assert meta["staged"].keys() == BOOTSTRAP_FILES | CLI_IMAGES
    maps = []
    for name in ("first", "second"):
        stage = dest / name
        staged = {p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()}
        assert staged == BOOTSTRAP_FILES | generated, (name, staged ^ (BOOTSTRAP_FILES | generated))
        assert digest(stage / "read-check.obc") == probe["image"].lower()
        for key, value in meta["staged"].items():
            assert digest(stage / key) == value.lower(), (name, key)
        for key in imports:
            assert digest(stage / key) == inputs[key] == digest(base / name / key), (name, key)
        assert digest(stage / "scope.obc") == meta["scope"]
        assert digest(stage / "모으기.obc") == meta["groups"]
        for unit in meta["units"]:
            assert (stage / unit[6:] if unit.startswith("stage:") else src / unit).is_file(), unit
        if zig:
            maps.append(include_map(zig, stage.resolve(), meta))
    if zig:
        assert maps[0] == maps[1], "compiler input trees differ"
        trees, files = maps[0]
        verify_report(dest / "compiler-includes.json", trees)
        verify_report(dest / "compiler-inputs.json", files)
        print("두 세대의 프로젝트 헤더 경로 일치 · compiler-includes.json")
        print(f"최종 입력 · {len(files['files'])}개 경로와 내용 지문, 초기 제작 {len(imports)}개 확인 · compiler-inputs.json")
    check_input_plan(dest, meta, base, zig)
    print("현재 컴파일러 · 두 세대의 조립 입력, 원문 지문, 규칙과 실행 파일 구성 대조")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("dest", type=Path)
    cli.add_argument("--zig", type=Path)
    start = cli.add_mutually_exclusive_group()
    start.add_argument("--prepared", type=Path, help="bootstrap supplied to build-sources.ps1 -Prepared")
    start.add_argument("--from-compiler", type=Path, help="single compiler supplied to -FromCompiler")
    args = cli.parse_args()
    check(args.dest.resolve(strict=True), args.zig.resolve(strict=True) if args.zig else None,
          args.prepared.resolve(strict=True) if args.prepared else None, args.from_compiler)
