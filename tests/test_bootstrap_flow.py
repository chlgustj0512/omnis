"""Cross-compile with both Omnis generators and verify execution, identities and rebuilds."""
import argparse
from functools import partial
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

from test_bootstrap_expr import EXE, EXAMPLES, ROOT, compile_program, corpus, digest, equivalent, output, prepare, run, run_examples
from build_expr import FLOW_LINKER, FLOW_SOURCE
from source_fixture import fixed_id, pin

GAME = EXAMPLES / "control/라운드판정.omni"
SIGNALS = [("참", "라운드 종료"), ("거짓", "경기 진행"), ("논리.모름", "신호 대기")]


def verify_game(image, expected_false):
    for signal, result in SIGNALS:
        expected = expected_false if signal == "거짓" else result
        actual = output(EXE, image, ["라운드판정", "--arg", signal])
        assert actual == (0, expected), (image, signal, expected, actual)


def generations(work, expr, flow, out):
    history = [{"generation": 1, "expr": digest(expr), "flow": digest(flow)}]
    for generation in (2, 3):
        new_expr = work / f"expr-{generation}.obc"
        new_flow = work / f"flow-{generation}.obc"
        build = partial(compile_program, compiler=expr, flow_compiler=flow)
        start = time.perf_counter()
        flow_info = build(FLOW_SOURCE, new_flow)
        expr_info = build(work / "식생성기.omni", new_expr)
        assert new_expr.read_bytes() == expr.read_bytes()
        assert new_flow.read_bytes() == flow.read_bytes()
        expr, flow = new_expr, new_flow
        history.append({"generation": generation, "expr": digest(expr), "flow": digest(flow),
                        "exprBuild": expr_info, "flowBuild": flow_info,
                        "elapsedSeconds": round(time.perf_counter() - start, 3)})
    game = work / "game.obc"
    compile_program(GAME, game, compiler=expr, flow_compiler=flow)
    verify_game(game, "경기 진행")
    (out / "문장생성기.obc").write_bytes(flow.read_bytes())
    (out / "라운드판정.obc").write_bytes(game.read_bytes())
    return {"generations": history, "flowCompilerBytes": flow.stat().st_size,
            "exprCompilerBytes": expr.stat().st_size, "gameFromFinalPair": digest(game)}


def canonical_edit(work, compiler, build):
    source = work / "fixed.omni"
    source.write_text(pin(GAME.read_text(encoding="utf8"), "round-flow", 1, True), encoding="utf8")
    original, edited = work / "game.ons", work / "edited.ons"
    run([EXE, "pack", original, source])
    before = json.loads(original.read_bytes())
    uid = fixed_id("round-flow/1/1-3-2-1")
    run([EXE, "patch", original, before["revision"], edited, uid, "value", '"연장 진행"'])
    after = json.loads(edited.read_bytes())
    assert before["revision"] != after["revision"]
    def nodes(doc):
        return {node["id"]: node for node in doc["nodes"]}
    a, b = nodes(before), nodes(after)
    assert a.keys() == b.keys() and [k for k in a if a[k] != b[k]] == [uid]
    for i, (pkg, expect) in enumerate(((original, "경기 진행"), (edited, "연장 진행"))):
        folder = work / f"revision-{i}"
        folder.mkdir()
        equivalent(pkg, folder, compiler, build)
        verify_game(pkg, expect)
        verify_game(folder / "own.obc", expect)
    refused = work / "stale.ons"
    result = subprocess.run([EXE, "patch", edited, before["revision"], refused, uid, "value", '"오류"'],
                            capture_output=True)
    assert result.returncode and b"E_REVISION" in result.stderr and not refused.exists(), result.stderr
    return {"baseRevision": before["revision"], "candidateRevision": after["revision"],
            "changedOnly": uid, "preservedIds": len(a), "signalsPerRevision": 3,
            "staleRejected": True}


def focused(work, compiler, build):
    control = work / "loops.omni"
    control.write_text('''1 함수 주함수
1-1 출력 정수
1-2 변수 합 종류:정수 값:0
1-3 반복 방식:각각 이름:a 모음:[1,2,3,4]
1-3-1 반복 방식:계속
1-3-1-1 조건 값:a=3
1-3-1-1-1 거짓일때
1-3-1-1-1-1 바꾸기 대상:합 값:합*10+a
1-3-1-1-1-2 건너뜀 대상:"1-3"
1-3-1-1-2 참일때
1-3-1-1-2-1 중단 대상:"1-3"
1-4 반복 방식:동안 조건값:합<15
1-4-1 바꾸기 대상:합 값:합+1
1-5 반복 방식:정해진횟수 횟수:2
1-5-1 바꾸기 대상:합 값:합*2
1-6 호출 값:기록()
1-7 반환 합
2 함수 태그
2-1 입력 x 종류:결과<선택<정수>,글자>
2-2 출력 정수
2-3 대조 값:x
2-3-1 경우 패턴:성공(없음)
2-3-1-1 반환 100
2-3-2 경우 패턴:실패(e)
2-3-2-1 반환 200
2-3-3 경우 패턴:성공(있음(y))
2-3-3-1 반환 y
3 함수 기록
3-1 출력 정수
3-2 반환 7
''', encoding="utf8")
    row = equivalent(control, work, compiler, build)
    assert set(row["flowForms"]) == {"break", "continue", "each", "forever", "if", "match",
                                     "return", "store", "times", "while", "drop"}
    cases = [([], "60"), (["태그", "--arg", "성공(없음)"], "100"),
             (["태그", "--arg", '실패("입력")'], "200"), (["태그", "--arg", "성공(있음(9))"], "9")]
    for artifact in (control, work / "own.obc"):
        for args, want in cases:
            assert output(EXE, artifact, args) == (0, want), (artifact, args, output(EXE, artifact, args))
    return {"control": row, "cases": cases, "canonicalEdit": canonical_edit(work, compiler, build)}


def timing(work, expr, flow):
    samples = {kind: [] for kind in ("seed", "expr", "flow")}
    modes = list(samples)
    for trial in range(3):
        hashes = set()
        for mode in modes[trial:] + modes[:trial]:
            image = work / f"{trial}-{mode}.obc"
            start = time.perf_counter()
            if mode == "seed":
                run([EXE, "build", GAME, image])
            else:
                compile_program(GAME, image, compiler=expr, flow_compiler=flow if mode == "flow" else None)
            samples[mode].append(round(1000 * (time.perf_counter() - start), 3))
            hashes.add(digest(image))
        assert len(hashes) == 1
    return {"program": GAME.name, "samplesMs": samples, "generatorPreparationTimed": False,
            "medianMs": {k: statistics.median(v) for k, v in samples.items()}}


def editing_cases(work, expr, build):
    from compare import Trial
    from fixtures import fixtures, package
    cases = {}
    for case in fixtures():
        folder = work / case.name
        folder.mkdir()
        base = package(case, folder)
        trial = Trial(case, base, "omnis-short")
        changed = folder / "candidate.ons"
        changed.write_bytes(trial.view.apply(trial.correct))
        rows = []
        for label, src, expected in (("base", base, case.before), ("after", changed, case.after)):
            target = folder / label
            target.mkdir()
            info = equivalent(src, target, expr, build)
            for artifact in (src, target / "own.obc"):
                assert output(EXE, artifact, [case.entry]) == (0, expected), (case.name, label, artifact)
            rows.append({"revision": json.loads(src.read_bytes())["revision"], "result": expected, **info})
        cases[case.name] = rows
    return {"cases": cases, "modelCalls": 0, "changeSource": "reference commands from the editing fixture"}


def hint_checks(work):
    from compare import PythonWindow, Trial
    from fixtures import fixtures, package
    from omnis_view import LiteralMismatch, literal_hint
    src = next(case for case in fixtures() if case.name == "97-functions")
    pkg = package(src, work)
    trial = Trial(src, pkg, "omnis-short")
    correct = trial.correct
    wrong = {**correct, "row": next(k for k in trial.view.rows if trial.view.literal_value(k) != src.old)}
    try:
        trial.view.apply(wrong)
    except LiteralMismatch:
        hint = literal_hint(trial.view, wrong)
        assert hint["rowsWithRequestedOld"] == [correct["row"]]
    else:
        raise AssertionError("wrong row was accepted")
    candidate = work / "retried.ons"
    requests = [{k: v for k, v in command.items() if k != "window"} for command in (wrong, correct)]
    doc = json.loads(pkg.read_bytes())
    entry_id = next(n["id"] for n in doc["nodes"] if n["kind"] == "function" and
                    n["attributes"].get("name") == src.entry)
    args = [sys.executable, "-X", "utf8", ROOT / "experiments/ai_view/omnis_view.py", pkg, entry_id,
            candidate, "--short", "--row-hints", "--entry", src.entry, "--expect-output", src.after]
    result = subprocess.run(args, input="".join(json.dumps(r)+"\n" for r in requests).encode(),
                            capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr.decode()
    _, rejection, receipt = map(json.loads, result.stdout.splitlines())
    assert rejection["result"] == "rejected" and rejection["hint"] == hint
    assert receipt["verifiedOutput"] == src.after and candidate.read_bytes() == trial.view.apply(correct)
    rejected = work / "twice-rejected.ons"
    fail_args = [rejected if arg == candidate else arg for arg in args]
    failed = subprocess.run(fail_args, input=((json.dumps(requests[0])+"\n")*2).encode(),
                            capture_output=True, timeout=30)
    assert failed.returncode != 0 and not rejected.exists() and len(failed.stdout.splitlines()) == 2
    pkg.write_bytes(candidate.read_bytes())
    try:
        trial.view.apply(wrong)
    except ValueError as exc:
        assert not isinstance(exc, LiteralMismatch) and "revision" in str(exc)
    else:
        raise AssertionError("stale package was accepted")
    view = PythonWindow({"main.py":"def main():\n    a = 0\n    c = 2\n    d = 2\n" +
                         "".join(f"    b{i} = 7\n" for i in range(5)) + "    return a\n"}, "main", short=True)
    ambiguous = literal_hint(view, {"row":"1", "old":7})
    two = literal_hint(view, {"row":"1", "old":2})
    missing = literal_hint(view, {"row":"1", "old":3})
    assert ambiguous["matchingCount"] == 5 and "rowsWithRequestedOld" not in ambiguous
    assert two["matchingCount"] == 2 and len(set(two["rowsWithRequestedOld"])) == 2
    assert missing["matchingCount"] == 0 and missing["rowsWithRequestedOld"] == []
    return {"cliRetry": rejection, "verifiedOutput": receipt["verifiedOutput"],
            "staleHint": False, "rejectedTwiceWithoutPublication": True,
            "manyMatches": ambiguous, "twoMatches": two, "noMatches": missing}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=["examples", "focused", "corpus", "self", "time", "ai", "hints"])
    parser.add_argument("--out", type=Path, default=ROOT / "output/bootstrap-flow-0.23")
    parser.add_argument("--reference-exe", type=Path, default=EXE, help="corpus에서 대조할 기본 C 빌드")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        work = Path(tmp)
        expr = prepare(work)
        flow = work / "flow.obc"
        run([EXE, "build", FLOW_SOURCE, flow])
        build = partial(compile_program, flow_compiler=flow)
        if args.suite == "self":
            report = generations(work, expr, flow, args.out)
        elif args.suite == "corpus":
            report = corpus(work, expr, args.reference_exe.resolve(), build)
        elif args.suite == "examples":
            report = run_examples(work, expr, args.out, build)
        elif args.suite == "focused":
            report = focused(work, expr, build)
        elif args.suite == "ai":
            report = editing_cases(work, expr, build)
        elif args.suite == "hints":
            report = hint_checks(work)
        else:
            report = timing(work, expr, flow)
    reference = args.reference_exe if args.suite == "corpus" else EXE
    report.update(linkerSha256=digest(FLOW_LINKER), referenceSha256=digest(reference))
    (args.out / (args.suite + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print("PASS", args.suite)
