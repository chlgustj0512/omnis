"""Paired, independent local model calls. Never pass the case or oracle to resolve()."""
from contextlib import nullcontext
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

import check_edit_overlap as overlap
import trial_contrast as prior
from trial_contrast import (
    ROOT, TOOLS, MODEL, IMAGE, anchor, append, before, digest, driver, lines, read,
    reader, sha256, t, wire,
)

with patch.object(sys, "path", [str(TOOLS), *sys.path]), patch.object(sys, "dont_write_bytecode", True):
    import omnis_reconsider as tool

OUT = ROOT / "output/reconsider-0.23"
BASE = OUT / "trial"
EXE = ROOT / "output/board-0.23/release/omnis.exe"
PLAN = ROOT / "docs/implementation/RECONSIDER-PLAN.md"
LOCK, PROJECTS, SUITE, LOG, RESPONSES = (
    BASE / f for f in ("protocol.json", "projects.json", "cases.json", "trials.jsonl", "responses.jsonl")
)
ARMS = ("names", "difference")
GROUPS = prior.GROUPS
HISTORY = [*overlap.PREVIOUS, overlap.CURRENT]


def protocol():
    cfg = prior.protocol()
    cfg.update(routes=list(ARMS), responses=3, retries=1, order=10813, notice=tool.NOTICE,
               trigger="verified same role, conflicting rule", registrationCalls=7)
    paths = [Path(__file__), Path(tool.__file__), Path(overlap.__file__), PLAN, EXE,
             ROOT / "output/board-0.23/verification.json", ROOT / "docs/implementation/AI-EDIT-PLAN.md",
             Path(__file__).with_name("score_reconsider.py"), Path(__file__).with_name("test_reconsider.py"),
             Path(__file__).with_name("recheck_phrases.py"), Path(__file__).with_name("check_batch.py"),
             *TOOLS.glob("omnis_*.py")]
    cfg["files"].update({p.relative_to(ROOT).as_posix(): digest(p) for p in paths})
    return json.loads(wire(cfg))


def data():
    import projects_reconsider as corpus
    import requests_reconsider as prompts
    with patch.multiple(before, BASE=BASE, SUITE=SUITE, PROJECTS=PROJECTS, LOCK=LOCK,
                        GROUPS=GROUPS, protocol=protocol), patch.dict(
        sys.modules, projects_phrases=corpus, requests_phrases=prompts
    ):
        cfg, projects, cases, lib = before.data()
    screen = overlap.compare(BASE, HISTORY)
    assert not screen["repeatedSources"] and not screen["repeatedRequests"] and not screen["acrossProjects"]
    assert len(cases) == screen["requests"] == len({overlap.normalized(c["steps"][0]["request"]) for c in cases})
    assert screen["sources"] == 3 * len(cases)
    for c, case in zip(projects, cases, strict=True):
        job, = case["steps"]
        if case["group"] != "located":
            assert not any(x in job["request"] for x in [*c["roles"], ".ons", ".omni", "@id", "행 번호"])
    return cfg, projects, cases, lib


def schedule(cfg, cases):
    with patch.object(prior, "ARMS", ARMS):
        yield from prior.schedule(cfg, cases)


def evaluate(i, project, case, lib, folder, fetch, arm):
    trace, cached = {}, []

    def choose(q, p, invoke, turn):
        def preview():
            assert not cached
            r = anchor.review(p, q, IMAGE, invoke)
            if r["status"] == "review":
                assert r["review"]["plan"]["session"] == trace["session"]
            cached.append(r)
            return r

        return tool.resolve(q, p, invoke, turn, preview, example=arm == "difference", trace=trace)

    def review(p, q, image, invoke, **kwargs):
        # Only replay the read-only preview in this one invocation. Publication
        # always passes through the real editor, including its full second check.
        proposal, = cached
        if not kwargs:
            return proposal
        assert kwargs["proof"] == proposal["proof"] and kwargs["out"].parent == folder
        return anchor.review(p, q, image, invoke, **kwargs)

    with patch.multiple(t, BASE=BASE, EXE=EXE, choose=choose, anchor=SimpleNamespace(review=review)):
        row, = t.evaluate(i, project, case, lib, folder, fetch, ["spans"])
    row.update(route=arm, trace=trace, identity=f"{i}.{arm}", retries=int(trace["retry"] is not None))
    return row


def play(live):
    cfg, projects, cases, lib = data()
    history, turns = lines(LOG), lines(RESPONSES)
    if live:
        # A partial run cannot quietly discard failed model calls or their elapsed time.
        assert not history and not turns and not (BASE / "started.json").exists()
        driver.sealed(BASE / "started.json", dict(protocol=digest(LOCK), suite=digest(SUITE)))
    with driver.old.server() if live else nullcontext() as tags:
        if live:
            assert tags[MODEL] == cfg["hash"]
            start = perf_counter()
            driver.model_trials.api("/api/generate", dict(model=MODEL, prompt="", stream=False,
                                                          keep_alive="10m", options=cfg["options"]))
            driver.sealed(BASE / "load.json", dict(ms=round(1000 * (perf_counter() - start), 3)))
        cursor = 0
        for pos, (i, arm) in enumerate(schedule(cfg, cases)):
            def fetch(project, j, messages, schema):
                nonlocal cursor
                assert project == i and 0 <= j < cfg["responses"]
                if live:
                    reply = driver.captured(messages, driver.SEED, MODEL, schema)
                    entry = dict(project=i, route=arm, turn=j, messages=list(messages), schema=schema,
                                 reply=reply, suite=digest(SUITE))
                    append(RESPONSES, entry)
                else:
                    entry = turns[cursor]
                cursor += 1
                assert (entry["project"], entry["route"], entry["turn"]) == (i, arm, j)
                assert entry["messages"] == messages and entry["schema"] == schema and entry["suite"] == digest(SUITE)
                assert entry["reply"]["requestHash"] == sha256(driver.payload(MODEL, schema, messages)).hexdigest()
                return entry["reply"]

            with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as name:
                row = evaluate(i, projects[i], cases[i], lib, Path(name), fetch, arm)
            if live:
                append(LOG, row)
            else:
                ref = history[pos]
                assert dict(row, ms=ref["ms"], searchMs=ref["searchMs"]) == ref, row["identity"]
            print(pos + 1, row["identity"], row["retries"], row["status"], row["complete"], flush=True)
        if not live:
            assert len(history) == 2 * len(cases) and cursor == len(turns)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Verification requires assertions")
    mode, = sys.argv[1:]
    if mode == "--freeze":
        assert not BASE.exists()
        assert digest(EXE) == "efe87f9a35d8996c588d524215a3586bde469b031e501f0584bcf6722135f848"
        cfg = protocol()
        BASE.mkdir(parents=True)
        driver.sealed(LOCK, cfg)
        print("FROZEN", digest(LOCK))
    elif mode == "--screen":
        data()
        print(overlap.compare(BASE, HISTORY))
    else:
        assert mode in ("--live", "--replay")
        play(mode == "--live")
