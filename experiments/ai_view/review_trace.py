"""Replay both lookup interfaces, re-score every local model reply, and verify the native evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

from benchmark import Counts, measure
from compare import wire
from file_lifetime import lifetime
from omnis_view import parse_reply
from trace_trials import EVIDENCE, TASKS
from trace_view import select_events


def rejected(operation):
    try:
        operation()
    except ValueError:
        return
    raise AssertionError("expected query to reject this input")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    dest = parser.parse_args().out
    cfg = json.loads((dest / "config.json").read_bytes())
    assert hashlib.sha256(EVIDENCE.read_bytes()).hexdigest() == cfg["input_sha256"]
    for name, digest in cfg["scripts"].items():
        assert hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() == digest
    source = json.loads(EVIDENCE.read_bytes())
    attempts = [json.loads(line) for line in (dest / "trials.jsonl").read_bytes().splitlines()]
    stats = json.loads((dest / "summary.json").read_bytes())
    assert len(attempts) == len({(r["task"], r["mode"], r["seed"]) for r in attempts}) == len(TASKS)*4
    count = Counts()
    out = {}
    with tempfile.TemporaryDirectory() as folder:
        trace = Path(folder) / "trace.jsonl"
        def cli(script, *params):
            cmd = [sys.executable, "-X", "utf8", str(Path(__file__).with_name(script)), str(trace), *map(str, params)]
            p = subprocess.run(cmd, check=True, capture_output=True, timeout=20)
            return json.loads(p.stdout)
        for name, ticket, moves, owner, closed in TASKS:
            case = source["host_faults" if name == "receiver-close" else "cases"][name]
            rows = case["trace"]
            raw = ("\n".join(map(wire, rows)) + "\n").encode()
            trace.write_bytes(raw)
            fingerprint = hashlib.sha256(raw).hexdigest()
            expected = {"destinations": moves, "owner": owner, "closed": closed}
            view = cli("trace_view.py", ticket, "--sha256", fingerprint)
            full = {"sha256": fingerprint, "lines": len(rows), "events": rows[:-1], "result": rows[-1]}
            merged = select_events(raw, [ticket, owner], fingerprint)
            assert set(line for line, _ in view["events"]) <= set(line for line, _ in merged["events"])
            assert all(rows[line-1] == e for line, e in merged["events"])
            assert view["result"] == rows[-1] and len(set(x[0] for x in merged["events"])) == len(merged["events"])
            values = []
            for _ in range(3):
                answer, timing = measure(lambda: cli("file_lifetime.py", ticket, "--sha256", fingerprint))
                assert {k: answer[k] for k in expected} == expected
                assert answer["sha256"] == fingerprint and answer["ticket"] == ticket
                assert rows[answer["lines"][-2]-1]["actor"] == owner
                assert all(rows[i-1]["ticket"] == ticket for i in answer["lines"])
                values.append(timing)
            assert (case["kernel"]["close_failures"] == 0) == closed
            rejected(lambda: select_events(raw, [ticket], "stale"))
            rejected(lambda: select_events(raw, [ticket, 55555]))
            rejected(lambda: select_events(raw, [False]))
            rejected(lambda: lifetime(raw, 0))
            rejected(lambda: select_events(raw.splitlines()[0], [ticket]))
            omitted = [r for r in rows if r["event"] not in ("file-close", "file-close-failed")]
            rejected(lambda: lifetime(("\n".join(map(wire, omitted))).encode(), ticket))
            selected = [r for r in attempts if r["task"] == name]
            assert {(r["mode"], r["seed"]) for r in selected} == {(m,s) for m in ("full","ticket") for s in cfg["seeds"]}
            for run in selected:
                packet = view if run["mode"] == "ticket" else full
                assert run["packet"] == packet and run["packet_tokens"] == count(wire(packet))
                for a in run["attempts"]:
                    try:
                        verified = json.dumps(parse_reply(a["reply"]), sort_keys=True) == json.dumps(expected, sort_keys=True)
                    except ValueError:
                        verified = False
                    assert a["receipt"]["verified"] == verified
                assert run["success"] == run["attempts"][-1]["receipt"]["verified"]
            out[name] = {"lines_in_trace": len(rows), "ticket": ticket, "query": answer, "direct_cli_measurements": values,
                         "packet_tokens": {"full": count(wire(full)), "ticket": count(wire(view))},
                         "direct_query_and_answer_tokens": count(wire([{"tool":"file_lifetime","sha256":fingerprint,
                                                                     "ticket":ticket}, answer]))}
    for mode, s in stats.items():
        group = [r for r in attempts if r["mode"] == mode]
        assert s["successes"] == sum(r["success"] for r in group)
        assert s["retries"] == sum(len(r["attempts"])-1 for r in group)
        assert s["model_tokens"] == sum(a["prompt"]+a["generated"] for r in group for a in r["attempts"])
        assert s["model_tokens_per_success"] == s["model_tokens"]/s["successes"]
    result = {"tasks": out, "model_jobs_replayed": len(attempts), "direct_public_cli_runs": len(out)*3,
              "direct_model_calls": 0, "median_direct_cli_ms": statistics.median(t["wall_ms"] for c in out.values()
                                                          for t in c["direct_cli_measurements"]),
              "tested_scripts": {n: hashlib.sha256(Path(__file__).with_name(n).read_bytes()).hexdigest() for n in
                                 ("trace_view.py", "trace_trials.py", "review_trace.py", "file_lifetime.py")}}
    (dest / "verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print("Replayed", len(attempts), "model decisions,", result["direct_public_cli_runs"], "deterministic queries")


if __name__ == "__main__":
    main()
