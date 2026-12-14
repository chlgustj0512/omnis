"""Re-score recorded model responses and replay the same fixed queries without a model."""
import argparse
import json
import hashlib
from pathlib import Path

from benchmark import Counts
from compare import wire
from omnis_view import parse_reply
from reader_trials import CASES, CAUSES, lookup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("trials", type=Path)
    args = parser.parse_args()
    evidence = json.loads(args.evidence.read_bytes())
    corpus = {c["name"]: wire(c["current"]).encode() for c in evidence["cases"]}
    summary = json.loads((args.trials/"model-summary.json").read_bytes())
    assert summary["config"]["evidenceSha256"] == hashlib.sha256(args.evidence.read_bytes()).hexdigest()
    rows = [json.loads(line) for line in (args.trials/"model-trials.jsonl").read_bytes().splitlines()]
    counter = Counts()
    checked = {}
    for r in rows:
        name, mode = r["task"], r["mode"]
        question, expected = CASES[name]
        detail = question == CAUSES
        replay = lookup(corpus[name], mode, detail)
        assert r["traffic"][:len(replay)] == replay
        attempts = [m for m in r["traffic"] if "message" in m]
        flags = []
        for response in attempts:
            try:
                flags.append(parse_reply(response["message"]["content"]) == {"rows": expected})
            except (ValueError, TypeError):
                flags.append(False)
        assert flags[-1] == r["verified"] and not any(flags[:-1])
        assert len(attempts) == 1+r["retries"] and r["wire"] == counter(wire(r["traffic"]))
        assert r["modelTokens"] == sum(a["prompt_eval_count"]+a["eval_count"] for a in attempts)
        key = name, mode, r["seed"]
        assert key not in checked
        checked[key] = r
    assert set(checked) == {(k, m, s) for k in CASES for m in ("full","overview") for s in summary["config"]["seeds"]}
    for mode in ("full","overview"):
        sample = [r for r in rows if r["mode"] == mode]
        total = summary["summary"][mode]
        good = sum(r["verified"] for r in sample)
        assert total["verified"] == good and total["retries"] == sum(r["retries"] for r in sample)
        assert total["modelTokensPerSuccess"] == (sum(r["modelTokens"] for r in sample)/good if good else None)
        for k in total["wireTokensPerSuccess"]:
            assert total["wireTokensPerSuccess"][k] == (sum(r["wire"][k] for r in sample)/good if good else None)
    direct = []
    for name,(question,expected) in CASES.items():
        detail = question == CAUSES
        exchange = lookup(corpus[name], "overview", detail)
        if detail:
            answers = [c["site"]["path"] for c in exchange[-1]["response"]["transfers"]]
        else:
            overview = exchange[0]["response"]
            answers = [group+" "+hit["use"]["path"] for group in ("findings","conditional") for hit in overview[group]]
        assert answers == expected
        direct.append({"task":name,"answer":answers,"modelCalls":0,"lookups":len(exchange),
                       "wire":counter(wire([{"task":question},*exchange,{"rows":answers},{"verified":True}]))})
    (args.trials/"replay.json").write_text(json.dumps({"rescored":len(rows),"direct":direct},ensure_ascii=False,indent=2),encoding="utf8")


if __name__ == "__main__":
    main()
