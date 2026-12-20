"""Recount the public editing trial with the actual Omnis settlement program.
No model calls, private dialogue, prebuilt tools, or changes to historical scores.
"""
import argparse
import csv
from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import run
from trial_refactor_sources import ARMS, TASKS, audit, flow


REPORT = flow.ROOT / "docs/implementation/REFACTOR-SOURCES-RESULTS.json"
SOURCES = flow.ROOT / "src/tools"
COSTS = ("input", "output", "models", "tools", "elapsedNs")


def observations(sessions):
    # One row per observation, no sums here. Count requested tools by the
    # original protocol, including a rejected request that was not dispatched.
    for row in sessions:
        key = row["group"] + "/" + row["arm"] + "/"
        yield key + "tasks", 1
        yield key + "successes", int(row["success"])
        yield key + "asked", int(row["asked"])
        yield key + "wrongCopies", int(row["saved"] and not row["success"])
        yield key + "elapsedNs", row["elapsedNs"]
        for event in row["events"]:
            yield key + "models", 1
            yield key + "input", event["input"]
            yield key + "output", event["output"]
            yield key + "tools", int(event["op"] in ("list", "read", "block"))
            yield key + "rejected", int(event["result"] == "rejected")


def aggregate(exe, image, data):
    command = ["fold-rows", image, "합산시작", "합산누적", "합산완료", "--read-file", data,
               "--arg", '"수치"', "--arg", "없음", "--arg", '있음("구분")', "--arg", "[]",
               "--arg", "256", "--require-ok"]
    reply = json.loads(run(exe, *command))
    bounded = json.loads(run(exe, "--run-memory", "1MiB", *command, "--review-rows"))
    assert bounded.pop("review")["format"] == "omnis-row-review/1"
    assert bounded == reply and reply["phase"] == "finish" and reply["root"]["tag"] == "ok"
    fields = reply["root"]["payload"]["fields"]
    assert int(fields["선택행"]["value"]) == reply["rows"]
    totals = {}
    for entry in fields["항목들"]["list"]:
        item = entry["fields"]
        key = item["이름"]["value"]
        assert key not in totals
        totals[key] = int(item["합계"]["value"])
    return totals


def compare(exe, image, summary, totals):
    cases = []
    expected = []
    for group, arms in summary.items():
        for arm, record in arms.items():
            prefix = group + "/" + arm + "/"
            for metric in ("tasks", "successes", "asked", "wrongCopies", "rejected"):
                assert totals[prefix + metric] == record[metric], (prefix, metric)
            wins = totals[prefix + "successes"]
            assert (record["perSuccess"] is None) == (wins == 0)
            for metric in COSTS:
                cost = totals[prefix + metric]
                assert cost == record["total"][metric], (prefix, metric)
                cases.extend(["--case", "건당", "--arg", str(cost), "--arg", str(wins)])
                if wins:
                    ratio = Fraction(cost, wins)
                    assert round(float(ratio), 3) == record["perSuccess"][metric]
                    expected.append(f"있음({ratio})")
                else:
                    expected.append("없음")
    result = json.loads(run(exe, "--run-memory", "1MiB", "run-many", image, *cases))
    assert all(r["entry"] == "건당" and r["type"] == "option<rational>" for r in result["results"])
    assert [r["value"] for r in result["results"]] == expected
    return len(expected)


def main(exe):
    report = flow.read(REPORT)
    audit(report, path=TASKS, arms=ARMS, question_on_list=ARMS, allow_name_refusal=True)
    with TemporaryDirectory() as folder:
        work = Path(folder)
        image, data = work/"비용.obc", work/"관측.csv"
        run(exe, "build", SOURCES/"조건찾기.omni", image, "--source", SOURCES/"표누적.omni",
            "--source", SOURCES/"열합계.omni", "--source", SOURCES/"과제비용.omni",
            "--lock", SOURCES/"편집비용.lock", "--library", SOURCES.parent/"stdlib/numbers/수읽기.ons")
        with data.open("w", encoding="utf8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("구분", "수치"))
            writer.writerows(observations(report["sessions"]))
        totals = aggregate(exe, image, data)
        count = compare(exe, image, report["summary"], totals)
        print(f"옴니스 비용 검산 · 기존 기록 {len(report['sessions'])}건, 성공당 비용 {count}개, 미지정·지정·질문 분리")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    main(parser.parse_args().exe.resolve(strict=True))
