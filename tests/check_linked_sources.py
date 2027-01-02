"""Build two real consumers of one pinned library and upgrade only one of them."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

from check_refactor import ROOT, digest, named, nodes, read, run
from check_target import inspect
from check_upgrade_contracts import review

TOOLS = ROOT / "src/tools"
READER = ROOT / "src/stdlib/numbers/수읽기.ons"
APPS = ("정산", "편집비용")
LOCKS = {app: TOOLS / (app + ".lock") for app in APPS}


def sources(app):
    names = ["조건찾기", "표누적", "열합계"]
    if app == "편집비용":
        names.append("과제비용")
    return [TOOLS / (name + ".omni") for name in names]


def link(app, library=READER, lock=None):
    return [item for file in sources(app)[1:] for item in ("--source", file)] + [
        "--lock", lock or LOCKS[app], "--library", library]


def build(exe, app, dest, linked):
    files = sources(app)
    if linked:
        run(exe, "build", files[0], dest, *link(app))
    else:
        package = dest.with_suffix(".ons")
        files.insert(2, TOOLS / "수읽기.omni")
        run(exe, "pack", package, *files)
        run(exe, "build", package, dest)


def receipts(exe, image, work):
    answers = []
    for amount, quantity, expected in [
            ("0", "4", "0"), ("0.1", "3", "3/10"), ("1/3", "3", "1"),
            ("1.25e-1", "-4", "-1/2"), ("", "1", ("E_NUM_EMPTY", "금액")),
            ("1/0", "1", ("E_ZERO_DIVIDE", "금액")), ("12x", "1", ("E_NUM_SYNTAX", "금액")),
            ("1", "", ("E_NUM_EMPTY", "개수")), ("1", "1.1", ("E_NUM_SYNTAX", "개수"))]:
        path = work / "자료.tsv"
        path.write_text(f"금액\t개수\n0\t1\n{amount}\t{quantity}\n", encoding="utf8")
        receipt = json.loads(run(exe, "fold-rows", image, "합산시작", "합산누적", "합산완료",
                                 "--read-file", path, "--tsv", "--arg", '"금액"', "--arg", '있음("개수")',
                                 "--arg", "없음", "--arg", "[]", "--arg", "64"))
        root = receipt["root"]
        fields = root["payload"]["fields"]
        if isinstance(expected, tuple):
            assert receipt["phase"] == "step" and root["tag"] == "err", receipt
            assert tuple(fields[k]["value"] for k in ("코드", "열이름", "행번호")) == (*expected, "2"), receipt
        else:
            assert receipt["phase"] == "finish" and root["tag"] == "ok", receipt
            assert fields["총합"]["tag"] == "some" and fields["총합"]["payload"]["value"] == expected, receipt
        answers.append(receipt)
    if image.name.startswith("편집비용"):
        for wins, expected in ((0, "없음"), (3, "있음(10/3)")):
            cost = run(exe, "run", image, "건당", "--arg", "10", "--arg", wins)
            assert cost == expected, cost
            answers.append(cost)
    return answers


def reproduce(exe, work, package):
    # The original reader also builds the frozen storage tools. Reattach
    # only IDs, never expressions, types, loop targets or other attributes.
    by_id = nodes(package)
    roots = {by_id[i]["attributes"]["name"]: i for i in package["roots"]}
    rows = [f'@package "{package["packageId"]}" {{}}']
    paths = {}
    for line in (TOOLS / "수읽기.omni").read_text(encoding="utf8").splitlines():
        if not line.strip():
            continue
        path = line.split()[0]
        parent, _, key = path.rpartition("-")
        if parent:
            edges = by_id[paths[parent]]["children"]
            identity, = [edge["id"] for edge in edges if edge["positionKey"] == key]
        else:
            identity = roots[line.split()[2]]
        paths[path] = identity
        rows.append(f'{line} @id:"{identity}"')
    source = work / "번호.omni"
    source.write_text("\n".join(rows) + "\n", encoding="utf8")
    saved = work / "재현.ons"
    run(exe, "pack", saved, source)
    assert saved.read_bytes() == READER.read_bytes()


def applications(exe, work):
    fresh = work / "비교.ons"
    run(exe, "pack", fresh, TOOLS / "수읽기.omni")
    package = read(READER)
    reproduce(exe, work, package)
    frozen = {p: digest(p) for p in (READER, *LOCKS.values())}
    lock = work / "처음.lock"
    run(exe, "lock", lock, READER, "수읽기", "수읽기")
    images, answers = {}, {}
    for app in APPS:
        assert lock.read_bytes() == LOCKS[app].read_bytes()
        direct = work / (app + "-직접.obc")
        current = work / (app + ".obc")
        build(exe, app, direct, False)
        build(exe, app, current, True)
        images[app] = current
        answers[app] = receipts(exe, current, work)
        assert answers[app] == receipts(exe, direct, work)
        first = sources(app)[0]
        preview = inspect(exe, first, *link(app))
        assert preview["sha256"] == digest(current)
        if app == "편집비용":
            key = ["--expect-inputs", preview["inputKey"]]
            for wins, expected in [(0, "없음"), (3, "있음(10/3)")]:
                assert run(exe, "run", first, "건당", *key, "--arg", 10, *link(app), "--arg", wins) == expected
            flags = link(app)
            run(exe, "run", first, "건당", *flags[2:4], *flags[:2], *flags[4:], *key, error="E_INPUT_SOURCE")
        other = work / (app + "-재검사.obc")
        run(exe, "build", first, other, *link(app), "--recheck-libraries", "--expect-inputs", preview["inputKey"])
        assert other.read_bytes() == current.read_bytes()
        assert str(ROOT).encode() not in current.read_bytes()
        bad = work / "실패.obc"
        run(exe, "build", first, bad, *link(app, fresh), error="E_IMPORT")
        assert not bad.exists()

    # Refactor a private function in a temporary revision. Its ID and
    # public consumers stay fixed. The other app keeps its original lock.
    old_cost = images["편집비용"].read_bytes()
    revised, new_lock = work / "새로.ons", work / "개정.lock"
    identity = named(package, "십진읽기")["id"]
    original = read(lock)["imports"][0]
    revision = run(exe, "patch", READER, original["revision"], revised, identity, "name", "십진본문읽기")
    assert named(read(revised), "십진본문읽기")["id"] == identity
    run(exe, "lock", new_lock, revised, "수읽기", "수읽기")
    assert revision != original["revision"] and read(new_lock)["imports"] == [dict(original, revision=revision)]
    groups = [["--consumer", app, LOCKS[app], sources(app)[0], *link(app)[:-4], READER] for app in APPS]
    rows = review(exe, revised, *groups, expected=["checked", "checked"])
    assert [len(r["sources"]) for r in rows] == [3, 4]
    assert rows[0]["sourceSetSha256"] != rows[1]["sourceSetSha256"]
    assert all(r["candidateLockSha256"] == digest(new_lock) for r in rows)
    key = ["--expect-inputs", rows[0]["candidateInputKey"]]
    manifest = work / "정산.omapp"
    paths = sources("정산")
    for path in paths:
        copyfile(path, work / path.name)
    manifest.write_text("omnis-inputs/1\n" + "".join(f"원문 {p.name}\n" for p in paths)
                        + "lock 처음.lock\nlibrary 새로.ons\n", encoding="utf8")
    run(exe, "build", "--inputs", manifest, bad, error="E_REVISION")
    # An editor can search a broken project, but running it still checks the lock.
    resolved = json.loads(run(exe, "read-source", "--inputs", manifest))
    assert [Path(item["path"]).name for item in resolved["sources"]] == [p.name for p in paths]
    blocked = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-File", ROOT/"원문줄.ps1",
                              manifest, "-Run", "-Exe", exe], capture_output=True, timeout=60)
    assert blocked.returncode == 2 and not blocked.stdout and b"E_REVISION" in blocked.stderr, blocked
    run(exe, "run", "--inputs", manifest, *key, error="E_INPUT_LOCK")
    assert not bad.exists()
    run(exe, "build", sources("편집비용")[0], bad, *link("편집비용", revised, new_lock), *key, error="E_INPUT_SOURCE")
    run(exe, "build", sources("정산")[0], bad, *link("정산"), *key, error="E_INPUT_LOCK")
    run(exe, "run", sources("정산")[0], *link("정산"), *key, error="E_INPUT_LOCK")
    run(exe, "run", sources("편집비용")[0], *link("편집비용", revised), error="E_REVISION")
    for app in APPS:
        run(exe, "build", sources(app)[0], bad, *link(app, revised), error="E_REVISION")
        assert not bad.exists()
    upgraded = work / "정산-갱신.obc"
    guard = [*link("정산", revised, new_lock), *key]
    checked = inspect(exe, sources("정산")[0], *guard)
    assert checked["inputKey"] == key[1] and checked["sources"] == rows[0]["sources"]
    run(exe, "build", sources("정산")[0], upgraded, *guard)
    assert checked["sha256"] == digest(upgraded)
    assert revision.encode() in upgraded.read_bytes() and original["revision"].encode() not in upgraded.read_bytes()
    assert receipts(exe, upgraded, work) == answers["정산"]
    assert images["편집비용"].read_bytes() == old_cost and receipts(exe, images["편집비용"], work) == answers["편집비용"]
    reproduced = work / "편집비용-다시.obc"
    build(exe, "편집비용", reproduced, True)
    assert reproduced.read_bytes() == old_cost
    assert all(digest(p) == checksum for p, checksum in frozen.items())


def locations(exe, work):
    # Both files have paths 1, 2 and 2-3. Source order in the second
    # differs from declaration order. The task transfers a named record.
    first, other = work / "시작.omni", work / "추가.omni"
    first.write_text("""1 함수 시작
1-1 입력 분모 종류:정수
1-2 출력 분수
1-3 반환 분할(분모:분모)
2 함수 주함수
2-1 출력 결과<결과<표본,작업사유<글자>>,작업.시작실패>
2-2 상수 조회표 값:전파(작업.구역(돌려주기()))
2-3 반환 성공(작업.기다림(조회표))
""", encoding="utf8")
    other.write_text("""2 함수 분할
2-1 입력 분모 종류:정수
2-2 출력 분수
2-3 반환 1/분모
1 묶음 표본
1-1 칸 수 종류:정수
3 함수 돌려주기
3-1 출력 결과<표본,글자>
3-2 반환 성공(표본(수:7))
""", encoding="utf8")
    image = work / "위치.obc"
    result = json.loads(run(exe, "build", first, image, "--source", other, "--review-tasks"))
    site, = result["taskFlow"]["sites"]
    assert site["start"]["appFile"] == first.name and site["target"]["appFile"] == other.name
    audit = [json.loads(row) for row in run(exe, "audit-tasks", image, "--review", "주함수").splitlines()]
    assert audit[0]["entryFile"] == first.name and audit[-1]["value"] == "성공(성공(표본(수: 7)))"
    assert {e["appFile"] for e in audit if e["event"] == "site"} == {first.name, other.name}
    assert run(exe, "run", image, "시작", "--arg", 2) == "1/2"
    error = subprocess.run([exe, "run", image, "시작", "--arg", "0"], capture_output=True, timeout=20)
    assert error.returncode and "추가.omni:4 [2-3] E_ZERO_DIVIDE" in error.stderr.decode()
    folder = work / "복사"
    folder.mkdir()
    for path in (first, other):
        copyfile(path, folder / path.name)
    moved = folder / image.name
    preview = inspect(exe, first, "--source", other)
    token = preview["inputKey"]
    guard = ["--source", other, "--expect-inputs", token]
    assert run(exe, "run", first, *guard) == audit[-1]["value"]
    assert run(exe, "go", first, "시작", "--arg", 2, *guard) == "1/2"
    direct = subprocess.run([exe, "run", first, "시작", *guard, "--arg", "0"], capture_output=True, timeout=20)
    assert direct.returncode == error.returncode and not direct.stdout and direct.stderr == error.stderr
    manifest = work / "앱 목록.omapp"
    manifest.write_bytes("\ufeffomnis-inputs/1\r\nsource 시작.omni\r\n원문 추가.omni".encode())
    listed = ["--inputs", manifest]
    key = ["--expect-inputs", token]
    assert json.loads(run(exe, "check-target", *listed, "--json")) == preview
    assert run(exe, "go", *listed, "시작", "--arg", 2, *key) == "1/2"
    assert run(exe, "trace-tasks", *listed, "--turns", *key) == run(exe, "trace-tasks", first, "--turns", *guard)
    failed = subprocess.run([exe, "run", *listed, "시작", *key, "--arg", "0"], cwd=folder,
                            capture_output=True, timeout=20)
    assert failed.returncode == error.returncode and not failed.stdout and failed.stderr == error.stderr
    for flag, path in [("--source", other), ("--lock", LOCKS["정산"]), ("--library", READER)]:
        run(exe, "build", *listed, moved, flag, path, error="E_ARGUMENT")
    manifest.write_bytes("omnis-inputs/1\n원문 추가.omni\n원문 시작.omni\n".encode())
    run(exe, "run", *listed, *key, error="E_INPUT_SOURCE")
    for line, code in [("--read-file 자료", "E_INPUT_LIST"), ("--inputs 앱 목록.omapp", "E_INPUT_LIST"),
                       ("원문 ../추가.omni", "E_INPUT_PATH"), (f"source {other}", "E_INPUT_PATH"),
                       ("원문 추가.ons", "E_INPUT_PATH"), ("잠금 처음.lock", "E_INPUT_LIST")]:
        manifest.write_bytes(f"omnis-inputs/1\n원문 시작.omni\n{line}\n".encode())
        run(exe, "build", *listed, moved, error=code)
        run(exe, "read-source", *listed, error=code)
        assert not moved.exists()
    # Both files have a fourth line. Resolve the diagnostic against the owner
    # held open by the wrapper, including when just a basename is reported.
    manifest.write_bytes("omnis-inputs/1\nsource 시작.omni\n원문 추가.omni\n".encode())
    for args in [(first, "-추가원문", other), (manifest,)]:
        display = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-File", ROOT/"원문줄.ps1", *args,
                                  "-실행", "-함수", "시작", "-인자", "0", "-Exe", exe],
                                 capture_output=True, timeout=60)
        assert display.returncode == 2 and not display.stdout
        assert display.stderr.decode().splitlines()[-1] == "  4 | 2-3 반환 1/분모"
        assert display.stderr.decode().splitlines()[:-1] == error.stderr.decode().splitlines()
    for flags in [["--source"], ["--expect-inputs"], ["--source", ""], ["--source", "--arg"],
                  [*guard, "--expect-inputs", token], ["--expect-inputs", token]]:
        run(exe, "run", first, "시작", *flags, error="E_ARGUMENT")
    run(exe, "run", image, "시작", *guard, error="E_ARGUMENT")
    run(exe, "build", folder / first.name, moved, "--source", folder / other.name, "--expect-inputs", token)
    assert image.read_bytes() == moved.read_bytes()
    again = [json.loads(row) for row in run(exe, "audit-tasks", moved, "--review", "주함수").splitlines()]
    assert again == audit
    missing = folder / other.name
    missing.write_text(other.read_text(encoding="utf8").replace("1/분모", "없는이름"), encoding="utf8")
    run(exe, "run", first, "시작", "--source", missing, "--expect-inputs", token, error="E_INPUT_SOURCE")
    check = inspect(exe, first, "--source", missing, error="E_NAME")
    diagnostic = check["error"]
    assert Path(diagnostic["file"]).name == other.name and diagnostic["line"] == 4 and diagnostic["code"] == "E_NAME"
    invalid = work / "거절.obc"
    blank = work / "빈.omni"
    blank.write_bytes(b"\n")
    key = "v1." + "0" * 64 + "." + "1" * 64
    rejected_inputs = [
            ("E_SOURCE", [folder / first.name]), ("E_STRUCTURE", [blank]),
            ("E_NAME", [missing]),
            ("E_ARGUMENT", [other, "--expect-inputs", key, "--lock", LOCKS["정산"], "--library", READER])]
    for code, more in rejected_inputs:
        run(exe, "build", first, invalid, "--source", *more, error=code)
        run(exe, "run", first, "시작", "--source", *more, error=code)
        assert not invalid.exists()
    # --rv64 takes an optional entry in build. In run it is neither a
    # standalone switch nor a valid option/value pair, for any source count.
    run(exe, "build", first, invalid, "--source", other, "--rv64", error="E_ARGUMENT")
    assert not invalid.exists()
    for flags in [[], ["--source", other]]:
        run(exe, "run", first, "시작", *flags, "--rv64", error="E_ENTRY")
        run(exe, "run", first, "시작", *flags, "--rv64", "시작", error="E_ARGUMENT")
    tag = ' @id:"4352322b-22d4-478b-b44f-042f46d80672"'
    for path in (first, other):
        path.write_text(path.read_text(encoding="utf8").replace("\n", tag + "\n", 1), encoding="utf8")
    run(exe, "build", first, invalid, "--source", other, error="E_ID")
    run(exe, "run", first, "시작", "--source", other, error="E_ID")
    assert not invalid.exists()
    first.write_text(first.read_text(encoding="utf8").replace(tag, ""), encoding="utf8")
    identified = work / "고정.obc"
    run(exe, "build", first, identified, "--source", other)
    assert tag.split('"')[1].encode() in identified.read_bytes()

    # Repair the trailing checksum after each mutation, forcing the
    # decoder to validate the source directory itself before execution.
    raw = image.read_bytes()[:-64]
    label = other.name.encode()
    prefix = b"sources/1" + bytes([2, 8, len(label)])
    assert raw.count(prefix + label) == 1
    for replacement in [prefix.replace(b"/1", b"/2") + label, prefix[:-3] + bytes([1, 8, len(label)]) + label,
                        prefix[:-2] + bytes([0, len(label)]) + label, prefix[:-2] + bytes([99, len(label)]) + label,
                        prefix + first.name.encode(), prefix + b"/" + label[1:], prefix + label[:-1] + b"\n"]:
        data = raw.replace(prefix + label, replacement)
        invalid.write_bytes(data + sha256(data).hexdigest().encode())
        run(exe, "run", invalid, "시작", "--arg", 2, error="E_OBC")


def module_sources(exe, home):
    work = home / "모듈"
    work.mkdir()
    main, part, use = (work / name for name in ("앱.omni", "값.omni", "더하기.omni"))
    main.write_bytes("1 함수 주함수\n1-1 출력 정수\n1-2 반환 값()+계산::합()\n2 함수 값\n2-1 출력 정수\n2-2 반환 80\n".encode())
    part.write_bytes("1 함수 주함수\n1-1 출력 정수\n1-2 반환 값()\n2 함수 값\n2-1 출력 정수\n2-2 반환 3\n".encode())
    use.write_bytes(("1 함수 합\n1-1 출력 정수\n1-2 반환 주함수()+값()\n"
                     "2 함수 나눔\n2-1 입력 수 종류:정수\n2-2 출력 분수\n2-3 반환 1/수\n").encode())
    manifest, image = work / "입력.omapp", work / "앱.obc"
    listed = ["--inputs", manifest]
    body = "omnis-inputs/1\n원문 앱.omni\n모듈 계산 값.omni\nmodule 계산 더하기.omni\n"
    manifest.write_bytes(body.encode())
    preview = json.loads(run(exe, "check-target", *listed, "--json"))
    # Independent byte framing including the empty module of the primary file.
    frame = b"omnis-app-sources/2\n"
    for path, name in [(main, ""), (part, "계산"), (use, "계산")]:
        for s in (path.name.encode(), name.encode()):
            frame += str(len(s)).encode() + b":" + s
        frame += sha256(path.read_bytes()).hexdigest().encode() + b"\n"
    assert preview["inputKey"] == "v2." + sha256(frame).hexdigest() + ".none"
    assert [p.get("module") for p in preview["sources"]] == [None, "계산", "계산"]
    guard = ["--expect-inputs", preview["inputKey"]]
    run(exe, "build", *listed, image, *guard)
    assert run(exe, "go", *listed, *guard) == run(exe, "run", image) == "86"
    assert run(exe, "run", image, "계산::주함수") == "3"
    for app in (listed, [image]):
        run(exe, "run", *app, "계산::나눔", "--arg", 0, error="더하기.omni:7 [2-3] E_ZERO_DIVIDE")
    manifest.write_bytes(body.replace(" 계산 ", " 새이름 ").encode())
    run(exe, "run", *listed, *guard, error="E_INPUT_SOURCE")
    plain = body.replace("모듈 계산 ", "원문 ").replace("module 계산 ", "source ")
    manifest.write_bytes(plain.encode())
    run(exe, "run", *listed, error="E_NAME")
    raw = use.read_bytes()
    # The ordinary handwritten package scope is the reference implementation.
    for path in (part, use):
        lines = path.read_bytes().decode().splitlines(keepends=True)
        path.write_bytes("".join(s.rstrip("\n")+" 모듈:계산 범위:패키지\n" if " 함수 " in s else s
                                 for s in lines).encode())
    reference = work / "명시.obc"
    run(exe, "build", *listed, reference)
    assert image.read_bytes() == reference.read_bytes()
    manifest.write_bytes(body.encode())
    run(exe, "run", *listed, error="E_INPUT_MODULE")
    explicit_use = use.read_bytes()
    use.write_bytes(raw)
    manifest.write_bytes(body.replace("모듈 계산 값", "원문 값").encode())
    run(exe, "run", *listed, error="E_INPUT_MODULE")
    # The private helper is shared across two files, not with the
    # unqualified main or a command-line caller. Compare handwritten output.
    image, reference = work/"내부.obc", work/"명시내부.obc"
    explicit = part.read_bytes().decode().replace("값 모듈:계산 범위:패키지", "값 모듈:계산 범위:모듈")
    local = explicit.replace(" 모듈:계산 범위:패키지", "").replace(" 모듈:계산", "")
    part.write_bytes(local.encode())
    run(exe, "run", part, error="값.omni:4 [2] E_VISIBILITY")
    manifest.write_bytes(body.encode())
    run(exe, "run", *listed, *guard, error="E_INPUT_SOURCE")
    run(exe, "build", *listed, image)
    for app in (listed, [image]):
        assert run(exe, "run", *app) == "86"
        run(exe, "run", *app, "계산::값", error="E_VISIBILITY")
    original = main.read_bytes()
    main.write_bytes(original.replace("계산::합".encode(), "계산::값".encode()))
    run(exe, "build", *listed, reference, error="앱.omni:3 [1-2] E_VISIBILITY")
    assert not reference.exists()
    main.write_bytes(original)
    part.write_bytes(local.replace("범위:모듈", "visibility:public").encode())
    run(exe, "run", *listed, error="값.omni:4 [2] E_VISIBILITY")
    part.write_bytes(local.replace("범위:모듈", "visibility:package").encode())
    assert run(exe, "run", *listed, "계산::값") == "3"
    # Wrapping a private record in option must not export its type.
    hidden = ("3 묶음 내부값 범위:모듈\n3-1 칸 수치 종류:정수\n"
              "4 함수 꺼내기\n4-1 출력 option<내부값>\n4-2 반환 없음\n")
    part.write_bytes((local + hidden).encode())
    run(exe, "run", *listed, error="값.omni:10 [4-1] E_VISIBILITY")
    part.write_bytes((local + hidden.replace("꺼내기", "꺼내기 범위:모듈")).encode())
    assert run(exe, "run", *listed) == "86"
    part.write_bytes(explicit.encode())
    use.write_bytes(explicit_use)
    manifest.write_bytes(plain.encode())
    run(exe, "build", *listed, reference)
    assert image.read_bytes() == reference.read_bytes()
    print("원문 모듈 · 두 진입점과 내부 호출, 판본과 오류 위치, 명시한 모듈과 실행 파일 일치")


def listed_copy(exe, work, plan, extra=""):
    work.mkdir()
    deps = json.loads(run(exe, "read-source", "--inputs", plan, "--dependencies"))
    for src in {Path(row["path"]) for row in deps["sources"]}:
        dest = work / src.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        copyfile(src, dest)
    (work / plan.name).write_bytes(plan.read_bytes() + extra.encode())
    return work / plan.name


def queue_instances(exe, home):
    import csv

    image = home / "대기열.obc"
    run(exe, "build", "--inputs", ROOT / "대기열.omapp", image)

    def invoke(fn, *args):
        return run(exe, "run", image, fn, *(v for arg in args for v in ("--arg", arg)))

    empty = "수줄::상자(한도:2,자료:[])"
    full = "수줄::상자(한도:2,자료:[[7,7]])"
    assert invoke("수줄::만들기", 0) == '실패("E_CAPACITY")'
    assert invoke("수줄::꺼내기", empty) == "성공(없음)"
    assert invoke("수줄::넣기", full, 9) == '실패("E_FULL")'
    assert invoke("수줄::밀기", full, 9) == "성공(수줄::이동(현재: 수줄::상자(한도: 2, 자료: [[7, 9]]), 나간값: 있음(7)))"
    for cap, data in [(0, "[]"), (1, "[[1],[2]]"), (2, "[[7],[]]")]:
        bad = f"수줄::상자(한도:{cap},자료:{data})"
        for fn, args in [("길이", ()), ("펼치기", ()), ("꺼내기", ()), ("넣기", (9,)), ("밀기", (9,))]:
            assert invoke("수줄::" + fn, bad, *args) == '실패("E_STATE")'
    run(exe, "run", image, "수줄::꺼내기", "--arg", "글줄::상자(한도:2,자료:[])", error="E_TYPE")

    path = home / "기록.csv"
    texts = [f'{n}, "기록"\n🍵' if n % 7 else "" for n in range(4096)]
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["번호", "사건"])
        writer.writerows(enumerate(texts))
    # Whole rows are list<text> values in the very same queue. Quoted
    # newlines, commas and empty cells must survive eviction and collection.
    rows = home / "최근행.obc"
    run(exe, "build", "--inputs", ROOT / "최근행.omapp", rows)
    receipt = json.loads(run(exe, "--run-memory", "64KiB", "fold-rows", rows, "시작", "갱신", "행줄::펼치기",
                             "--read-file", path, "--arg", 65))
    assert receipt["phase"] == "finish" and receipt["rows"] == len(texts) and receipt["root"]["tag"] == "ok"
    assert [[cell["value"] for cell in row["list"]] for row in receipt["root"]["payload"]["list"]] == [
        [str(i), texts[i]] for i in range(len(texts)-65, len(texts))]
    # Factory creation and internal copies remain available to both specializations.
    work = home / "보호대기열"
    plan = listed_copy(exe, work, ROOT / "대기열.omapp")
    queue = work / "src/stdlib/groups/대기열.omni"
    queue.write_bytes(queue.read_bytes().replace("1 묶음 상자\n".encode(), "1 묶음 상자 생성:모듈\n".encode()))
    protected = work / "보호.obc"
    run(exe, "build", "--inputs", plan, protected)
    for program in (image, protected):
        receipt = json.loads(run(exe, "--run-memory", "64KiB", "fold-rows", program, "시작", "갱신", "완료",
                                 "--read-file", path, "--arg", 2, "--arg", 65))
        assert receipt["phase"] == "finish" and receipt["rows"] == len(texts) and receipt["root"]["tag"] == "ok"
        assert [v["value"] for v in receipt["root"]["payload"]["list"]] == texts[-65:]
    assert run(exe, "run", protected, "구간합", "--arg", "[2,5,1]", "--arg", 2) == "성공([7, 6])"
    run(exe, "run", protected, "수줄::꺼내기", "--arg", empty, error="E_CONSTRUCT")
    app = work / "examples/collections/최근기록.omni"
    # Exercise the original integer FIFO on the same large numbers and
    # page boundaries as the window. Only the temporary consumer is changed.
    original = app.read_text(encoding="utf8")
    fifo = original.replace("수창::", "수줄::").replace("줄.개수", "전파(수줄::길이(현재:줄))")
    assert "수줄::밀기" in fifo
    app.write_bytes(fifo.encode())
    control = work / "기존.obc"
    run(exe, "build", "--inputs", plan, control)
    numbers = [n % 11 - 6 for n in range(100)] + [10**30, -10**30]
    for width in (1, 31, 32, 33, 65, 103):
        expected = [sum(numbers[i:i+width]) for i in range(len(numbers)-width+1)]
        for program in (image, control):
            assert run(exe, "run", program, "구간합", "--arg", numbers, "--arg", width) == f"성공({expected})"
    for variant in (original, fifo):
        app.write_bytes(variant.replace("값:다음.현재", "값:묶음.복사(다음.현재,한도:0)").encode())
        run(exe, "go", "--inputs", plan, "구간합", "--arg", "[2,5,1]", "--arg", 2,
            error="[5-7-2] E_CONSTRUCT")
    run(exe, "run", image, "수창::밀기", "--arg",
        "수창::상자(한도:1,개수:0,다음:수창::자리(쪽:1,순번:1),저장쪽:[])", "--arg", 1, error="E_CONSTRUCT")
    assert invoke("구간합", [], 0) == '실패("E_CAPACITY")'
    # Both consecutive sums fit. Adding first can overflow for like signs,
    # and subtracting first can overflow for opposite signs.
    limit = 10**4096 - 1
    for values, width in (([limit, 1, limit], 1), ([-2, limit, 1, -3], 3), ([2, -limit, -1, 3], 3)):
        totals = [sum(values[i:i+width]) for i in range(len(values)-width+1)]
        assert invoke("구간합", values, width) == f"성공({totals})"
    run(exe, "run", image, "구간합", "--arg", [limit, 1], "--arg", 2, error="E_RESOURCE")
    numbers = [(i*7) % 17 for i in range(2047)]
    expected = [sum(numbers[i:i+128]) for i in range(len(numbers)-127)]
    assert invoke("구간합", numbers, 128) == f"성공({expected})"
    print("대기열 · 구간합과 4,096행의 마지막 65건과 65행 전체, 빈 상태·가득 참·손상된 상태와 자료형 구별")


def priority_instances(exe, home):
    # Keep the old root alive across a removal and a new insertion.
    work = home / "경기"
    work.mkdir()
    copyfile(ROOT / "src/stdlib/groups/우선순위.omni", work / "우선순위.omni")
    plan, source, image = work / "경기.omapp", work / "확인.omni", work / "경기.obc"
    plan.write_bytes(("omnis-inputs/1\n원문 확인.omni\n구체화 할일 항목=경기::신호 우선순위.omni\n"
                      "구체화 알림 항목=글자 우선순위.omni\n").encode())
    code = """1 묶음 신호 모듈:경기 범위:패키지
1-1 칸 동작 종류:글자
1-2 칸 선수 종류:목록<정수>

2 함수 점검
2-1 입력 한도 종류:정수
2-2 출력 결과<목록<선택<할일::예약>>,글자>
2-3 상수 빈줄 값:전파(할일::만들기(한도))
2-4 상수 첫째 값:경기::신호(동작:"이동",선수:[9,3])
2-5 상수 둘째 값:경기::신호(동작:"멈춤",선수:[])
2-6 상수 한건 값:전파(할일::넣기(이전:빈줄,시각:2/3,항목:첫째))
2-7 상수 두건 값:전파(할일::넣기(이전:한건,시각:1/3,항목:둘째))
2-8 상수 꺼냄 값:할일::꺼내기(두건)
2-9 상수 다시 값:전파(할일::넣기(이전:꺼냄.현재,시각:2/3,항목:둘째))
2-10 상수 앞 값:할일::꺼내기(다시)
2-11 상수 뒤 값:할일::꺼내기(앞.현재)
2-12 반환 성공([할일::맨앞(한건),할일::맨앞(두건),꺼냄.나간값,앞.나간값,뒤.나간값,할일::꺼내기(뒤.현재).나간값])

3 함수 글확인
3-1 출력 결과<선택<알림::예약>,글자>
3-2 상수 빈줄 값:전파(알림::만들기(1))
3-3 상수 글 값:전파(알림::넣기(이전:빈줄,시각:0/1,항목:"준비"))
3-4 반환 성공(알림::맨앞(글))
"""
    source.write_bytes(code.encode())
    run(exe, "build", "--inputs", plan, image)
    assert run(exe, "run", image, "점검", "--arg", 1) == '실패("E_FULL")'
    first = '있음(할일::예약(시각: 2/3, 순번: 1, 항목: 경기::신호(동작: "이동", 선수: [9, 3])))'
    early = '있음(할일::예약(시각: 1/3, 순번: 2, 항목: 경기::신호(동작: "멈춤", 선수: [])))'
    last = '있음(할일::예약(시각: 2/3, 순번: 3, 항목: 경기::신호(동작: "멈춤", 선수: [])))'
    assert run(exe, "run", image, "점검", "--arg", 2) == f"성공([{first}, {early}, {early}, {first}, {last}, 없음])"
    assert run(exe, "run", image, "글확인") == '성공(있음(알림::예약(시각: 0, 순번: 1, 항목: "준비")))'
    run(exe, "run", image, "할일::맨앞", "--arg", "할일::상자(한도:2,개수:0,다음:1,뿌리:없음)", error="E_CONSTRUCT")
    source.write_bytes(code.replace("알림::맨앞(글)", "할일::맨앞(글)").encode())
    run(exe, "build", "--inputs", plan, work / "거절.obc", error="[3-4] E_TYPE")
    print("우선순위 · 서로 다른 항목 종류, 같은 시각의 등록 순서, 이전 상태 보존, 포화와 외부 생성 거절")


def frame_windows(exe, home):
    from fractions import Fraction
    import csv

    image, source = home / "지연기록.obc", home / "지연기록.csv"
    run(exe, "build", "--inputs", ROOT / "지연기록.omapp", image)

    def measure(rows, width, column=2):
        with source.open("w", encoding="utf8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["이름", "시간"])
            writer.writerows(rows)
        before = digest(source)
        report = json.loads(run(exe, "--run-memory", "256KiB", "fold-rows", image, "시작", "갱신", "완료",
                                "--read-file", source, "--arg", column, "--arg", width))
        assert digest(source) == before
        return report["phase"], report["rows"], report["root"]

    # An early maximum straddles two pages. Later writes wrap repeatedly.
    # Compute from the original rows, independently of eviction and snapshots.
    rows = [[f'{i}, "화면"\n🍵', "260.5" if 28 <= i < 36 else ["0", "1/3", "1.25"][i%3]]
            for i in range(4096)]
    for size, width in ((0, 1), (9, 10), (31, 31), (96, 1), (300, 32), (300, 33), (4096, 65)):
        data = rows[:size]
        phase, count, result = measure(data, width)
        assert (phase, count, result["tag"]) == ("finish", size, "ok")
        if size < width:
            assert result["payload"]["tag"] == "none"
            continue
        times = [Fraction(row[1]) for row in data]
        totals = [sum(times[i:i+width]) for i in range(size-width+1)]
        first = totals.index(max(totals))
        best = result["payload"]["payload"]["fields"]
        assert int(best["첫프레임"]["value"]) == first+1
        assert Fraction(best["소요시간"]["value"]) == totals[first]
        assert [[x["value"] for x in row["list"]] for row in best["행들"]["list"]] == data[first:first+width]
    phase, count, result = measure([["A", "9e4095"], ["B", "1"], ["C", "9e4095"]], 2)
    assert (phase, count, result["tag"]) == ("finish", 3, "ok")
    best = result["payload"]["payload"]["fields"]
    assert best["첫프레임"]["value"] == "1" and int(best["소요시간"]["value"]) == 9*10**4095+1
    for value, width, column, code in [("2", 0, 2, "E_CAPACITY"), ("2", 1, 3, "E_COLUMN"),
                                       ("", 1, 2, "E_MISSING_DURATION"), ("-1", 1, 2, "E_NEGATIVE_DURATION"),
                                       ("1/0", 1, 2, "E_ZERO_DIVIDE"), ("?", 1, 2, "E_NUM_SYNTAX")]:
        phase, count, result = measure([["앞", "1"], ["뒤", value]], width, column)
        assert (phase, count) == (("start", 0) if width == 0 or column == 3 else ("step", 2))
        assert result["tag"] == "err" and result["payload"]["value"] == code, result
    print("순환창 · 정수 구간합과 정확한 프레임 시간, 처음 나온 최대 구간의 행 보존과 잘못된 입력 거절")


def text_maps(exe, home):
    import csv
    from fractions import Fraction

    image, plan = home / "주문장.obc", ROOT / "주문장.omapp"
    run(exe, "build", "--inputs", plan, image)

    def process(path):
        return json.loads(run(exe, "--run-memory", "256KiB", "fold-rows", image,
                              "시작", "반영", "완료", "--read-file", path))

    def totals(receipt):
        assert receipt["phase"] == "finish" and receipt["root"]["tag"] == "ok"
        for entry in receipt["root"]["payload"]["list"]:
            fields = entry["fields"]
            record = fields["내용"]["fields"]
            yield fields["키"]["value"], (int(record["주문수"]["value"]), Fraction(record["합계"]["value"]))

    assert list(totals(process(ROOT / "examples/collections/주문장.csv"))) == [
        ("나래", (2, Fraction(3, 2))), ("다온", (2, 1))]
    # Use ordinary dictionaries and exact fractions independently of the index.
    path = home / "구매.csv"
    names = ["A", "OC", "PH", "나,래", '웃음 "😀"', "줄\n바꿈", "틀", "NA", "e\u0301", "é"]
    names += ["상점" + str(i) for i in range(len(names), 64)]
    prices, expected = {}, {}
    header = ["종류", "상품", "사용자", "값"]
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        for i in range(4096):
            if i < 64 or i % 5 == 0:
                item = names[i if i < 64 else i // 5 % 64]
                prices[item] = Fraction(i * 17 % 41, 3 + i % 5)
                writer.writerow(["단가", item, "", str(prices[item])])
            else:
                item, user, units = names[(31*i+1) % 64], names[(11*i+i//64) % 64], 1+i % 17
                writer.writerow(["주문", item, user, units])
                count, paid = expected.get(user, (0, 0))
                expected[user] = count+1, paid+prices[item]*units
    result = process(path)
    assert result["rows"] == 4096 and list(totals(result)) == list(expected.items())

    for bad, code in [("주문,PH,A,1", "E_PRODUCT"), ("단가,A,,1/0", "E_ZERO_DIVIDE"),
                      ("주문,A,,1", "E_ORDER"), ("주문,A,A,0", "E_QUANTITY"), ("단가,A,,-1", "E_PRICE")]:
        path.write_bytes((",".join(header) + "\n단가,A,,1/3\n주문,A,A,3\n" + bad + "\n주문,A,A,2\n").encode())
        result = process(path)
        assert result["phase"] == "step" and result["rows"] == 3
        assert result["root"]["tag"] == "err" and result["root"]["payload"]["value"] == code

    for key in ("A", "OC"):
        duplicate = f'[가격표::항목(키:"{key}",내용:1/3),가격표::항목(키:"{key}",내용:0/1)]'
        assert run(exe, "run", image, "가격표::복원", "--arg", duplicate) == '실패("E_DUPLICATE_KEY")'

    # A bad index can be the right length but point A to B's slot.
    broken = ('가격표::표(색인:글자색인::색인(쪽들:[[글자색인::자리(키:"A",순번:2),'
              '글자색인::자리(키:"B",순번:2)]],개수:2),항목들:[가격표::항목(키:"A",내용:1/3),가격표::항목(키:"B",내용:0/1)])')
    valid = broken.replace("순번:2", "순번:1", 1)
    assert run(exe, "run", image, "가격표::조회", "--arg", valid, "--arg", '"A"') == "성공(있음(1/3))"
    for table in (broken, valid.replace("개수:2", "개수:1"), valid.replace("순번:1", "순번:3")):
        for name, args in [("조회", []), ("지정", ["--arg", "1/2"])]:
            assert run(exe, "run", image, "가격표::"+name, "--arg", table, "--arg", '"A"', *args) == '실패("E_STATE")'
    run(exe, "run", image, "구매표::조회", "--arg", broken, "--arg", '"A"', error="E_TYPE")
    run(exe, "run", image, "가격표::원래항목", error="E_VISIBILITY")

    # Retain the old and new versions in a single program. A, OC and PH
    # share a bucket. The two maps use A for both a product and a user.
    work = home / "대응표"
    copied = listed_copy(exe, work, plan, "원문 판본.omni\n")
    (work / "판본.omni").write_bytes("""
9 함수 판본확인
9-1 출력 결과<판정,글자>
9-2 상수 빈장 값:전파(시작(["종류","상품","사용자","값"]))
9-3 상수 첫값 값:전파(반영(이전:빈장,행:["단가","A","","1/3"]))
9-4 상수 공짜 값:전파(반영(이전:첫값,행:["단가","OC","","0"]))
9-5 상수 예전 값:전파(반영(이전:공짜,행:["주문","A","A","3"]))
9-6 상수 수정 값:전파(반영(이전:예전,행:["단가","A","","2/3"]))
9-7 상수 지금 값:전파(반영(이전:수정,행:["주문","A","A","1"]))
9-8 반환 성공(
    전파(가격표::복원(지금.상품별.항목들))=지금.상품별 그리고
    전파(구매표::복원(지금.사용자별.항목들))=지금.사용자별 그리고
    전파(가격표::조회(현재:예전.상품별,키:"A"))=있음(1/3) 그리고
    전파(가격표::조회(현재:지금.상품별,키:"A"))=있음(2/3) 그리고
    전파(가격표::조회(현재:지금.상품별,키:"OC"))=있음(0/1) 그리고
    전파(가격표::조회(현재:지금.상품별,키:"PH"))=없음 그리고
    전파(구매표::조회(현재:빈장.사용자별,키:"A"))=없음 그리고
    전파(구매표::조회(현재:예전.사용자별,키:"A"))=있음(상점::내역(주문수:1,합계:1/1)) 그리고
    전파(구매표::조회(현재:지금.사용자별,키:"A"))=있음(상점::내역(주문수:2,합계:5/3)))
""".encode())
    assert run(exe, "go", "--inputs", copied, "판본확인") == "성공(참)"
    table = work / "src/stdlib/groups/글자표.omni"
    table.write_bytes(table.read_bytes().replace("2 묶음 표\n".encode(), "2 묶음 표 생성:모듈\n".encode()))
    assert run(exe, "go", "--inputs", copied, "판본확인") == "성공(참)"
    for value in (valid, broken):
        run(exe, "go", "--inputs", copied, "가격표::조회", "--arg", value, "--arg", '"A"', error="E_CONSTRUCT")
    print("글자표 · 상품 단가와 사용자 기록, 같은 쪽의 키·이전 판본·손상된 순번, 주문장 4,096행")


def module_instances(exe, home):
    from source_fixture import fixed_id, pin
    from test_channels import fn

    keys = ["--inputs", ROOT / "키검색.omapp"]
    assert run(exe, "run", *keys, "글자로::찾기", "--arg", '[글자색인::자리(키:"가",순번:2)]',
               "--arg", '"가"') == '있음(글자색인::자리(키: "가", 순번: 2))'
    run(exe, "run", *keys, "글자로::찾기", "--arg", "[정수색인::자리(키:7,순번:2)]",
        "--arg", '"7"', error="E_TYPE")
    # A shared body must read exactly the field named by this instance,
    # including when a different field has the same type and spelling context.
    work = home / "구체화"
    work.mkdir()
    data, source, manifest, image = [work / name for name in ("물품.omni", "찾기.omni", "앱.omapp", "앱.obc")]
    copyfile(ROOT / "src/stdlib/relations/첫항목.omni", source)
    schema = ("1 묶음 물품 모듈:상점 범위:공개\n1-1 칸 번호 종류:정수\n"
              "1-2 칸 값 종류:정수\n1-3 칸 이름 종류:글자\n")
    data.write_bytes(schema.encode())
    first = "omnis-inputs/1\n원문 물품.omni\n구체화 번호별 항목=상점::물품,기준=정수,항목.키=번호 찾기.omni\n"
    spec = first + "instance 값별 항목=상점::물품,기준=integer,항목.키=값 찾기.omni\n"
    manifest.write_bytes(spec.encode())
    app = ["--inputs", manifest]
    preview = json.loads(run(exe, "check-target", *app, "--json", "--edit-view", "--input-sites"))
    guard = ["--expect-inputs", preview["inputKey"]]
    sites = [(r["file"], r["node"]["attributes"]["value"][2]) for r in preview["editView"]["statements"]
             if r["path"] == "1-4-1"]
    assert sites == [("번호별@찾기.omni", ["field", ["ref", "$1/1-4"], "$0/1-1"]),
                     ("값별@찾기.omni", ["field", ["ref", "$2/1-4"], "$0/1-2"])]
    run(exe, "build", *app, image, *guard)
    rows = '[상점::물품(번호:7,값:9,이름:"?키"),상점::물품(번호:7,값:7,이름:"두번째")]'
    for name, ans in (("번호별", '있음(상점::물품(번호: 7, `값`: 9, `이름`: "?키"))'),
                      ("값별", '있음(상점::물품(번호: 7, `값`: 7, `이름`: "두번째"))')):
        args = [name + "::찾기", "--arg", rows, "--arg", 7]
        assert run(exe, "run", image, *args) == run(exe, "go", *app, *args, *guard) == ans
    assert run(exe, "run", image, "번호별::찾기", "--arg", "[]", "--arg", 7) == "없음"

    # Same labels and concrete types. Independent handwritten functions
    # should give exactly the same verified image, including origins.
    raw = "omnis-inputs/1\n원문 물품.omni\n"
    for name, key in (("번호별", "번호"), ("값별", "값")):
        path = work / (name + "@찾기.omni")
        raw += f"module {name} {path.name}\n"
        path.write_bytes(("1 function 찾기\n1-1 input 자료 type:list<상점::물품>\n1-2 input 찾을값 type:integer\n"
                          "1-3 output option<상점::물품>\n1-4 반복 방식:각각 모음:자료 이름:현재\n"
                          f"1-4-1 if value:현재.{key}=찾을값\n1-4-1-1 then\n"
                          "1-4-1-1-1 return some(현재)\n1-4-1-2 else\n1-5 return none\n").encode())
    manifest.write_bytes(raw.encode())
    explicit = work / "직접.obc"
    run(exe, "build", *app, explicit)
    assert image.read_bytes() == explicit.read_bytes()
    manifest.write_bytes(spec.replace("키=번호", "키=값").encode())
    run(exe, "build", *app, explicit, *guard, error="E_INPUT_SOURCE")
    assert image.read_bytes() == explicit.read_bytes()

    for old, change, error in [
        ("키=번호", "키=이름", "번호별@찾기.omni:6 [1-4-1] E_TYPE"),
        ("키=번호", "키=누락", "번호별@찾기.omni:6 [1-4-1] E_FIELD"),
        ("항목.키=번호", "기준.키=번호", "E_INPUT_BINDING"),
        ("기준=정수,", "", "E_INPUT_BINDING"),
        ("기준=정수", "기준=정수,기준=글자", "E_INPUT_BINDING"),
        ("기준=정수", "기준=정수,추가=글자", "앱.omapp:3 [-] E_INPUT_BINDING"),
        ("instance 값별 항목=상점::물품,기준=integer,항목.키=값", "module 번호별", "E_INPUT_MODULE"),
    ]:
        manifest.write_bytes(spec.replace(old, change).encode())
        bad = work / "거절.obc"
        run(exe, "build", *app, bad, error=error)
        assert not bad.exists()
    manifest.write_bytes(first.encode())
    data.write_bytes(schema.replace(" 범위:공개", "").encode())
    run(exe, "build", *app, bad, error="번호별@찾기.omni:2 [1-1] E_VISIBILITY")
    data.write_bytes(schema.encode())
    source.write_bytes(pin(source.read_text(encoding="utf8"), "instance", 0, False).encode())
    view = json.loads(run(exe, "check-target", *app, "--json", "--edit-view"))["editView"]
    assert any(r["node"]["id"] == fixed_id("instance/0/1-2") for r in view["statements"])
    manifest.write_bytes(spec.encode())
    run(exe, "build", *app, bad, error="E_ID")
    assert not bad.exists()

    # The same loop consumes all three representations. Only the file
    # driver owns the authority to turn the bytes on disk into a chunk.
    numbers = "list<integer>"
    result = "result<list<integer>,text>"
    (work / "시작.omni").write_bytes((
        fn(1, "시작", [], numbers, ["return [42]"]) +
        fn(2, "완료", [("이전", numbers)], result, ["return ok(이전)"]) +
        "3 묶음 비밀 모듈:소유\n3-1 칸 번호 종류:정수\n").encode())
    (work / "모음.omni").write_bytes(fn(1, "누적", [("이전", numbers), ("자료", "`?T`")], "`?R`", [
        "var xs type:list<integer> value:이전",
        "loop mode:each items:자료 name:x\n@-1 set target:xs value:list.append(xs,x)",
        "return ok(xs)"]).encode())
    spec = ("omnis-inputs/1\n원문 시작.omni\n"
            f"구체화 목록별 T=list<integer>,R={result} 모음.omni\n"
            f"구체화 배열별 T=배열<정수,3>,R={result} 모음.omni\n"
            f"instance 조각별 R={result},T=file.chunk 모음.omni\n")
    manifest.write_bytes(spec.encode())
    image, raw = work / "모음.obc", work / "바이트.bin"
    run(exe, "build", *app, image)
    payload = bytes([0, 255, 33])
    raw.write_bytes(payload)
    for name, value in (("목록별", "[0,255,33]"), ("배열별", "array<integer,3>.of(0,255,33)")):
        assert run(exe, "run", image, name + "::누적", "--arg", "[42]", "--arg", value) == "성공([42, 0, 255, 33])"
    report = json.loads(run(exe, "fold-file", image, "시작", "조각별::누적", "완료", "--read-file", raw))
    assert report["phase"] == "finish" and report["root"]["tag"] == "ok"
    assert [int(v["value"]) for v in report["root"]["payload"]["list"]] == [42, *payload]
    assert raw.read_bytes() == payload
    for actual, error in [("list<integer", "E_INPUT_BINDING"), ("list<`?R`>", "E_INPUT_BINDING"),
                          ("list<소유::비밀>", "목록별@모음.omni:3 [1-2] E_VISIBILITY")]:
        manifest.write_bytes(spec.replace("T=list<integer>", "T=" + actual).encode())
        run(exe, "build", *app, bad, error=error)
        assert not bad.exists()
    print("모듈 구체화 · 첫 일치, 칸의 선언, 정규 명령 파일, 판본·고정 ID와 공개 범위, 목록·배열·파일 조각 순회")


def function_instances(exe, home):
    from check_regions import compare
    from test_channels import fn

    work = home / "함수연결"
    work.mkdir()
    plan, body, step = [work/name for name in ("누적.omapp", "접기.omni", "갱신.omni")]
    copyfile(ROOT/"src/stdlib/groups"/body.name, body)
    copyfile(ROOT/"examples/systems"/step.name, step)
    spec = (ROOT/plan.name).read_text(encoding="utf8").replace("examples/systems/", "").replace("src/stdlib/groups/", "")
    plan.write_bytes(spec.encode())
    app = ["--inputs", plan]
    report = json.loads(run(exe, "check-target", *app, "--json", "--edit-view", "--input-sites"))
    calls = [s for s in report["editView"]["statements"] if "callSlots" in s]
    assert [(s["file"], s["inputSites"][0]["function"]) for s in calls] == [
        ("최대진폭@접기.omni", "$0/1"), ("이동결과@접기.omni", "$0/2")]
    assert all(s["callSlots"] == [[0, "?갱신"]] for s in calls)
    image = work/"누적.obc"
    peak, move = "최대진폭::누적", "이동결과::누적"
    run(exe, "build", *app, image, "--expect-inputs", report["inputKey"],
        "--require-region", peak, "--require-region", move)
    cases = [[peak, 0, "[]"], [peak, 0, "[1,-32768,32767]"], [peak, 31, "[-30,12]"],
             [move, 2147483647, "[1,-20]"], [move, -2147483648, "[-1,7]"], [move, -3, "[]"]]
    expected = ["0", "32768", "31", "2147483627", "-2147483641", "-3"]
    layout, rows, _, guarded = compare(exe, image, cases)
    assert [r["value"] for r in rows] == expected and layout["maxDepth"] == 2
    assert all(not s["collections"] for s in guarded)
    for (name, initial, items), answer in zip(cases, expected, strict=True):
        for mode in ("go", "run"):
            assert run(exe, mode, *app, name, "--arg", initial, "--arg", items) == answer

    # A handwritten direct call must give identical instructions and origins.
    direct = "omnis-inputs/1\n원문 갱신.omni\n"
    for name, width, op in [("최대진폭", 16, "소리::진폭"), ("이동결과", 32, "좌표::이동")]:
        file = work / (name+"@접기.omni")
        direct += f"module {name} {file.name}\n"
        file.write_bytes((f"1 함수 누적\n1-1 입력 초기 종류:부호정수<32>\n1-2 입력 자료 종류:목록<부호정수<{width}>>\n"
                          "1-3 출력 부호정수<32>\n1-4 변수 현재 종류:부호정수<32> 값:초기\n"
                          "1-5 반복 방식:각각 모음:자료 이름:값\n"
                          f"1-5-1 바꾸기 대상:현재 값:{op}(이전:현재,항목:값)\n1-6 반환 현재\n").encode())
    plan.write_bytes(direct.encode())
    plain = work/"직접.obc"
    run(exe, "build", *app, plain)
    assert image.read_bytes() == plain.read_bytes()
    for old, new, error in [
        ("소리::진폭", "좌표::이동", "최대진폭@접기.omni:7 [1-5-1] E_TYPE"),
        ("소리::진폭", "소리::누락", "E_NAME"),
        ("소리::진폭", "진폭", "E_INPUT_BINDING"),
        ("소리::진폭", "소리::진폭()", "E_INPUT_BINDING"),
        ("소리::진폭", "소리::진폭,여분()=소리::진폭", "E_INPUT_BINDING"),
        ("갱신()=소리", "상태()=소리", "E_INPUT_BINDING"),
        ("상태=부호정수<32>", "상태()=소리::진폭", "E_INPUT_BINDING"),
    ]:
        plan.write_bytes(spec.replace(old, new).encode())
        run(exe, "build", *app, plain, error=error)
        assert plain.read_bytes() == image.read_bytes()
    plan.write_bytes(spec.encode())
    step.write_bytes(step.read_bytes().replace("범위:패키지".encode(), "범위:모듈".encode()))
    run(exe, "build", *app, plain, error="E_VISIBILITY")

    # File callbacks can use the very same loop. Check a hidden channel
    # operation before attempting to open even a nonexistent file.
    plan.write_bytes("omnis-inputs/1\n원문 갱신.omni\n구체화 조각별 상태=정수,모음=file.chunk,갱신()=계산::추가 접기.omni\n".encode())
    driver = (fn(1, "시작", [], "integer", ["return 0"]) +
              fn(2, "처리", [("state0", "integer"), ("part", "file.chunk")], "result<integer,text>",
                 ["return ok(조각별::누적(초기:state0,자료:part))"]) +
              fn(3, "완료", [("prev", "integer")], "result<integer,text>", ["return ok(prev)"]) +
              "4 함수 추가 모듈:계산 범위:패키지\n4-1 입력 이전 종류:정수\n4-2 입력 항목 종류:정수\n4-3 출력 정수\n")
    raw, total = work/"바이트.bin", work/"합.obc"
    payload = bytes(range(256))*2 + b"\xff"
    raw.write_bytes(payload)
    step.write_bytes((driver+"4-4 반환 이전+항목\n").encode())
    run(exe, "build", *app, total)
    fold = ["시작", "처리", "완료", "--read-file"]
    result = json.loads(run(exe, "fold-file", total, *fold, raw))
    assert result["chunks"] == 2 and int(result["root"]["payload"]["value"]) == sum(payload)
    step.write_bytes((driver+"4-4 match value:channel.open<boolean>()\n4-4-1 case pattern:err(why)\n"
                       "4-4-1-1 return 0\n4-4-2 case pattern:ok(handle)\n4-4-2-1 return 이전+항목\n").encode())
    impure = work/"통신.obc"
    run(exe, "build", *app, impure)
    run(exe, "fold-file", impure, *fold, work/"missing", error="E_FOLD_EFFECT")
    assert raw.read_bytes() == payload
    print("함수 연결 · 진폭과 이동, 직접 호출과 같은 실행 파일, 보호 구간과 조각 누적, 통신 효과 거절")


def compare_runs(exe, work, previous):
    import csv
    from check_edit_costs import observations, REPORT
    table = work / "검산.csv"
    with table.open("w", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("구분", "수치"))
        writer.writerows(observations(read(REPORT)["sessions"]))
    for app, data, args, budget in [
            ("정산", TOOLS/"주문금액.csv", ['"단가"', '있음("수량")', '있음("상품")', '[일치(열:"상태",내용:"확정")]', "64"], "64KiB"),
            ("편집비용", table, ['"수치"', "없음", '있음("구분")', "[]", "256"], "1MiB")]:
        direct, linked = work / (app + "-직접.obc"), work / (app + ".obc")
        cases = [(exe, direct), (exe, linked)]
        if previous:
            before = work / (app + "-직전.obc")
            run(previous, "build", direct.with_suffix(".ons"), before)
            assert before.read_bytes() == direct.read_bytes()
            run(previous, "run", linked, "합산시작", error="E_OBC")
            cases.insert(0, (previous, before))
        for limit in ([], ["--run-memory", budget]):
            answers = []
            for runner, image in cases:
                receipt = json.loads(run(runner, *limit, "fold-rows", image, "합산시작", "합산누적", "합산완료",
                                         "--read-file", data, *(v for arg in args for v in ("--arg", arg)),
                                         "--require-ok", "--usage"))
                usage = receipt.pop("usage")
                answers.append(receipt)
                print(image.name, image.stat().st_size, limit, receipt["rows"], usage["instructions"],
                      usage["gcPeakBytes"], usage["collections"])
            assert all(answer == answers[0] for answer in answers)


def measure(exe, work):
    # Alternate the two procedures. Include process launches and all
    # intermediate output, exclude preparation and correctness checks.
    for app in APPS:
        samples = {False: [], True: []}
        for i in range(6):
            for linked in ((False, True) if i % 2 == 0 else (True, False)):
                dest = work / f"{app}-{i}-{linked}.obc"
                start = perf_counter()
                build(exe, app, dest, linked)
                elapsed = perf_counter() - start
                samples[linked].append(round(elapsed * 1000, 1))
                if linked:
                    assert dest.read_bytes() == (work / (app + ".obc")).read_bytes()
        for linked, timings in samples.items():
            print(app, "연결" if linked else "직접", "ms", timings, "중앙값", median(timings))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--measure", action="store_true")
    parser.add_argument("--prior-exe", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise ValueError("Assertions required")
    with TemporaryDirectory(prefix="옴니스 여러 원문 ") as temp:
        home = Path(temp)
        runner = args.exe.resolve(strict=True)
        locations(runner, home)
        module_sources(runner, home)
        module_instances(runner, home)
        function_instances(runner, home)
        queue_instances(runner, home)
        priority_instances(runner, home)
        frame_windows(runner, home)
        text_maps(runner, home)
        applications(runner, home)
        print("여러 원문 직접 실행 · 추가 파일의 오류 줄, 작업 반환, 입력 순서와 검토 판본 대조")
        print("여러 원문 연결 · 두 앱의 숫자와 실패 위치, 한 앱의 판본 변경, 다른 앱의 실행 파일 재현 통과")
        if args.measure or args.prior_exe:
            compare_runs(runner, home, args.prior_exe)
        if args.measure:
            measure(runner, home)
