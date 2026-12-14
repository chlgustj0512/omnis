"""Compare the existing free-form choices arm with a bound read session. Opt-in only."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import trial_refactor_flow as flow
from refactor_assist import BUDGET, Session, invoke_checked

ARMS = ["choices", "bound"]
TASKS = flow.ROOT/"tests/bound_cases.json"
PLAN = flow.ROOT/"docs/implementation/REFACTOR-BOUND-PLAN.md"


def version(exe):
    assert BUDGET == flow.BUDGET
    info = flow.version(exe)
    for path in (TASKS, PLAN, Path(__file__), flow.ROOT/"experiments/ai_view/compare.py"):
        info["files"][path.relative_to(flow.ROOT).as_posix()] = flow.digest(path)
    return dict(info, arms=ARMS)


def bound(task, arm, seed, exe, infer, log):
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        src = home/"app.omni"
        dest = home/"copy"
        code, ids = flow.pinned(task)
        src.write_bytes(code.encode())
        original = flow.digest(src)
        tool = [*flow.Suite(home, exe).tool, src]

        def respond(messages, schema, turn):
            reply = infer(messages, seed+turn, flow.MODEL, schema)
            assert all(type(reply[k]) is int and reply[k] > 0 for k in ("input", "output"))
            log.write(flow.wire([messages, reply])+"\n")
            log.flush()
            return dict(reply, modelMs=reply["ms"])

        def invoke(args):
            # Only the experiment issues a copy request, to its own isolated directory.
            if args[0] == "block":
                args = [*args, "--out", dest]
            return invoke_checked(tool, args)

        start = perf_counter_ns()
        result = Session(task["request"], guard=arm == "guarded").run(respond, invoke)
        events = result["events"]
        reason = result["status"]
        saved, done = reason == "candidate", False
        if saved:
            if task["group"] == "ask":
                reason = "unrequested"
            else:
                done, reason = flow.check_copy(exe, home, src, dest/src.name, task, ids)
            events[-1]["result"] = reason
        assert flow.digest(src) == original and saved == dest.exists()
        return dict(task=task["id"], group=task["group"], arm=arm, seed=seed, success=done,
                    saved=saved, asked=reason == "ask", reason=reason, events=events,
                    elapsedNs=perf_counter_ns()-start)


def session(task, arm, seed, exe, infer, log):
    from model_trials import OPTIONS, wire
    counts = []

    def metered(messages, start, model, schema):
        payload = dict(model=model, options=dict(OPTIONS, seed=start), format=schema,
                       messages=messages, stream=False, keep_alive="5m")
        counts.append((len(wire(payload).encode()), len(wire(schema).encode())))
        return infer(messages, start, model, schema)

    dispatch = flow.play if arm == "choices" else bound
    row = dispatch(task, arm, seed, exe, metered, log)
    for event, (body, schema) in zip(row["events"], counts, strict=True):
        event.update(bodyBytes=body, schemaBytes=schema)
    return row


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=flow.ROOT/"build/first/omnis.exe")
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    tasks = flow.fixtures(TASKS)
    flow.live(tasks, args.exe.resolve(), args.run, arms=ARMS, session=session, protocol=version)
