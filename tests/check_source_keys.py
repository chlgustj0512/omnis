"""Verify whole-application review boundaries, file-local references and single reads."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_linked_units import FULL, PUBLIC, main
from check_refactor import ROOT, digest, group, run
from check_target import inspect
from check_upgrade_contracts import CURRENT, INPUT, OTHER, lock, package, review
from source_fixture import fixed_id, pin
from test_channels import fn


def flags(files):
    return [part for path in files[1:] for part in ("--source", path)]


def snapshot(files):
    manifest = bytearray(b"omnis-app-sources/1\n")
    entries = []
    for path in files:
        name = path.name.encode()
        value = sha256(path.read_bytes().removeprefix(b"\xef\xbb\xbf")).hexdigest()
        manifest.extend(str(len(name)).encode() + b":" + name + value.encode() + b"\n")
        entries.append({"file": path.name, "sourceTextSha256": value})
    return sha256(manifest).hexdigest(), entries


def read_counts(probe, home, files, old, updated, guard):
    paths = [p.name for p in files]
    source = paths[0]
    original, proposed = old.with_suffix(".lock").name, updated.with_suffix(".lock").name
    out = home / "probe.obc"
    commands = [(["review-upgrade", updated.name, "--consumer", "app", original, source,
                  *flags(paths), old.name], [*paths, original, old.name, updated.name])]
    for extra in ([], FULL):
        options = [*flags(paths), "--lock", proposed, "--library", updated.name, *guard, *extra]
        commands.extend([([*cmd, *options], [*paths, proposed, updated.name])
                         for cmd in (["check-target", source, "--json"], ["build", source, out.name + str(len(extra))])])
    for cmd, expected in commands:
        p = subprocess.run([probe, *cmd], cwd=home, capture_output=True, timeout=90)
        assert p.returncode == (1 if cmd[0] == "review-upgrade" else 0), p
        assert Counter(p.stderr.decode().splitlines()) == Counter("input-read " + name for name in expected), p
    print("검토·사전 검사·제작 · 각 앱 원문과 잠금, 각 판본의 패키지 한 번 읽기 확인")


def read_statements(exe, probe, home):
    path = home / "작성중.input-probe.omni"
    raw = ('\ufeff   1 함수(function) Cafe\u0301\r\n1-1 output 아직모름\r\n'
           '1-2 return (\r\n  "e\u0301"\r\n)\r\n2 return "\\z"\r\n').encode()
    path.write_bytes(raw)
    key = sha256(raw).hexdigest()

    def read(*args, status=0, runner=exe, options=()):
        p = subprocess.run([runner, *options, "read-source", path.name, *args],
                           cwd=home, capture_output=True, timeout=90)
        assert p.returncode == status, (args, p.returncode, p.stderr)
        return json.loads(p.stdout), p.stderr.decode().splitlines()

    args = ["1", "1-2", "1", "3", "2", "--tokens", "--expect-sha256", key]
    data, (stats,) = read(*args, status=2, options=["--memory-stats"])
    assert json.loads(stats)["runsStarted"] == 0 and data["sourceSha256"] == key
    first, body, again, missing, error = data["statements"]
    assert first == again and first["kind"] == "function" and first["byteRange"] == [3, raw.index(b"\n")]
    assert first["declared"] == {"value": "Café", "begin": raw.index(b"Cafe"), "end": raw.index(b"\r")}
    assert first["tokens"][-1]["raw"] == "Cafe\u0301"
    assert body["line"] == 3 and body["parent"] == {"kind": "statement", "path": "1", "numberAt": raw.index(b"1 ")}
    token = body["tokens"][2]
    assert token["line"] == 4 and token["value"] == "e\u0301"
    assert raw[token["begin"]:token["end"]].decode() == token["raw"] == '"e\u0301"'
    assert missing == {"path": "3", "status": "missing"}
    assert error["code"] == "E_STRING" and error["line"] == 6 and error["byteOffset"] == raw.index(b"z")
    if probe:
        replay, reads = read(*args, runner=probe, status=2)
        assert replay == data and reads == ["input-read " + path.name]
    declaration, _ = read("1", "--declaration")
    assert declaration["declared"] == first["declared"] and "text" not in declaration and "tokens" not in declaration
    found, _ = read("1-2", "3", status=1)
    assert found["statements"][0]["text"].encode() == raw[slice(*body["byteRange"])]
    assert path.read_bytes() == raw
    run(exe, "--build-memory", "1KiB", "read-source", path, "1", "--tokens", error="E_RESOURCE")
    run(exe, "--run-memory", "1MiB", "read-source", path, "1", error="E_ARGUMENT")
    run(exe, "read-source", path, "01", error="E_ARGUMENT")
    for bad in (b"\0", b"\xff"):
        path.write_bytes(b'1 return "' + bad + b'"')
        stale, _ = read("1", "--expect-sha256", key, status=1)
        assert stale == {"path": "1", "sourceSha256": digest(path), "status": "stale"}
        invalid, _ = read("1", status=2)
        assert invalid["code"] == "E_UTF8" and invalid["byteOffset"] == 10
    path.write_bytes(b"1 return 5\n1 return 6")
    invalid, _ = read("1", "2", status=2)
    assert invalid["code"] == "E_PATH" and invalid["line"] == 2 and "statements" not in invalid
    path.write_bytes(b'@package raw\n1 return ' + b'1+' * 4100 + b'1\n2 return "' + b'x' * 32768 + b'"')
    batch, _ = read("1", "2", "1", "--tokens", status=2)
    refused, long_row, repeated = batch["statements"]
    assert refused == repeated and refused["code"] == "E_RESOURCE" and refused["statementLine"] == 2
    assert long_row["tokens"][-1]["value"] == "x" * 32768
    print("작성 중 원문 · 한 번 읽기, 판본, 원문과 이름, 여러 줄 위치, 문장별 실패와 후속 조회 확인")


def inputs(exe, home, probe, prior):
    old = package(exe, home, "old.input-probe", CURRENT)
    new = package(exe, home, "new.input-probe", CURRENT.replace("return 7", "return 8"))
    before, after = lock(exe, old), lock(exe, new)
    files = [home / (name + ".input-probe.omni") for name in ("주문", "price", "총 합")]
    bodies = [main("price() + total()"), fn(1, "price", [], "integer", ["return A::처리(1)"]),
              fn(1, "total", [], "integer", ["return 2"])]
    for path, body in zip(files, bodies, strict=True):
        path.write_bytes(body.encode())
    first, second, third = files
    consumer = ["--consumer", "app", before, first, *flags(files), old]
    row, = review(exe, new, consumer, expected=["implementation-changed"])
    assert row["changedImplementations"][0]["exampleUse"]["appFile"] == second.name
    source_hash, entries = snapshot(files)
    key = row["candidateInputKey"]
    assert key == f"v2.{source_hash}.{digest(after)}" and row["sources"] == entries
    guard = ["--expect-inputs", key]
    libs = ["--lock", after, "--library", new]
    options = [*flags(files), *libs]
    check = inspect(exe, first, *options)
    assert check["inputKey"] == key and check["sources"] == entries
    assert inspect(exe, first, *guard, *options, *FULL) == check
    image = home / "ready.obc"
    run(exe, "build", first, image, *options, *guard)
    assert check["sha256"] == digest(image) and run(exe, "run", image) == "10"
    if prior:
        twin = home / "previous.obc"
        run(prior, "build", first, twin, *options)
        assert twin.read_bytes() == image.read_bytes()
    if probe:
        read_counts(probe, home, files, old, new, guard)

    def refuse(paths, error="E_INPUT_SOURCE", extra=libs, expected=guard):
        args = [*flags(paths), *extra, *expected]
        originals = group(home)
        report = inspect(exe, paths[0], *args, error=error)
        assert "inputKey" not in report
        if error == "E_INPUT_SOURCE":
            assert report["error"]["sources"] == snapshot(paths)[1]
            assert report["error"]["file"] == "<앱 원문 묶음>"
        run(exe, "build", paths[0], image, *args, error=error)
        run(exe, "build", paths[0], home / "denied.obc", *args, error=error)
        assert originals == group(home)

    moved = home / "다른 위치"
    moved.mkdir()
    copies = [moved / p.name for p in files]
    for p, q in zip(files, copies, strict=True):
        q.write_bytes(b"\xef\xbb\xbf" + p.read_bytes())
    assert inspect(exe, copies[0], *flags(copies), *libs, *guard)["sha256"] == digest(image)
    renamed = home / "different.omni"
    renamed.write_bytes(second.read_bytes())
    extra = home / "another.omni"
    extra.write_bytes(fn(1, "unused", [], "integer", ["return 0"]).encode())
    for paths in ([first, third, second], [second, first, third], [first, renamed, third],
                  [first, second], [*files, extra]):
        refuse(paths)
    refuse([first], "E_ARGUMENT")
    refuse(files, "E_INPUT_LOCK", ["--lock", before, "--library", old])
    refuse(files, "E_REVISION", ["--lock", after, "--library", old])
    refuse(files, "E_ARGUMENT", [])
    for invalid in ("v1." + key[3:], key[:-1], key + "0", key.upper(), "v2..none"):
        refuse(files, "E_ARGUMENT", expected=["--expect-inputs", invalid])
    for path in files:
        original = path.read_bytes()
        path.write_bytes(original + b"\n")
        refuse(files)
        path.write_bytes(original)
    third.write_bytes(third.read_bytes().replace(b"return 2", b"return 3"))
    refuse(files)
    revised, = review(exe, new, consumer, expected=["implementation-changed"])
    assert key != revised["candidateInputKey"]
    changed = home / "changed.obc"
    run(exe, "build", first, changed, *options, "--expect-inputs", revised["candidateInputKey"])
    assert run(exe, "run", image) == "10" and run(exe, "run", changed) == "11"

    # Without a lock, absence itself is bound into the reviewed inputs.
    plain = [third, extra]
    token = inspect(exe, third, *flags(plain))["inputKey"]
    assert token == f"v2.{snapshot(plain)[0]}.none"
    pair = ["--expect-inputs", token]
    run(exe, "build", third, home / "plain.obc", *flags(plain), *pair)
    refuse(plain, "E_INPUT_LOCK", expected=pair)
    refuse(plain, "E_ARGUMENT", [], [*pair, *pair])
    refuse(plain[::-1], extra=[], expected=pair)
    print("여러 원문 검토 · 순서·이름·내용·개수·잠금 변경 거절, 검토 후 10과 11 구분")


def diagnostics(exe, home):
    old = package(exe, home, "기준", CURRENT)
    changed = package(exe, home, "입력교체", CURRENT, replace=(INPUT, OTHER))
    before = lock(exe, old)
    first, second = home / "one.omni", home / "two.omni"
    # Identical structure numbers and byte positions refer to two distinct
    # calls. A failed or single-file neighbor must not retain any file state.
    for path in (first, second):
        path.write_bytes(fn(1, path.stem, [], "integer", ["return A::처리(수치:1)"]).encode())
    multi = ["--consumer", "both", before, first, "--source", second, old]
    single = ["--consumer", "single", before, second, old]
    bad = ["--consumer", "bad", before, first, "--source", first, old]
    missing = ["--consumer", "missing", before, first, "--source", home / "missing.omni", old]
    groups = [bad, multi, missing, single]
    statuses = ["baseline-error", "reference-changed", "baseline-unverified", "reference-changed"]
    rows = review(exe, changed, *groups, expected=statuses, focus=INPUT)
    assert rows == review(exe, changed, *reversed(groups), expected=statuses[::-1], focus=INPUT)[::-1]
    assert rows[0]["diagnostic"]["code"] == "E_SOURCE" and rows[2]["diagnostic"]["code"] == "E_IO"
    assert "sources" not in rows[3] and "appFile" not in rows[3]["changedReferences"][0]
    left, right = rows[1]["changedReferences"]
    assert (left["appFile"], right["appFile"]) == (first.name, second.name)
    assert left["startByte"] == right["startByte"]
    for path, item in ((first, left), (second, right)):
        assert path.read_bytes()[item["startByte"]:item["endByte"]].decode() == "수치"
        assert (item["beforeId"], item["afterId"]) == (INPUT, OTHER)

    # The changed output is rejected before resolve/check can finish.
    # Physical order within each file also differs from structural order.
    body = fn(1, "읽기" + PUBLIC, [], "result<integer,text>", ["return ok(7)"])
    old = package(exe, home, "정상", body)
    new = package(exe, home, "출력교체", body.replace("integer,text", "integer,boolean"))
    for path in (first, second):
        caller = fn(2, path.stem, [], "result<integer,text>", ["return ok(전파(A::읽기()))"])
        earlier = fn(1, path.stem + "0", [], "integer", ["return 0"])
        path.write_bytes(pin(caller + earlier, path.stem, 0, False).encode())
    multi = ["--consumer", "both", lock(exe, old), first, "--source", second, old]
    row, = review(exe, new, multi, expected=["candidate-error"], focus=fixed_id("lib/0/1"))
    issue = row["diagnostic"]
    assert issue["code"] == "E_TYPE" and Path(issue["file"]) == first
    change, = issue["changedOutputs"]
    assert change["previousCallCount"] == 2 and change["previousCallsComplete"]
    for path, call in zip([first, second], change["previousCalls"], strict=True):
        assert (call["appFile"], call["path"], call["line"]) == (path.name, "2-2", 3)
        assert call["id"] == fixed_id(path.stem + "/0/2-2")
        assert path.read_bytes()[call["startByte"]:call["endByte"]].decode() == "A::읽기"

    examples = ROOT / "examples/effects"
    code = (examples/"안내판.omni").read_text(encoding="utf8").split("2 함수")[0]
    first.write_bytes(code.encode())
    second.write_bytes(code.replace("안내", "소식").encode())
    multi = ["--consumer", "effects", examples/"기준.lock", first, "--source", second, examples/"기준.ons"]
    row, = review(exe, examples/"후보.ons", multi, expected=["effects-changed"])
    effect, = row["changedEffects"]
    assert {op["operation"] for op in effect["added"]} == {"file.open_read", "file.byte_at"}
    assert {s["statement"]["appFile"] for s in effect["sites"]} == {first.name, second.name}
    print("같은 위치의 외부 호출 · 참조 교체와 결과 자료형 거절, 파일 읽기 추가를 문서별로 구분")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--fault-exe", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise ValueError("Assertions required")
    runner = args.exe.resolve(strict=True)
    with TemporaryDirectory() as tmp:
        inputs(runner, Path(tmp), args.fault_exe.resolve(strict=True) if args.fault_exe else None,
               args.previous.resolve(strict=True) if args.previous else None)
        diagnostics(runner, Path(tmp))
        read_statements(runner, args.fault_exe.resolve(strict=True) if args.fault_exe else None, Path(tmp))
