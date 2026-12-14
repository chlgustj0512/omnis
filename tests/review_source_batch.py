"""Compare one snapshot with three independent reads of the same known statements."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import median
import tempfile
from time import perf_counter

from review_source_layout import Counts, EXAMPLE, ROOT, SOURCE, lookup


def wire(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def timed_reads(path, labels, counts, grouped):
    requests = [labels] if grouped else [[label] for label in labels]
    elapsed = []
    messages = []
    answers = []
    for selected in requests:
        request = {"tool":"source_statement", "file":path.name}
        if grouped:
            request["paths"] = selected
        else:
            request["path"] = selected[0]
        start = perf_counter()
        response = lookup(path, *selected).decode("utf8").rstrip("\r\n")
        elapsed.append((perf_counter() - start) * 1000)
        messages.extend([wire(request), response])
        answer = json.loads(response)
        if grouped:
            assert answer["status"] == "batch"
            answers.extend({"sourceSha256":answer["sourceSha256"], **row} for row in answer["statements"])
        else:
            answers.append(answer)
    total = {}
    for message in messages:
        for name, tokens in counts(message).items():
            total[name] = total.get(name, 0) + tokens
    return answers, {"calls":len(requests), "requestAndReplyTokens":total, "ms":round(sum(elapsed), 3)}


def review(out):
    counts = Counts()
    result = {}
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        source = Path(tmp) / "순서혼합.omni"
        source.write_bytes(EXAMPLE.read_bytes())
        original = sha256(source.read_bytes()).hexdigest()
        mixed = json.loads(lookup(source, "1-2", "999999", "1-2", "--expect-sha256", original, code=1))
        assert mixed["sourceSha256"] == original and mixed["statements"][0] == mixed["statements"][2]
        assert mixed["statements"][1] == {"path":"999999","status":"missing"}
        source.write_bytes(b"8-2 return 1\n")
        stale = json.loads(lookup(source, "1-2", "1", "--expect-sha256", original, code=1))
        assert stale["status"] == "stale" and "statements" not in stale
        error = json.loads(lookup(source, "1-2", "1", code=2))
        assert error["status"] == "error" and error["code"] == "E_PATH" and "statements" not in error
        assert not lookup(source, "1", "0-1", code=2)
        lines = [f"1-{i} return 0\n" for i in range(1,4096)] + ["1 function main\n"]
        Random(93).shuffle(lines)
        source.write_bytes("".join(lines).encode())
        for key, path, labels in (("example",EXAMPLE,["1-2","1","2-4"]), ("self",SOURCE,["7","10","11"]),
                                  ("4096",source,["1-4095","1","1-555"])):
            samples = {"separate":[], "batch":[]}
            for repetition in range(3):
                results = {}
                for name in (samples if repetition%2==0 else reversed(samples)):
                    answers, record = timed_reads(path, labels, counts, name == "batch")
                    results[name] = answers
                    samples[name].append(record)
                assert results["separate"] == results["batch"]
                assert [r["path"] for r in results["batch"]] == labels
                assert all(row["status"] == "found" for row in results["batch"])
            paths = {}
            for name, rows in samples.items():
                assert all(r["requestAndReplyTokens"] == rows[0]["requestAndReplyTokens"] for r in rows)
                paths[name] = {**rows[0], "ms": [r["ms"] for r in rows], "medianMs":median(r["ms"] for r in rows)}
            result[key] = {"sourceSha256":sha256(path.read_bytes()).hexdigest(), "labels":labels, "paths":paths}
    record = {"modelCalls":0, "task":"read three known statements in order from one fixed source",
              "tokenScope":"UTF-8 JSON request and response bodies only, each message counted separately",
              "clockScope":"sequential child process wall time, includes Python CLI and Omnis runtime",
              "cases":result}
    with out.open("x", encoding="utf8") as target:
        json.dump(record, target, ensure_ascii=False, indent=2)
    print("PASS 3 paired three-statement tasks, 3 repetitions, 3 tokenizers, absence and revision checks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    review(args.output)
