"""Supplementary similarity screen. Never expose cases, scores or paths to the editor."""
import json
import re
import unicodedata
from collections import defaultdict
from tempfile import TemporaryDirectory
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "output"
CURRENT = OUT / "contrast-0.23/trial"
# Restrict this historical check to the corpora available for the comparison.
PREVIOUS = [
    OUT / f"{name}-0.23/trial" for name in (
        "alternatives behavior callflow choices clarify edit-menu goals intent item-actions "
        "literals phrases probes quantities rebind segments spans successor target-choice"
    ).split()
] + [OUT / "project-items-0.23/unseen", OUT / "spans-0.23/lookup/trial",
     OUT / "intent-0.23/trial/preflight"]
UUID = re.compile(r'((?:@package\s+|@id:\s*)")[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12}"')


def normalized(text):
    # Aggressive matching is for review only. Whitespace can matter inside literals.
    return "".join(unicodedata.normalize("NFC", text).split())


def code(path):
    return normalized(UUID.sub(r'\1"', path.read_text("utf-8-sig")))


def strings(value):
    if isinstance(value, str):
        yield normalized(value)
    if isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from strings(item)


def compare(current, previous):
    cases = json.loads((current / "cases.json").read_text("utf-8-sig"))["cases"]
    questions = [normalized(job["request"]) for c in cases for job in c["steps"]]
    modules = {p: code(p) for p in current.glob("*/*.omni")}
    groups = defaultdict(list)
    for path, body in modules.items():
        groups[body].append(path)
    prior_modules = {}
    texts = set()
    for folder in previous:
        assert folder.resolve() != current.resolve()
        texts.update(strings(json.loads((folder / "cases.json").read_text("utf-8-sig"))))
        for p in folder.glob("*/*.omni"):
            prior_modules[p] = code(p)
    reused = set(prior_modules.values())
    return dict(
        previousSuites=len(previous), priorSources=len(prior_modules),
        requests=len(questions), sources=len(modules), distinctSources=len(set(modules.values())),
        withinProject=sorted(paths[0].parent.name for paths in groups.values()
                             if len(paths) > 1 and len({p.parent for p in paths}) == 1),
        acrossProjects=sum(len({p.parent for p in paths}) > 1 for paths in groups.values()),
        repeatedRequests=[i for i, q in enumerate(questions) if q in texts],
        repeatedSources=[p.relative_to(current).as_posix() for p, body in modules.items() if body in reused],
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    assert normalized("가 나") == normalized("\u1100\u1161나")
    assert UUID.sub(r'\1"', '1 반환 7 @id:"90128f55-45c4-480f-a923-cdd250b6b073"') == '1 반환 7 @id:""'
    with TemporaryDirectory() as tmp:
        # Plant known copies with different IDs and spelling normalization.
        prior, candidate = [Path(tmp) / k for k in ("old", "new")]
        for index, folder in enumerate((prior, candidate)):
            (folder / "0").mkdir(parents=True)
            query = "가 나" if index else "\u1100\u1161나"
            (folder / "cases.json").write_text(json.dumps({"cases": [{"steps": [{"request": query}]}]}), "utf8")
            identity = f"{index:08d}-45c4-480f-a923-cdd250b6b073"
            (folder / "0/unit.omni").write_text(f'1 반환 7 @id:"{identity}"', "utf8")
        planted = compare(candidate, [prior])
        assert planted["repeatedRequests"] == [0] and planted["repeatedSources"] == ["0/unit.omni"]
    history = compare(CURRENT, PREVIOUS)
    print(history)
    assert history["requests"] == 16 and history["sources"] == 48
    assert history["priorSources"] == 957 and history["acrossProjects"] == 0
    assert history["withinProject"] == ["11", "14", "2", "5", "8"]
    assert not history["repeatedRequests"] and not history["repeatedSources"]
