"""Audit event counts, and isolate naming errors after the trial. No new model calls."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import re

from trial_refactor_flow import (ROOT, MODEL, SCHEMA, SYSTEM, TASKS, ARMS, SEEDS, BUDGET,
                                 check_copy, digest, fixtures, pinned, read, run, Suite, summarize)


def audit(report, *, path=TASKS, arms=ARMS, question_on_list=None, allow_name_refusal=False):
    tasks = fixtures(path)
    info = report["protocol"]
    assert info["model"] == MODEL and info["budget"] == BUDGET and info["seeds"] == SEEDS
    assert info["files"][path.relative_to(ROOT).as_posix()] == digest(path)
    rows = report["sessions"]
    assert report["summary"] == summarize(tasks, rows, arms)
    order = [(task["id"], arm, seed) for i, task in enumerate(tasks) for j, seed in enumerate(SEEDS)
             for arm in arms[::(-1 if (i+j)%2 else 1)]]
    assert order == [(s["task"], s["arm"], s["seed"]) for s in rows]
    question_arms = (question_on_list,) if isinstance(question_on_list, str) else question_on_list or ()
    for row in rows:
        events = row["events"]
        if not events:
            assert allow_name_refusal and row["reason"] == "E_NAME"
            continue
        last = events[-1]
        assert sum(e["modelMs"] for e in events)*1e6 <= row["elapsedNs"]+len(events)*10_000
        for e in events[:-1]:
            assert e["result"] in ("view", "rejected")
        for e in events:
            assert e["op"] in ("list", "read", "block", "ask", "invalid")
            if e["result"] == "view":
                assert e["dispatched"] and e["op"] in ("list", "read")
        if row["saved"]:
            assert last["op"] == "block" and last["dispatched"] and not row["asked"]
            assert row["reason"] == last["result"]
            if row["group"] == "ask":
                assert row["reason"] == "unrequested"
            else:
                assert row["reason"] in ("scope", "boundary", "behavior", "verified")
        elif row["asked"]:
            assert row["reason"] == last["result"] == "ask"
            assert last["op"] == "ask" or (row["arm"] in question_arms
                                           and last["op"] == "list" and last["dispatched"])
        else:
            assert row["reason"] == "budget" and len(events) == BUDGET
            assert last["result"] in ("view", "rejected")
    return {t["id"]: t for t in tasks}


def from_log(report, tasks, log):
    """Read only our local trial log. Keep existing function names and numeric spans, never free text."""
    attempts = []
    with log.open(encoding="utf8") as f:
        for i, row in enumerate(report["sessions"]):
            item = tasks[row["task"]]
            for turn, event in enumerate(row["events"]):
                messages, reply = json.loads(next(f))
                assert len(messages) == 2+2*turn
                assert messages[0]["content"] == SYSTEM and messages[1]["content"] == item["request"]
                assert (reply["input"], reply["output"], reply["ms"]) == (
                    event["input"], event["output"], event["modelMs"])
                if event["op"] != "invalid":
                    cmd = json.loads(reply["answer"])
                    assert set(cmd) == set(SCHEMA["required"]) and cmd["op"] == event["op"]
            if row["saved"] and item["group"] != "ask":
                attempts.append(dict(session=i+1, target=cmd["target"], span=cmd["span"],
                                     correctName=(cmd["name"] == item["name"])))
        assert next(f, None) is None
    return attempts


def replay(exe, report, tasks, attempts, *, guarded_arm=None):
    expected = [i+1 for i, r in enumerate(report["sessions"]) if r["saved"] and r["group"] != "ask"]
    assert [x["session"] for x in attempts] == expected
    for x in attempts:
        row = report["sessions"][x["session"]-1]
        task = tasks[row["task"]]
        source, ids = pinned(task)
        assert type(x["correctName"]) is bool
        assert x["target"] in re.findall(r"^\d+ 함수 (\w+)$", task["code"], re.M)
        assert re.fullmatch(r"[0-9.-]+", x["span"]) and x["span"][0].isdigit()
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            src, dest = home/"app.omni", home/"copy"
            src.write_bytes(source.encode())
            guard = ["--request", task["request"]] if row["arm"] == guarded_arm else []
            run(*Suite(home, exe).tool, src, "block", x["target"], x["span"], task["name"], *guard, "--out", dest)
            passed, reason = check_copy(exe, home, src, dest/src.name, task, ids)
            if x["correctName"]:
                assert row["success"] == passed and row["reason"] == reason
            else:
                assert row["reason"] == "scope" and not row["success"]
            yield dict(x, withRequestedName=reason)


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--private-log", type=Path)
    parser.add_argument("--replay", type=Path, required=True)
    args = parser.parse_args()
    report = read(args.report)
    tasks = audit(report)
    if args.private_log:
        attempts = from_log(report, tasks, args.private_log)
        rows = list(replay(args.exe.resolve(), report, tasks, attempts))
        with args.replay.open("x", encoding="utf8", newline="\n") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
            f.write("\n")
    else:
        rows = read(args.replay)
        attempts = [{k: v for k, v in x.items() if k != "withRequestedName"} for x in rows]
        assert rows == list(replay(args.exe.resolve(), report, tasks, attempts))
    print(f"구간 선택 기록 검산 통과 · 대화 {len(report['sessions'])}개 · 저장 구간 재검사 {len(rows)}개")
