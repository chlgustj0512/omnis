"""Review the real locked consumer, then build each revision separately as the oracle."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_linked_units import FULL, PUBLIC, libraries, main
from check_refactor import digest, group, run
from check_target import inspect
from effect_examples import EXAMPLES
from source_fixture import fixed_id, pin
from test_channels import choose, fn

INPUT = fixed_id("lib/0/1-1")
OTHER = fixed_id("new-input")
CURRENT = fn(1, "처리" + PUBLIC, [("수치", "signed<13>")], "integer", ["return 7"])


def package(exe, home, label, body, key="lib", replace=None):
    text = pin(body, key, 0, True)
    if replace:
        assert text.count(replace[0]) == 1
        text = text.replace(*replace)
    src = home / (label + ".omni")
    src.write_bytes(text.encode())
    target = src.with_suffix(".ons")
    run(exe, "pack", target, src)
    return target


def lock(exe, lib):
    path = lib.with_suffix(".lock")
    run(exe, "lock", path, lib, "M", "A")
    return path


def consumer(home, name, app, manifest, *packages):
    path = home / (name + ".omni")
    path.write_bytes(pin(app, name, 0, True).encode())
    return ["--consumer", name, manifest, path, *packages]


def review(exe, candidate, *groups, expected, focus=None, seed=False):
    args = [exe, "review-upgrade", candidate]
    if focus:
        args.append(focus)
    for g in groups:
        args.extend(g)
    saved = group(candidate.parent)
    result = subprocess.run(args, cwd=candidate.parent, capture_output=True, timeout=90)
    assert group(candidate.parent) == saved
    assert not result.stderr and result.returncode in (0, 1), result
    report = json.loads(result.stdout)
    assert report["candidateRevision"] == json.loads(candidate.read_bytes())["revision"]
    rows = report["consumers"]
    assert [row["label"] for row in rows] == [g[1] for g in groups]
    assert [row["status"] for row in rows] == expected, rows
    needs = any(status not in {"checked", "not-imported"} for status in expected)
    assert report["needsReview"] is needs and result.returncode == int(needs)
    if not seed:
        assert report["executed"] is report["published"] is False
        for group_args, row in zip(groups, rows, strict=True):
            if "diagnostic" in row or row["status"] == "not-imported":
                assert "candidateInputKey" not in row
            elif "--source" in group_args:
                assert "sourceTextSha256" not in row
                assert row["candidateInputKey"] == "v2." + row["sourceSetSha256"] + "." + row["candidateLockSha256"]
            else:
                assert row["candidateInputKey"] == "v1." + row["sourceTextSha256"] + "." + row["candidateLockSha256"]
    if focus:
        assert report["declarationId"] == focus and report["selectionStatus"] == "observed"
    else:
        assert report["selectionStatus"] == "all-uses" and "declarationId" not in report
        assert "declarationInCandidate" not in report
    return rows


def actual(exe, entry, lib, want, error=None, *, output=None):
    _, label, _, src, *_ = entry
    out = src.parent / (output or f"{label}-{lib.stem}.obc")
    flags = ["--lock", lib.with_suffix(".lock"), "--library", lib]
    report = inspect(exe, src, *flags, error=error)
    assert inspect(exe, src, *flags, *FULL, error=error) == report
    run(exe, "build", src, out, *flags, error=error)
    if error:
        assert not out.exists()
        return report["error"]
    assert digest(out) == report["sha256"]
    assert run(exe, "run", out) == want
    return report


def consumer_budgets(exe, seed, lib, valid):
    # Each array is valid JSON but not a lock. Four independent reads cost
    # 4 * 250001 ticks, just over a single consumer's allowance.
    wrong = lib.parent / "array.lock"
    wrong.write_bytes(b"[" + b"0," * 249999 + b"0]")
    broken = [["--consumer", f"bad{i}", wrong, *valid[3:]] for i in range(4)]
    for runner in (exe, seed):
        if not runner:
            continue
        options = dict(focus=INPUT, seed=runner == seed)
        good, = review(runner, lib, valid, expected=["checked"], **options)
        bad, = review(runner, lib, broken[0], expected=["baseline-error"], **options)
        assert bad["diagnostic"]["code"] == "E_PACKAGE"
        rows = review(runner, lib, *broken, valid, expected=["baseline-error"] * 4 + ["checked"], **options)
        assert rows == [dict(bad, label=g[1]) for g in broken] + [good]


def boundaries(exe, root, seed):
    old = package(exe, root, "old", CURRENT)
    narrow = package(exe, root, "small", CURRENT.replace("<13>", "<8>"))
    fresh = package(exe, root, "fresh", CURRENT, replace=(INPUT, OTHER))
    manifest = lock(exe, old)
    future = lock(exe, narrow)
    lock(exe, fresh)
    values = (-129, -128, 0, 127, 128)
    entries = [consumer(root, "case" + str(i), main(f"A::처리(수치:{v})"), manifest, old)
               for i, v in enumerate(values)]
    consumer_budgets(exe, seed, old, entries[2])
    if seed:
        # Keep the IDs fixed. A retry must compare the entire encoded
        # revision, including the BOM, without accepting an encoding change.
        plain, marked = root/"plain.omni", root/"marked.omni"
        app = entries[2][3]
        run(seed, "bind", plain, manifest, app, old)
        marked.write_bytes(b"\xef\xbb\xbf"+app.read_bytes())
        encoded = root/"encoded.omni"
        run(seed, "bind", encoded, manifest, marked, old)
        assert encoded.read_bytes() == b"\xef\xbb\xbf"+plain.read_bytes()
        saved = group(root)
        for target, source, other in [(plain, app, marked), (encoded, marked, app)]:
            run(seed, "bind", target, manifest, source, old)
            run(seed, "bind", target, manifest, other, old, error="E_CONFLICT")
        assert saved == group(root)
    statuses = ["candidate-error" if not -128 <= v <= 127 else "contract-changed" for v in values]
    rows = review(exe, narrow, *entries, expected=statuses)
    if seed:
        previous = review(seed, narrow, *entries, expected=[s if s == "candidate-error" else "checked"
                                                            for s in statuses], focus=INPUT, seed=True)
        assert not any("changedContracts" in r for r in previous)
    for entry, row, status in zip(entries, rows, statuses):
        actual(exe, entry, old, "7")
        assert row["baseLockSha256"] == digest(manifest)
        assert row["candidateLockSha256"] == digest(future)
        assert row["sourceTextSha256"] == digest(entry[3])
        if status == "candidate-error":
            issue = actual(exe, entry, narrow, None, "E_RANGE")
            d = row["diagnostic"]
            assert all(d[k] == issue[k] for k in ("id", "path", "line", "code", "message", "contract"))
            assert d["previousContract"]["id"] == d["contract"]["id"] == INPUT
            assert d["previousContract"]["declaredType"] == "signed<13>"
            assert d["contract"]["declaredType"] == "signed<8>"
        else:
            actual(exe, entry, narrow, "7")
            assert "changedReferences" not in row and "changedImplementations" not in row
            change, = row["changedContracts"]
            assert change["change"] == "type" and change["exampleUse"]["id"] == fixed_id(entry[1] + "/0/1-2")
            assert change["before"]["id"] == change["after"]["id"] == INPUT
            assert change["after"]["alias"] == "A" and change["after"]["name"] == "수치"
            assert (change["beforeType"], change["afterType"]) == ("signed<13>", "signed<8>")

    implicit = consumer(root, "implicit", main("A::처리(0)"), manifest, old)
    bound = consumer(root, "bound", main("A::처리(수치:0)").replace("수치:", f'수치@"{INPUT}":'), manifest, old)
    rows = review(exe, fresh, entries[2], implicit, bound, focus=INPUT,
                  expected=["reference-changed", "reference-changed", "candidate-error"])
    for row, entry, label in zip(rows, [entries[2], implicit], ["수치", ""]):
        change, = row["changedReferences"]
        assert (change["beforeId"], change["afterId"]) == (INPUT, OTHER)
        assert entry[3].read_bytes()[change["startByte"]:change["endByte"]].decode() == label
        assert {c["change"] for c in row["changedContracts"]} == {"only-before", "only-after"}
        actual(exe, entry, fresh, "7")
    assert rows[2]["diagnostic"]["code"] == "E_ID"
    actual(exe, bound, old, "7")
    actual(exe, bound, fresh, None, "E_ID")
    if seed:
        print("입력 범위 · 씨앗과 현재판 모두 범위 밖 2건 거절, 범위 안 3건의 조건 변경 경고 0 → 3")


def compare_pair(exe, root, name, a, b, expr, status, before, after, replace=None):
    home = root / name
    home.mkdir()
    old = package(exe, home, "first", a)
    new = package(exe, home, "second", b, replace=replace)
    entry = consumer(home, "app", main(expr), lock(exe, old), old)
    future = lock(exe, new)
    row, = review(exe, new, entry, expected=[status])
    assert row["candidateLockSha256"] == digest(future)
    actual(exe, entry, old, before)
    actual(exe, entry, new, after)
    return row


def shapes(exe, home):
    def narrower(source):
        return source.replace("signed<13>", "signed<8>")

    result = fn(1, "점수" + PUBLIC, [], "signed<13>", ["return signed<13>.of(7)"])
    row = compare_pair(exe, home, "output", result, narrower(result), "integer.widen(A::점수())",
                       "contract-changed", "7", "7")
    change, = row["changedContracts"]
    assert change["after"]["kind"] == "output" and change["after"]["id"] == INPUT

    # The caller sees a list of outer records and never names the inner field.
    nested = ("1 record 안쪽" + PUBLIC + "\n1-1 field 값 type:signed<13>\n"
              "2 record 겉" + PUBLIC + "\n2-1 field 내부 type:안쪽\n"
              + fn(3, "생성" + PUBLIC, [], "list<겉>", ["return [겉(내부:안쪽(값:1))]"]))
    row = compare_pair(exe, home, "nested", nested, narrower(nested), "list.length(A::생성())",
                       "contract-changed", "1", "1")
    change, = row["changedContracts"]
    assert change["after"]["kind"] == "field" and change["after"]["id"] == INPUT
    assert change["exampleUse"]["path"] == "1-2"

    # The consumer only passes the list along. The nested record, fields
    # and call sites retain their IDs in both directions.
    plain = nested + fn(4, "크기" + PUBLIC, [("자료", "list<겉>")], "integer", ["return list.length(자료)"])
    restricted = plain.replace("안쪽" + PUBLIC, "안쪽" + PUBLIC + " construct:module")
    forward = "A::크기(A::생성())"
    for label, old, new, flags in (("restrict", plain, restricted, (None, "module")),
                                   ("release", restricted, plain, ("module", None))):
        row = compare_pair(exe, home, label, old, new, forward, "contract-changed", "1", "1")
        assert "changedImplementations" not in row and "changedReferences" not in row
        change, = row["changedContracts"]
        assert change["change"] == "construct"
        assert change["before"]["id"] == change["after"]["id"] == fixed_id("lib/0/1")
        assert (change["before"].get("construct"), change["after"].get("construct")) == flags
    compare_pair(exe, home, "same-scope", restricted, restricted.replace("construct:module", "생성:모듈"),
                 forward, "checked", "1", "1")

    # A type's visible name can stay the same even as its nominal ID changes.
    row = compare_pair(exe, home, "nominal", nested, nested, "list.length(A::생성())",
                       "contract-changed", "1", "1", (fixed_id("lib/0/2"), OTHER))
    change, = [s for s in row["changedContracts"] if s["change"] == "type"]
    assert change["beforeType"] == ["list", ["record", fixed_id("lib/0/2")]]
    assert change["afterType"] == ["list", ["record", OTHER]]
    compare_pair(exe, home, "wider", CURRENT, CURRENT.replace("<13>", "<14>"), "A::처리(1)",
                 "contract-changed", "7", "7")
    compare_pair(exe, home, "spelling", CURRENT, CURRENT.replace("signed", "부호정수").replace(" input ", " 입력 "),
                 "A::처리(1)", "checked", "7", "7")


def behavior(exe, home, seed):
    helper = fn(1, "local module:M", [("n", "integer")], "integer",
                [choose("n=0", "return 7", "return local(n-1)")])
    api = fn(2, "측정" + PUBLIC, [], "integer", ["return local(2)"])
    unused = fn(3, "other" + PUBLIC, [], "integer", ["return 12"])
    lib = helper + api + unused
    row = compare_pair(exe, home, "helper", lib, lib.replace("return 7", "return 9"),
                       "A::측정()", "implementation-changed", "7", "9")
    assert "changedContracts" not in row and "changedReferences" not in row
    diff, = row["changedImplementations"]
    assert diff["before"]["id"] == diff["after"]["id"] == fixed_id("lib/0/1")
    assert diff["beforeSha256"] != diff["afterSha256"] and diff["exampleUse"]["path"] == "1-2"
    if seed:
        folder = home / "helper"
        entry = ["--consumer", "app", folder / "first.lock", folder / "app.omni", folder / "first.ons"]
        review(seed, folder / "second.ons", entry, expected=["checked"], focus=fixed_id("lib/0/1"), seed=True)
    compare_pair(exe, home, "unused", lib, lib.replace("return 12", "return 99"),
                 "A::측정()", "checked", "7", "7")
    compare_pair(exe, home, "equivalent", CURRENT, CURRENT.replace("return 7", "return 6+1"),
                 "A::처리(1)", "implementation-changed", "7", "7")
    compare_pair(exe, home, "renumber", CURRENT, CURRENT.replace("1-3 return", "1-9 return"),
                 "A::처리(1)", "checked", "7", "7", (fixed_id("lib/0/1-9"), fixed_id("lib/0/1-3")))
    print("본문 대조 · 재귀 호출 7 → 9와 결과가 같은 계산 변경 표시, 미사용 변경과 단순 재번호 제외")


def isolation(exe, root):
    home = root / "isolation"
    home.mkdir()
    # A and B have the same public spelling. The libraries arrive in reverse order.
    _, manifest, _, other, _, old = libraries(exe, home, [CURRENT, CURRENT])
    candidate = package(exe, home, "third", CURRENT.replace("<13>", "<8>"), key="u-0")
    only_b = consumer(home, "ignore", main("B::처리(7)"), manifest, other, old)
    both = consumer(home, "both", main("A::처리(8)+B::처리(7)"), manifest, other, old)
    wrong_input = consumer(home, "wrong", main("A::처리(128)"), manifest, other, old)
    broken = consumer(home, "syntax", main("A::처리(1]"), manifest, other, old)
    stale = consumer(home, "stale", main("1"), manifest, candidate, other)
    single = consumer(home, "one", main("A::처리(7)"), lock(exe, other), other)
    missing = ["--consumer", "missing", manifest, home / "void.omni", other, old]
    cases = [broken, both, wrong_input, only_b, stale, missing, single]
    statuses = ["baseline-error", "contract-changed", "candidate-error", "checked",
                "baseline-error", "baseline-unverified", "not-imported"]
    rows = review(exe, candidate, *cases, expected=statuses)
    reverse = review(exe, candidate, *reversed(cases), expected=statuses[::-1])
    assert rows == reverse[::-1]
    assert [rows[i]["diagnostic"]["code"] for i in (0, 2, 4, 5)] == ["E_SYNTAX", "E_RANGE", "E_REVISION", "E_IO"]
    assert "contract" not in rows[0]["diagnostic"] and "contract" not in rows[4]["diagnostic"]
    change, = rows[1]["changedContracts"]
    assert change["after"]["id"] == fixed_id("u-0/0/1-1") and change["after"]["alias"] == "A"
    assert "changedContracts" not in rows[3] and "candidateLockSha256" not in rows[6]
    for code, args in [("E_ID", [fixed_id("unknown"), *both]), ("E_IMPORT", [*both, *both])]:
        run(exe, "review-upgrade", candidate, *args, error=code)
    new_lock = home / "future.lock"
    run(exe, "lock", new_lock, other, "M", "B", candidate, "M", "A")
    assert digest(new_lock) == rows[1]["candidateLockSha256"]
    guard = ["--expect-inputs", rows[1]["candidateInputKey"]]
    linked = ["--lock", new_lock, "--library", candidate, "--library", other]
    assert inspect(exe, both[3], *guard, *linked) == inspect(exe, both[3], *linked)
    inspect(exe, only_b[3], *guard, *linked, error="E_INPUT_SOURCE")
    # A sibling package can change while the candidate, IDs, app and result
    # all stay the same. Checking only the selected package would miss it.
    sibling = package(exe, home, "sibling", CURRENT.replace("return 7", "return 6+1"), key="u-1")
    altered = home / "sibling.lock"
    run(exe, "lock", altered, sibling, "M", "B", candidate, "M", "A")
    pair = ["--lock", altered, "--library", candidate, "--library", sibling]
    assert run(exe, "run", both[3], *pair) == "14"
    inspect(exe, both[3], *pair, *guard, error="E_INPUT_LOCK")
    dest = home / "sibling.obc"
    run(exe, "build", both[3], dest, *pair, *guard, error="E_INPUT_LOCK")
    assert not dest.exists()
    print("동일 결과 · 다른 의존 패키지만 교체해도 14를 반환하는 조합에서 검토한 잠금과 차이 확인")
    for lib, path in [(old, manifest), (candidate, new_lock)]:
        assert run(exe, "run", both[3], "--lock", path, "--library", other, "--library", lib) == "14"
    print("패키지 분리 · 앱 7개 정순·역순 동일, 같은 이름의 두 패키지에서 선택한 입력만 표시")


def boards(exe, home):
    directory = EXAMPLES.parent / "upgrades"
    candidate = directory / "후보.ons"
    inputs = [["--consumer", name, directory / f"{name}.lock", directory / f"{name}.omni", directory / package]
              for name, package in (("전광판", "v1.ons"), ("안내판", "v2.ons"))]
    broken, valid = review(exe, candidate, *inputs, expected=["candidate-error", "contract-changed"])
    diagnostic = broken["diagnostic"]
    assert diagnostic["code"] == "E_TYPE" and diagnostic["path"] == "1-2"
    assert diagnostic["previousContract"]["declaredType"] == "정수"
    assert diagnostic["contract"]["name"] == "점수" and diagnostic["contract"]["declaredType"] == "글자"
    added, = valid["changedContracts"]
    assert added["change"] == "only-after" and added["after"]["name"] == "별명"
    for entry, row, alias, want in zip(inputs, (broken, valid), ("리그", "기록실"), ("7", "합격")):
        _, label, old_lock, src, old = entry
        assert run(exe, "run", src, "--lock", old_lock, "--library", old) == want
        new_lock = home / (label + ".lock")
        run(exe, "lock", new_lock, candidate, "경기", alias)
        assert row["candidateLockSha256"] == digest(new_lock)
        flags = ["--lock", new_lock, "--library", candidate]
        error = "E_TYPE" if row is broken else None
        image = home / (label + ".obc")
        run(exe, "build", src, image, *flags, error=error)
        if error:
            assert not image.exists() and inspect(exe, src, *flags, error=error)["error"]["path"] == "1-2"
        else:
            assert run(exe, "run", image) == want
    print("같은 후보 · 전광판은 점수 자료형 오류, 안내판은 별명 칸 추가 후에도 합격 출력")


def deep(exe, home, leaves=256):
    # No single caller names the changed leaf. The review has to follow all
    # branches without attributing the leaf's edit to every intermediate caller.
    def part(i):
        body = "1" if i >= leaves else f"f{i*2}()+f{i*2+1}()"
        scope = PUBLIC if i == 1 else " module:M"
        return fn(i, f"f{i}" + scope, [], "integer", ["return " + body])

    text = "".join(part(i) for i in range(1, 2*leaves))
    revised = text.removesuffix("return 1\n") + "return 2\n"
    row = compare_pair(exe, home, "tree", text, revised, "A::f1()", "implementation-changed",
                       str(leaves), str(leaves+1))
    change, = row["changedImplementations"]
    assert change["after"]["id"] == fixed_id(f"lib/0/{2*leaves-1}")
    assert change["exampleUse"]["id"] == fixed_id("app/0/1-2")
    print(f"간접 호출 · {2*leaves-1}개 함수 중 바뀐 함수 하나 확인, 실행값 {leaves} → {leaves+1}")


def effects(exe):
    entry = ["--consumer", "display", EXAMPLES / "기준.lock", EXAMPLES / "안내판.omni", EXAMPLES / "기준.ons"]
    row, = review(exe, EXAMPLES / "후보.ons", entry, expected=["effects-changed"])
    effect, = row["changedEffects"]
    assert {op["operation"] for op in effect["added"]} == {"file.open_read", "file.byte_at"}
    assert effect["sites"][0]["statement"]["path"] == "1-4"
    assert row["changedImplementations"] and "changedReferences" not in row


def review_inputs(exe, root):
    """A valid build and a build of the reviewed inputs are separate properties."""
    home = root / "review-inputs"
    home.mkdir()
    old = package(exe, home, "base", CURRENT)
    candidate = package(exe, home, "unused", CURRENT + fn(2, "추가", [], "integer", ["return 10"]))
    other = package(exe, home, "different", CURRENT.replace("return 7", "return 8"))
    base_lock, reviewed_lock, other_lock = [lock(exe, lib) for lib in (old, candidate, other)]
    entry = consumer(home, "app", main("A::처리(7)"), base_lock, old)
    src = entry[3]
    row, = review(exe, candidate, entry, expected=["checked"])
    assert row["baseLockSha256"] == digest(base_lock)
    assert row["candidateLockSha256"] == digest(reviewed_lock) != digest(base_lock)
    assert row["sourceTextSha256"] == digest(src)
    actual(exe, entry, candidate, "7")

    # A mismatched revision is already rejected, without publishing a file.
    wrong = home / "wrong.obc"
    run(exe, "build", src, wrong, "--lock", other_lock, "--library", candidate, error="E_REVISION")
    assert not wrong.exists()

    # Replacing both files is valid. The source is unchanged but this is
    # a different candidate and a new review sees the changed function.
    alternate, = review(exe, other, entry, expected=["implementation-changed"])
    assert alternate["candidateLockSha256"] == digest(other_lock) != row["candidateLockSha256"]
    assert alternate["sourceTextSha256"] == row["sourceTextSha256"]
    actual(exe, entry, other, "8")

    # Keep the name, fixed IDs and original candidate. Both reviews say
    # "checked", but the input text and resulting behavior have changed.
    updated = consumer(home, "app", main("A::처리(7) + 2"), base_lock, old)
    assert updated == entry
    edited, = review(exe, candidate, updated, expected=["checked"])
    assert edited["sourceTextSha256"] == digest(src) != row["sourceTextSha256"]
    assert edited["candidateLockSha256"] == row["candidateLockSha256"]
    actual(exe, updated, candidate, "9", output="edited.obc")
    print("검토 입력 · 잠금만 바꾸면 거절, 검토한 쌍 7, 다른 쌍 8, 앱 변경 9")


def suite(exe, seed, home):
    boundaries(exe, home, seed)
    shapes(exe, home)
    behavior(exe, home, seed)
    isolation(exe, home)
    boards(exe, home)
    deep(exe, home)
    effects(exe)
    review_inputs(exe, home)
    print("판본 검토 · 입력·출력·묶음·고정 ID·본문·파일 효과와 실제 빌드 결과 대조")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--seed", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as work:
        suite(args.exe.resolve(strict=True), args.seed.resolve(strict=True) if args.seed else None, Path(work))
