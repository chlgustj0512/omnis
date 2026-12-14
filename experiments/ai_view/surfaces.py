"""Present different read views to the same model, preserving the canonical edit and oracle."""
from dataclasses import replace
import json
from pathlib import Path
import re
import subprocess
import tempfile

from compare import Trial, run_py
from fixtures import untyped
from omnis_view import ROOT

SURFACES = ["python-full","python-full-typed","python-ast","python-diff",
            "omnis-explicit","omnis-compact","omnis-minimal","omnis-deps"]
SIZES = {"nested-if","modules","97-functions"}
DIFF_RULE = ("Return JSON with a diff string, a unified diff for exactly one file. Use --- a/FILE and +++ b/FILE, "
             "then @@ -LINE +LINE @@, a minus line and a plus line. The #file/line/byte-column suffix is a "
             "locator, not file content. Preserve indentation. The tool binds the current revision.")


def make(case, pkg, arm, control_path):
    if arm.startswith("python"):
        if arm == "python-full":
            case = replace(case,python=untyped(case.python))
        return Trial(case,pkg,"python-location" if arm=="python-diff" else "python-short",
                     whole=arm in {"python-full","python-full-typed"})
    full = arm!="omnis-deps"
    trial = Trial(case,pkg,"omnis-short",whole=full)
    if arm in {"omnis-explicit","omnis-minimal"}:
        report = json.loads(control_path.read_bytes())["cases"][case.name]
        if trial.view.revision != report["rev"]:
            raise ValueError("wrong source for recorded projection")
        key = "omnis-explicit" if arm=="omnis-explicit" else "omnis-historical-minimal"
        rows = report["views"][key]["text"].splitlines()
        original = trial.view.source.splitlines()
        decorated = trial.view.text.splitlines()
        # Projection and source have the same traversal order; preserve every body row.
        trial.view.text = "\n".join(row + marked[len(unmarked):] for row,marked,unmarked in
                                    zip(rows,decorated,original,strict=True)) + "\n"
    return trial


def apply_diff(trial, reply):
    if type(reply) is not dict or set(reply)!={"diff"} or type(reply["diff"]) is not str:
        raise ValueError("expected diff string")
    text = reply["diff"].replace("\r\n","\n")
    lines = text.splitlines()
    if lines and lines[0].startswith("diff --git "):
        lines = lines[1:]
    if not lines or len(lines)<5 or not lines[0].startswith("--- a/"):
        raise ValueError("expected unified diff header and hunk")
    name = lines[0][6:]
    if name not in trial.case.python or lines[1]!="+++ b/"+name:
        raise ValueError("file header mismatch")
    if not re.fullmatch(r"@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@(?: .*)?",lines[2]):
        raise ValueError("invalid hunk header")
    if any(not s or s[0] not in " +-" for s in lines[3:]):
        raise ValueError("expected a single text hunk")
    expected = trial.view.apply(trial.correct)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for f,body in trial.case.python.items():
            (root/f).write_bytes(body.encode())
        proc = subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],cwd=root,
                              input=("\n".join(lines)+"\n").encode(),capture_output=True,timeout=10)
        if proc.returncode or any((root/f).read_bytes()!=body.encode() for f,body in expected.items()):
            raise ValueError("diff failed to produce requested edit")
    # Only repository fixture bytes which already matched the independent oracle are executed.
    assert run_py(expected,trial.case.entry)==(trial.case.py_after or trial.case.after)
