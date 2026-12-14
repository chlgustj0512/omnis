"""Recount paired sessions and reproduce saved boundaries without publishing model conversations."""
import argparse
import json
from pathlib import Path

from audit_flow import audit, replay
from refactor_assist import RULE, Session, decode
from trial_bound_refactor import ARMS, TASKS, flow


def size(data):
    return len(flow.wire(data).encode())


def review_private(report, tasks, log):
    """Check every recorded dispatch against the message history and dynamic response schema."""
    attempts = []
    with log.open(encoding="utf8") as stream:
        for i, row in enumerate(report["sessions"]):
            task = tasks[row["task"]]
            bound = row["arm"] == "bound"
            session = Session(task["request"]) if bound else None
            prior, content = [], ""
            for turn, event in enumerate(row["events"]):
                messages, reply = json.loads(next(stream))
                assert len(messages) == 2+2*turn
                assert messages[0] == {"role": "system", "content": RULE if bound else flow.SYSTEM}
                assert messages[1] == {"role": "user", "content": task["request"]}
                if turn:
                    assert messages[:-2] == prior and messages[-2] == {"role": "assistant", "content": content}
                    assert messages[-1]["role"] == "user"
                    if bound and row["events"][turn-1]["result"] == "view":
                        view = json.loads(messages[-1]["content"])
                        if isinstance(view, list):
                            session.listed({"functions": view})
                        else:
                            # Only the displayed choices affect the next response schema.
                            for choice in view["choices"]:
                                key = choice["pick"]
                                prefix = "block " + view["target"] + " "
                                assert key.startswith(prefix)
                                assert session.offer("block", view["target"], key[len(prefix):]) == key
                            session.offer("manual", view["target"])
                            del session.actions["read " + view["target"]]
                assert (reply["input"], reply["output"], reply["ms"]) == (
                    event["input"], event["output"], event["modelMs"])
                schema = session.schema() if bound else flow.SCHEMA
                options = dict(report["protocol"]["options"], seed=row["seed"]+turn)
                body = dict(model=flow.MODEL, messages=messages, options=options, format=schema,
                            stream=False, keep_alive="5m")
                assert event["bodyBytes"] == size(body) and event["schemaBytes"] == size(schema)
                prior, content = messages, reply["answer"]
                if event["op"] == "invalid":
                    assert not event["dispatched"]
                    continue
                if bound:
                    (op, target, span), detail = decode(content, session.actions)
                    if op == "manual":
                        op = "block"
                        ends = detail.split("..")
                        span = ends[0] if ends[0] == ends[-1] else detail
                    name = session.name
                else:
                    cmd = json.loads(content)
                    op, target, span, name = (cmd[k] for k in ("op", "target", "span", "name"))
                assert op == event["op"]
            if row["saved"] and task["group"] != "ask":
                assert op == "block"
                attempts.append(dict(session=i+1, target=target, span=span, correctName=name == task["name"]))
        assert next(stream, None) is None
    return attempts


def verify(report, tasks, attempts):
    assert report["protocol"]["arms"] == ARMS
    for session in report["sessions"]:
        for e in session["events"]:
            assert type(e["schemaBytes"]) is int and type(e["bodyBytes"]) is int
            assert e["bodyBytes"] > e["schemaBytes"] > 0
    for x in attempts:
        session = report["sessions"][x["session"]-1]
        if session["arm"] == "bound":
            assert x["correctName"] and Session(tasks[session["task"]]["request"]).name == tasks[session["task"]]["name"]


def main():
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=flow.ROOT/"build/first/omnis.exe")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--private-log", type=Path)
    parser.add_argument("--replay", type=Path, required=True)
    args = parser.parse_args()
    report = flow.read(args.report)
    tasks = audit(report, path=TASKS, arms=ARMS)
    if args.private_log:
        attempts = review_private(report, tasks, args.private_log)
    else:
        rows = flow.read(args.replay)
        attempts = [{k: v for k, v in x.items() if k != "withRequestedName"} for x in rows]
    verify(report, tasks, attempts)
    checked = list(replay(args.exe.resolve(), report, tasks, attempts))
    if args.private_log:
        with args.replay.open("x", encoding="utf8", newline="\n") as f:
            json.dump(checked, f, ensure_ascii=False, indent=2)
            f.write("\n")
    else:
        assert rows == checked
    print(f"이름과 범위 기록 검산 통과 · 대화 {len(report['sessions'])}개 · 저장 구간 재검사 {len(checked)}개")


if __name__ == "__main__":
    main()
