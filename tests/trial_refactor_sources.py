"""Compare two real guarded editors. Public scoring needs neither Git nor a model."""
import argparse
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter_ns
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

import trial_refactor_intent as trial
import check_refactor
from refactor_assist import Refusal, requested_name
from trial_refactor_intent import audit, flow, replay, session

TASKS = flow.ROOT/"tests/sources_cases.json"
PLAN = flow.ROOT/"docs/implementation/REFACTOR-SOURCES-PLAN.md"
ARMS = ["prior", "guarded"]
BASE = "c24caba97637e9b975682408000cac8c8a3bf8b8"
FILES = {
    "refactor.py": "2c5824f978ece3ce5ee9827d529733c9d79e10cbc587ad8ddb7c7499db7e407e",
    "refactor_assist.py": "2e41c7cd336d15a1589936a2828c7d7d6fcb2e94e0869882aad54b5e427af434",
    "refactor_block.py": "59181dba8f0cf80057f3c2c66ec0fd5a1d51f0b441cd8d8a0ebe73a2b4c49c4c",
    "refactor_explore.py": "a32f007f03d070ceeca59ad4326ba96f723e1c89625b5a0cbe067dc1f43a1e99",
    "refactor_intent.py": "2fff392f243bd8817a2eb3ad93903418983876cb1f9589f20de1541b552325ff",
    "refactor_ops.py": "2cfea043f915a35f53d95b53c3148dda7e4fd53336a3ecd0b70e4638a435776d",
    "refactor_scope.py": "814273f39cd7133bc661add7259d310224b4de293604839c0fc72b1b5a0ee232"
}


@contextmanager
def prior_editor():
    # Only for the opt-in trial and private audit. Check every file before use.
    with TemporaryDirectory() as tmp:
        for name, expected in FILES.items():
            p = Path(tmp)/name
            p.write_bytes(subprocess.check_output(
                ["git", "--no-replace-objects", "show", BASE+":src/tools/"+name], cwd=flow.ROOT))
            assert flow.digest(p) == expected
        yield Path(tmp)/"refactor.py"


def protocol(exe):
    info = trial.protocol(exe)
    for p in (TASKS, PLAN, Path(__file__), Path(trial.__file__), flow.ROOT/"src/trace/value_sources.inc",
              flow.ROOT/"build-trace.ps1"):
        info["files"][p.relative_to(flow.ROOT).as_posix()] = flow.digest(p)
    return dict(info, arms=ARMS, baseline=BASE, editors=FILES)


def paired(old):
    current = check_refactor.CLI
    def play(task, arm, seed, exe, infer, log):
        assert arm in ARMS
        # Rejecting a name before the first inference is a failed request.
        start = perf_counter_ns()
        try:
            requested_name(task["request"])
        except Refusal as exc:
            if not str(exc).startswith("E_NAME "):
                raise
            return dict(task=task["id"], group=task["group"], arm=arm, seed=seed, success=False,
                        saved=False, asked=False, reason="E_NAME", events=[], elapsedNs=perf_counter_ns()-start)
        # Same dialog, policy and executable. Only change the launched editor.
        with patch.object(check_refactor, "CLI", old if arm == "prior" else current):
            return dict(session(task, "guarded", seed, exe, infer, log), arm=arm)
    return play


def verify_prior(rows, tasks, exe):
    # Recheck the actual old selections using the common transformation and
    # scoring path. Recreating old dialogue decisions needs the private audit.
    assert len(rows) == len(tasks)
    for task, row in zip(tasks.values(), rows, strict=True):
        assert row["task"] == task["id"] and row["group"] == task["group"]
        assert row["elapsedNs"] > 0
        if row["reason"] == "E_NAME":
            assert row["tools"] == 0 and not row["success"] and not row["saved"]
            assert trial.direct(task, exe)["reason"] == "E_NAME"
            continue
        assert row["tools"] > 0
        if not row["saved"]:
            assert not row["success"] and row["reason"] == "ask"
        elif task["group"] == "ask":
            assert not row["success"] and row["reason"] == "unrequested"
        else:
            selection = dict(session=1, target=row["intent"]["target"], span=row["span"], correctName=True)
            list(replay(exe, {"sessions": [dict(row, arm="prior")]}, tasks, [selection]))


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
        with prior_editor() as old:
            flow.live(flow.fixtures(TASKS), exe, args.run, arms=ARMS, session=paired(old), protocol=protocol)
        return
    assert args.replay
    report = flow.read(args.report)
    tasks = audit(report, path=TASKS, arms=ARMS, question_on_list=ARMS, allow_name_refusal=True)
    info = report["protocol"]
    assert info["arms"] == ARMS and info["baseline"] == BASE and info["editors"] == FILES
    assert info["files"][PLAN.relative_to(flow.ROOT).as_posix()] == flow.digest(PLAN)
    if args.private_log:
        assert all(info[k] == v for k, v in protocol(exe).items())
        with prior_editor() as old:
            with patch.object(trial, "session", paired(old)):
                attempts = list(trial.recheck_log(report, tasks, exe, args.private_log))
            checked = list(replay(exe, report, tasks, attempts, guarded_arm="guarded"))
            rows = {"direct": [], "prior": []}
            for i, task in enumerate(tasks.values()):
                for arm in list(rows)[::(-1 if i%2 else 1)]:
                    with patch.object(check_refactor, "CLI", old if arm == "prior" else check_refactor.CLI):
                        rows[arm].append(trial.direct(task, exe))
        trial.write(args.replay, dict(replay=checked, **rows))
    else:
        evidence = flow.read(args.replay)
        trial.verify(report, tasks, exe, evidence)
        verify_prior(evidence["prior"], tasks, exe)
    print(f"출처 기록 검산 통과 · 대화 {len(report['sessions'])}개 · 모델 없는 두 방식 각 {len(tasks)}개")


if __name__ == "__main__":
    main()
