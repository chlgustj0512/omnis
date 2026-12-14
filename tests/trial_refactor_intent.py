"""Paired guarded and unguarded model sessions, plus an independent no-model path."""
import argparse
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from audit_flow import audit, replay
from trial_bound_refactor import flow, session, version

TASKS = flow.ROOT/"tests/intent_cases.json"
PLAN = flow.ROOT/"docs/implementation/REFACTOR-INTENT-PLAN.md"
ARMS = ["bound", "guarded"]


def protocol(exe):
    info = version(exe)
    for p in (TASKS, PLAN, Path(__file__), flow.ROOT/"tests/audit_flow.py"):
        info["files"][p.relative_to(flow.ROOT).as_posix()] = flow.digest(p)
    return dict(info, arms=ARMS)


def write(path, data):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def direct(task, exe):
    # Exercise public preview, then revalidate its basis in a fresh block
    # command before scoring a copy. Never save in the source folder.
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        src, dest = home/"app.omni", home/"copy"
        code, ids = flow.pinned(task)
        src.write_bytes(code.encode())
        original = flow.digest(src)
        cli = [*flow.Suite(home, exe).tool, src]
        request = task["request"]
        start = perf_counter_ns()
        from refactor_assist import Refusal, requested_name
        try:
            requested_name(request)
        except Refusal as exc:
            if not str(exc).startswith("E_NAME "):
                raise
            flow.run(*cli, "assist", request, "--direct", error="E_NAME")
            assert flow.digest(src) == original and not dest.exists()
            return dict(task=task["id"], group=task["group"], intent={}, tools=0,
                        saved=False, success=False, reason="E_NAME", elapsedNs=perf_counter_ns()-start)
        preview = json.loads(flow.run(*cli, "assist", request, "--direct"))
        info = dict(task=task["id"], group=task["group"], intent=preview["intent"],
                    tools=sum(e["dispatched"] for e in preview["events"]))
        if preview["status"] == "ask":
            info.update(saved=False, success=False, reason="ask")
        else:
            assert preview["status"] == "candidate"
            info["tools"] += 1
            flow.run(*cli, "block", preview["target"], preview["span"], preview["name"],
                     "--request", request, "--expect", preview["report"]["basis"], "--out", dest)
            if task["group"] == "ask":
                done, reason = False, "unrequested"
            else:
                done, reason = flow.check_copy(exe, home, src, dest/src.name, task, ids)
            info.update(saved=True, success=done, reason=reason, span=preview["span"])
        assert flow.digest(src) == original and dest.exists() == info["saved"]
        return dict(info, elapsedNs=perf_counter_ns()-start)


def recheck_log(report, tasks, exe, path):
    """Recreate actual tool messages, menus, dispatches and outcomes from the private trace."""
    sys.path.insert(0, str(flow.ROOT/"experiments/ai_view"))
    import model_trials
    assert model_trials.OPTIONS == report["protocol"]["options"]
    with path.open(encoding="utf8") as stream:
        for i, row in enumerate(report["sessions"], 1):
            task = tasks[row["task"]]
            answers = []
            def infer(messages, seed, model, schema):
                original, reply = json.loads(next(stream))
                assert messages == original and model == flow.MODEL
                assert seed == row["seed"] + len(answers)
                answers.append(reply["answer"])
                return reply
            actual = session(task, row["arm"], row["seed"], exe, infer, StringIO())
            assert actual | dict(elapsedNs=row["elapsedNs"]) == row, i
            if not row["saved"] or task["group"] == "ask":
                continue
            selection = json.loads(answers[-1])
            parts = selection["pick"].split(" ")
            if parts[0] == "manual":
                ends = selection["detail"].strip().split("..")
                span = ends[0] if ends[0] == ends[-1] else "..".join(ends)
            else:
                assert parts[0] == "block"
                span = parts[2]
            yield dict(session=i, target=parts[1], span=span, correctName=True)
        assert next(stream, None) is None


def verify(report, tasks, exe, evidence):
    rows = evidence["direct"]
    assert len(rows) == len(tasks)
    for task, row in zip(tasks.values(), rows, strict=True):
        assert row["elapsedNs"] > 0
        assert direct(task, exe) | dict(elapsedNs=row["elapsedNs"]) == row
    by_id = {r["task"]: r for r in rows}
    recorded = evidence["replay"]
    locations = {r["session"]: r for r in recorded}
    for i, row in enumerate(report["sessions"], 1):
        task = tasks[row["task"]]
        assert row["group"] == task["group"]
        for e in row["events"]:
            assert e["bodyBytes"] > e["schemaBytes"] > 0
        if not row["events"]:
            assert row["reason"] == by_id[row["task"]]["reason"] == "E_NAME"
            continue
        if row["arm"] == "guarded":
            intent = by_id[row["task"]]["intent"]
            if row["events"][-1]["op"] == "list" and row["asked"]:
                assert "question" in intent
            if row["saved"]:
                assert intent["spans"] and "question" not in intent
                if i in locations:
                    assert locations[i]["target"] == intent["target"] and locations[i]["span"] in intent["spans"]
    assert all(r["correctName"] for r in recorded)
    attempts = [{k: v for k, v in x.items() if k != "withRequestedName"} for x in recorded]
    assert recorded == list(replay(exe, report, tasks, attempts, guarded_arm="guarded"))


def main():
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=flow.ROOT/"build/first/omnis.exe")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path)
    mode.add_argument("--report", type=Path)
    parser.add_argument("--private-log", type=Path)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    exe = args.exe.resolve()
    if args.run:
        flow.live(flow.fixtures(TASKS), exe, args.run, arms=ARMS, session=session, protocol=protocol)
        return
    assert args.replay
    report = flow.read(args.report)
    tasks = audit(report, path=TASKS, arms=ARMS, question_on_list="guarded")
    assert report["protocol"]["arms"] == ARMS
    assert report["protocol"]["files"][PLAN.relative_to(flow.ROOT).as_posix()] == flow.digest(PLAN)
    if args.private_log:
        attempts = list(recheck_log(report, tasks, exe, args.private_log))
        checked = list(replay(exe, report, tasks, attempts, guarded_arm="guarded"))
        rows = [direct(task, exe) for task in tasks.values()]
        write(args.replay, dict(replay=checked, direct=rows))
    else:
        verify(report, tasks, exe, flow.read(args.replay))
    print(f"요청 대조 기록 검산 통과 · 대화 {len(report['sessions'])}개 · 모델 없는 요청 {len(tasks)}개")


if __name__ == "__main__":
    main()
