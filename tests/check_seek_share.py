"""Move a checked position calculation across two real file callers, then boot both versions."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_binary_stream import fmt, pcm, riff
from check_common_semantics import (DISK, FILE, ICOUNT, MAX, TARGET, TRACE, device, digest,
                                    fn, guest, match, options, pack, pack_disk, preview)
from check_fold_refactor import reject
from check_refactor import ROOT, Suite, nodes, read, refactor, run
from check_task_states import state, symbol
from check_virt import boot
from check_virt_channels import ok
from check_virt_tasks import request
from check_workspace import tree
from source_fixture import fixed_id, pin

APP = ROOT / "examples/files/지정표본.omni"
LIB = ROOT / "src/stdlib/binary/파일위치.ons"
LOCK = APP.with_name("파일위치.lock")
TASK = "result<result<option<integer>,task_reason<text>>,task.start_error>"
GIVEN = [("원본", "파일.읽기권한")]


def media(audio):
    if audio:
        return riff(fmt(), pcm(struct.pack("<4h", 0, -32768, 32767, -1)))
    return b"P5\n4 2\n65535\n" + struct.pack(">8H", 0, 1234, 5678, 99, 65535, 0, 100, 256)


def settings(audio):
    if audio:
        return "녹음", "재생", "두번째표본", 44, 2
    return "지형", "지형행", "둘째행첫값", 13, 8


def local(audio, operator="+", mode=None, *, field=False):
    # Two legacy callers use the same arithmetic with different local names.
    # One propagates the result, the other inspects it before returning.
    name, _, _, start, step = settings(audio)
    inputs = ("머리", "표본번호", "너비") if audio else ("처음", "행번호", "행길이")
    base, index, stride = inputs

    def cast(label):
        return f"전파(무부호정수<63>.담기({label}))"

    initial = "초기.시작값" if field else cast(base)
    expr = f"{initial} {operator} 전파({cast(index)} * {cast(stride)})"
    if mode is not None:
        expr = mode
    if audio:
        calculation = [f"상수 칸 값:전파({expr})", "반환 성공(정수.넓히기(칸))"]
    else:
        calculation = ["const 칸 value:" + expr, match("칸", ["return err(e)"], ["return ok(integer.widen(v))"])]
    source = APP.read_text(encoding="utf8") + "\n"
    if field:
        source += "21 record 파일정보\n21-1 field 시작값 type:unsigned<63>\n"
        calculation.insert(0, f"상수 초기 값:파일정보(시작값:{cast(base)})")
    source += fn(10, "찾기", [(k, "integer") for k in inputs], "result<integer,text>", calculation)
    source += fn(11, "읽기", [*GIVEN, ("번호", "integer")], "result<option<integer>,text>", [
        f"const 위치 value:propagate(찾기({base}:{start},{index}:번호,{stride}:{step}))",
        f"return 두바이트(원본:원본,위치:위치,녹음:{'참' if audio else '거짓'})"])
    for j, (entry, at) in enumerate([("조회", 1), ("곱한도", MAX), ("합한도", MAX//step), ("음수", -1)], 12):
        source += fn(j, entry, GIVEN, TASK, [
            f"const 작업표 value:propagate(작업.구역(읽기(원본:원본,번호:{at})))",
            "return ok(작업.기다림(작업표))"])
        source += fn(j+4, entry + "계산", [], "result<integer,text>",
                     [f"return 찾기({base}:{start},{index}:{at},{stride}:{step})"])
    source += fn(20, "복구", [], "integer",
                 [match("합한도계산()", ["return 7"], ["return v"])])
    return pin(source, name, 0, True).encode()


def prepare(work):
    project = work / "apps"
    project.mkdir()
    (project / LIB.name).write_bytes(LIB.read_bytes())
    command = [project / "녹음.omni", "share", "파일위치::공통칸", "찾기", "칸", "--workspace", project,
               "--also", "지형.omni", "찾기", "칸", "--require-virt", "--usage", "--show"]
    for audio in (True, False):
        name, *_ = settings(audio)
        raw = work / (name + ".bin")
        raw.write_bytes(media(audio))
        (project / (name + ".omni")).write_bytes(local(audio))
        (project / (name + ".lock")).write_bytes(LOCK.read_bytes())
        command += ["--task-file", name, raw]
        for entry in ("조회", "합한도"):
            command += ["--task-case"] if audio else ["--app-task-case", name + ".omni"]
            command += [entry, "file:" + name]
    return project, command


def fault_at(tool, args, offset, answer):
    env = dict(os.environ, OMNIS_TEST_FAIL_READ_AT=str(offset))
    p = subprocess.run([tool, "run", *args], capture_output=True, env=env, timeout=30)
    assert not p.returncode and not p.stderr and p.stdout.decode().strip() == answer, (offset, p)


def host_value(value):
    if isinstance(value, str):
        return f'성공(실패(실행실패("{value}")))'
    payload = "없음" if value is None else f"있음({value})"
    return f"성공(성공({payload}))"


def device_value(info, value):
    if value == "E_RANGE":
        return "FAIL 12 EXEC E_RANGE"
    if isinstance(value, str):
        return f"FAIL 12 EXEC TEXT {symbol(info, value):016x}"
    return state(1) if value is None else state(0, value)


def ship(exe, src, home, flags):
    image = home / f"program-{len(list(home.glob('*.elf')))}.elf"
    info = json.loads(run(exe, "build", src, image, *flags, "--stats"))
    report = preview(exe, src, *flags)
    assert report["sha256"] == digest(image) == info["sha256"]
    return image, info, report


def arithmetic(exe, path, work, links, qemu, owner, site, position):
    names = ["조회계산", "곱한도계산", "합한도계산", "음수계산", "복구"]
    image, _, previewed = ship(exe, path, work, [TARGET, *request(names), *links])
    summary = previewed["valueChecks"]
    assert not summary["failures"] and not summary["partial"]
    answers = summary["outcomes"]
    assert [r["kind"] for r in answers] == ["ok", "error", "error", "error", "value"]
    assert (answers[0]["value"], answers[-1]["value"]) == (str(position), "7")
    for result, op in zip(answers[1:-1], ("*", "+", "checked"), strict=True):
        origin = result["origin"]
        assert result["code"] == "E_RANGE" and origin["operation"] == op
        assert (origin["functionId"], origin["id"]) == (owner, site)
    assert len({r["origin"]["instruction"] for r in answers[1:-1]}) == 3
    if qemu:
        lines = boot(qemu, image, b"", 0, options=ICOUNT, max_output=512).decode().splitlines()
        want = [ok(8, position), *(["FAIL 08 E_RANGE"] * 3), ok(0, 7)]
        assert lines == [f"OMNIS TASK {i:02x} " + s for i, s in enumerate(want, 1)], lines


def exercise(exe, work, audio, qemu, fault, folder=None, change=None):
    work.mkdir()
    name, dynamic, entry, start, stride = settings(audio)
    offset = start + stride
    data = media(audio)
    value = struct.unpack_from("<h" if audio else ">H", data, offset)[0]
    source, lib, lock = APP, LIB, LOCK
    if folder:
        source, lib, lock = folder / (name + ".omni"), folder / LIB.name, folder / (name + ".lock")
        entry = "조회"
    links = "--lock", lock, "--library", lib
    image, raw = work / "program.obc", work / "input.dat"
    run(exe, "build", source, image, *links)
    checked = work / "checked.obc"
    run(exe, "build", source, checked, *links, "--recheck-libraries")
    assert image.read_bytes() == checked.read_bytes()

    if folder:
        owner = change["helperId"] if change else fixed_id(f"{name}/0/10")
        site = change["returnId"] if change else fixed_id(f"{name}/0/10-5")
        arithmetic(exe, source, work, links, qemu, owner, site, offset)
    else:
        raw.write_bytes(data)
        # Compare with the standard library at arbitrary positions, including
        # a negative index, product overflow and an in-range product plus header.
        for number in (-1, 0, 1, 2, 3, 4, MAX // stride, MAX):
            where = start + number * stride
            if number < 0 or where > MAX:
                expected = "E_RANGE"
            elif where >= len(data):
                expected = None
            else:
                expected = struct.unpack_from("<h" if audio else ">H", data, where)[0]
            assert run(exe, "run", image, dynamic, "--read-file", raw, "--arg", number) == host_value(expected)
    inputs = [(entry, data, value), (entry, data[:offset], None), (entry, data[:offset+1], "E_SAMPLE_SHORT"),
              (entry, data[:offset] + bytes(2), 0)]
    if folder:
        inputs += [(key, data, "E_RANGE") for key in ("곱한도", "합한도", "음수")]

    images, history = {}, []
    for i, (key, payload, expected) in enumerate(inputs):
        raw.write_bytes(payload)
        args = image, key, "--read-file", raw
        answer = host_value(expected)
        assert run(exe, "run", *args) == answer
        events = [json.loads(line) for line in run(exe, "audit-tasks", image, "--review-files", *args[1:]).splitlines()]
        reads = [(e["offset"], e["state"], e.get("bytes")) for e in events if e.get("event") == "file-read"]
        assert events[-1]["value"] == answer
        required = [] if expected == "E_RANGE" else [offset] if expected is None else [offset, offset+1]
        assert reads == [(pos, "data", 1) if pos < len(payload) else (pos, "end", None)
                         for pos in required], reads
        if expected == "E_RANGE":
            assert not any(e.get("event") == "file-open" for e in events)
        history.append((answer, reads))
        if fault and i == 0:
            for pos in required:
                fault_at(fault, args, pos, host_value("read_failed"))
                fault_at(exe, args, pos, answer)  # test switch must be inert in normal builds
        for target in (FILE, DISK):
            if (key, target) not in images:
                images[key, target] = ship(exe, source, work, [TARGET, target, key, TRACE, *links])
            elf, info, _ = images[key, target]
            if qemu:
                blob = work / f"input{i}{target}.bin"
                assert (pack if target == FILE else pack_disk)(raw, blob) == len(payload)
                opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                result, _ = guest(qemu, elf, opts)
                assert result == device_value(info, expected), (target, result, expected)
        assert raw.read_bytes() == payload
    return history, images[entry, FILE][0].stat().st_size


def rejections(suite, project, command, review):
    blocked = suite.home / "blocked"
    output = ["--out", blocked]
    run(*suite.tool, *command, "--no-growth", *output, error="E_GROWTH")
    assert not blocked.exists()
    original = tree(project)
    other = project / "지형.omni"
    saved = other.read_bytes()
    # Addition and subtraction look alike when the delta is zero.
    other.write_bytes(local(False, "-"))
    run(*suite.tool, *command, *output, "--expect", review["basis"], error="E_STALE")
    run(*suite.tool, *command, *output, error="E_DIFFERENT")
    assert not blocked.exists()
    other.write_bytes(saved)
    app = project / "녹음.omni"
    saved = app.read_bytes()
    app.write_bytes(local(True, mode="무부호정수<63>.담기(머리+1)"))
    run(*suite.tool, *command, *output, error="E_SHARE")
    assert not blocked.exists()
    app.write_bytes(saved)

    class ChangedDuringBuild(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after and app == "지형.omni":
                # This would build, keep all file reads, and pass the samples.
                # It is outside the reviewed expression.
                path = directory / app
                path.write_bytes(path.read_bytes() + b"\n")
            super().build(directory, image, app, lock)

    reject(suite, ChangedDuringBuild, command, "E_SCOPE")
    assert tree(project) == original
    print("공용화 거절 · 실행 비용 증가 제한, 판본 불일치, 다른 계산, 일반 정수 중간식, 승인 밖 변경")


def scalar_cases(suite):
    # Unpinned English input, including unary negation at the signed minimum.
    for i, (source, target, expr, x, value, outside) in enumerate([
        ("integer", "signed<8>", "signed<8>.checked(x)", 0, 0, 128),
        ("signed<8>", "signed<8>", "-x", 1, -1, -128),
        ("unsigned<64>", "unsigned<64>", "x+1", 23, 24, 2**64-1),
        ("signed<8>", "signed<8>", "x-1", 127, 126, -128),
    ]):
        app = suite.home / f"scalar{i}.omni"
        app.write_bytes(fn(1, "main", [("x", source)], f"result<{target},text>",
                           [f"const r value:propagate({expr})", "return ok(r)"]).encode())
        dest, report = suite.edit(f"copy{i}", app, "share", "파일위치::계산칸", "main", "r",
                                  "--lock", LOCK, "--library", LIB, "--case", "main", x,
                                  "--case", "main", outside)
        assert [r["value"] for r in report["results"]] == [f"성공({value})", '실패("E_RANGE")']
        assert "value:propagate(파일위치::계산칸(" in (dest / app.name).read_text(encoding="utf8")


def field_position(suite, qemu):
    # The same three failures must be locatable through a record read,
    # both at the former expression and at the new helper's return.
    src = suite.home / "record-position.omni"
    src.write_bytes(local(True, field=True))
    dest, report = suite.edit("record-copy", src, "share", "파일위치::첫칸", "찾기", "칸",
                              "--lock", LOCK, "--library", LIB, "--task-case", "조회계산",
                              "--task-case", "합한도계산", "--task-case", "음수계산")
    change = report["change"]
    assert change["captured"] == ["시작값", "표본번호", "너비"]
    assert [v["value"] for v in report["results"]] == ["성공(46)"]*2 + ['실패("E_RANGE")']*4
    site, = change["sites"]
    owner, statement = fixed_id("녹음/0/10"), fixed_id("녹음/0/10-6")
    assert (site["owner"]["id"], site["site"]["id"]) == (owner, statement)
    for path, lock, lib, fn_id, stmt_id in [
        (src, LOCK, LIB, owner, statement),
        (dest/src.name, dest/LOCK.name, dest/LIB.name, change["helperId"], change["returnId"]),
    ]:
        arithmetic(suite.exe, path, suite.home, ["--lock", lock, "--library", lib], qemu, fn_id, stmt_id, 46)
    print("묶음 칸 위치 계산 · 원본과 사본의 곱셈·덧셈·변환 실패 및 복구 확인")


def plain_task(suite, previous):
    # Isolate the old replay refusal from the old rejection of propagation.
    app = suite.home / "plain.omni"
    source = APP.read_text(encoding="utf8") + "\n"
    source += fn(10, "body0", GIVEN, "result<option<integer>,text>", [
        "const here value:44+2", "return 두바이트(원본:원본,위치:here,녹음:참)"])
    source += fn(11, "main", GIVEN, TASK, [
        "const ticket value:propagate(작업.구역(body0(원본:원본)))", "return ok(작업.기다림(ticket))"])
    app.write_bytes(source.encode())
    command = [app, "share", "파일위치::plain", "body0", "here", "--lock", LOCK, "--library", LIB,
               "--task-case", "main", "file:data", "--task-file", "data", suite.home / "녹음.bin"]
    if previous:
        run(*previous, *command, error="E_SCOPE")
    _, report = suite.edit("plain-copy", *command)
    assert len(report["results"]) == 2
    assert all(r["value"] == host_value(-32768) for r in report["results"])


def compare(suite, qemu, fault, previous):
    exe, work = suite.exe, suite.home
    project, command = prepare(work)
    original = tree(project)
    if previous:
        previous = [sys.executable, "-B", "-X", "utf8", previous, "--json", "--exe", exe]
        run(*previous, *command, error="E_SHARE")
    plain_task(suite, previous)
    if previous:
        print("직전 편집기 · 파일 작업의 일반식 E_SCOPE, 범위 실패를 전파하는 식 E_SHARE")
    review = json.loads(run(*suite.tool, *command))
    assert tree(project) == original
    dest, done = suite.edit("published", *command, "--expect", review["basis"])
    change = done["change"]
    assert set(done["changed"]) == {LIB.name, "녹음.omni", "녹음.lock", "지형.omni", "지형.lock"}
    assert [s["propagates"] for s in change["sites"]] == [True, False]
    assert change["calls"] == 2 and change["originalRevision"] == read(LIB)["revision"]
    new = read(dest / LIB.name)
    assert new["revision"] != change["originalRevision"] and new["packageId"] == read(LIB)["packageId"]
    catalog = nodes(new)
    assert all(catalog[k] == v for k, v in nodes(read(LIB)).items())
    assert catalog[change["helperId"]]["children"][-1]["id"] == change["returnId"]
    for audio in (True, False):
        name, *_ = settings(audio)
        key = name + ".omni"
        lock, = read(dest / (name + ".lock"))["imports"]
        assert lock["revision"] == new["revision"] and lock["packageId"] == new["packageId"]
        expected = fixed_id(f"{name}/0/10-5")
        before, after = [(path / key).read_bytes().splitlines() for path in (project, dest)]
        changed, = [(a, b) for a, b in zip(before, after, strict=True) if a != b]
        assert all(expected.encode() in line for line in changed)
        assert change["helperId"].encode() in changed[1]
        app, _ = exercise(exe, work / (name + "-std"), audio, qemu, fault)
        local_runs, first = exercise(exe, work / (name + "-old"), audio, qemu, fault, project)
        linked, second = exercise(exe, work / (name + "-new"), audio, qemu, fault, dest, change)
        assert app == local_runs[:len(app)] and local_runs == linked
        stats = [done["usage"][stage][key] for stage in ("before", "after")]
        samples = [[(s["instructions"], s["gcPeakBytes"]) for s in row["samples"]] for row in stats]
        print(name, "읽기 일치 · 기기 파일", first, second, "바이트코드", [s["imageBytes"] for s in stats],
              "명령과 관리 메모리", samples)
    print("위치 공용화 · 결과·읽기 순서·계산 실패 원인과 고정 ID 확인, 실행기 호출", done["compilerCalls"])
    assert tree(project) == original
    rejections(suite, project, command, review)
    scalar_cases(suite)
    field_position(suite, qemu)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    cli.add_argument("--fault-exe", type=Path)
    cli.add_argument("--previous-refactor", type=Path)
    opts = cli.parse_args()
    with TemporaryDirectory() as folder:
        compare(Suite(Path(folder), opts.exe.resolve(strict=True)),
                opts.qemu.resolve(strict=True) if opts.qemu else None,
                opts.fault_exe.resolve(strict=True) if opts.fault_exe else None,
                opts.previous_refactor.resolve(strict=True) if opts.previous_refactor else None)
