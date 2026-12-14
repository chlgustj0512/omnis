"""Exercise reviewed output edits through native execution, replay and guarded publication."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from test_file_sites import ROOT, call, forms, sha
from test_files import entry, fn
from review_member_edit import differences, overview, review


def suite(exe, work, archive=None):
    checks = {}
    rejected = []

    def snapshot(name, code, *options):
        raw, pkg, image = forms(exe, work, name, code)
        cap = work / (name + ".jsonl")
        cap.write_bytes(call(exe, "trace-operands", pkg, "--members", *options))
        return raw, pkg, image, cap

    def reject(name, operation, message):
        try:
            operation()
        except ValueError as err:
            assert message in str(err), (name, err)
        else:
            raise AssertionError(name)
        rejected.append(name)

    def tree(path):
        return json.loads(call(exe, "result-tree", path))["root"]

    raw, pkg, image, cap = snapshot("shared-score", (ROOT / "examples/collections/공유점수.omni").read_text("utf8"))
    old_exe = work / "old.exe"
    with zipfile.ZipFile(ROOT / "output/fixed-arrays-0.23/trial-runtime.zip") as z:
        old_exe.write_bytes(z.read("build/omnis.exe"))
    for product in (raw, pkg, image):
        assert [int(n["value"]) for n in tree(product)["array"]] == [5, 5, 8, 5]
        assert call(exe, "run", product) == call(old_exe, "run", product)
    old_image = work / "old.obc"
    call(old_exe, "build", pkg, old_image)
    assert image.read_bytes() == old_image.read_bytes()

    original = pkg.read_bytes()
    def select(**options):
        return review(cap, pkg, ["3"], 9, exe=exe, **options)
    report = select()
    checks["shared-score"] = overview(report)
    one, shared = [report["choices"][k] for k in ("single", "shared")]
    assert one["available"] and shared["available"]
    assert one["operation"][2] == 3 and report["impact"]["directUseCount"] == 2
    assert [d["path"] for d in shared["differences"]] == [["0"], ["2"], ["3"]]
    assert [d["after"]["value"] for d in shared["differences"]] == ["9", "12", "9"]
    assert one["changedCount"] == 1 and one["differences"][0]["path"] == ["3"]
    ticket = report["review"]
    assert select(limit=0)["review"] == ticket
    results = {}
    for scope, expected in (("single", [5, 5, 8, 9]), ("shared", [9, 5, 12, 9])):
        dest = work / (scope + ".ons")
        saved = select(publish=scope, out=dest, ticket=ticket)
        assert saved["published"] == scope and saved["review"] == ticket
        assert overview(saved)["changedCount"] == sum(a!=b for a,b in zip([5,5,8,5],expected))
        assert [int(n["value"]) for n in tree(dest)["array"]] == expected
        results[scope] = dest
    assert pkg.read_bytes() == original
    cli = [sys.executable, "-X", "utf8", ROOT/"experiments/ai_view/review_member_edit.py",
           cap, pkg, "--member", "3", "--new", "9", "--limit", "1"]
    if exe == (ROOT/"build/omnis.exe").resolve():
        brief = json.loads(subprocess.check_output(cli,timeout=40))
        assert brief["review"] == ticket and len(brief["choices"]["shared"]["preview"]) == 1
        receipt = json.loads(subprocess.check_output([*cli, "--publish", "single", "--review", ticket,
                                                     "--out", work/"cli.ons"],timeout=40))
        assert receipt == {"review":ticket,"published":"single","revision":one["revision"],"changedCount":1}
    dest = work / "blocked.ons"
    reject("stale-ticket", lambda: select(publish="single", out=dest, ticket="0"*64), "검토한")
    reject("wrong-input-revision", lambda: review(cap, results["single"], ["3"], 9, exe=exe), "지문")
    reject("changed-execution-budget", lambda: select(channel_bytes=100, publish="single", out=dest, ticket=ticket), "검토한")
    reject("missing-authorization", lambda: select(publish="shared", out=dest), "함께")
    reject("altered-record-digest", lambda: select(digest="bad"), "해시")
    reject("existing-target", lambda: select(publish="single", ticket=ticket, out=results["single"]), "새 경로")
    reject("original-as-target", lambda: select(publish="single", ticket=ticket, out=pkg), "새 경로")
    reject("same-value", lambda: review(cap, pkg, ["3"], 5, exe=exe), "옛값")
    reject("arithmetic-origin", lambda: review(cap, pkg, ["2"], 7, exe=exe), "직접 연결")
    assert not dest.exists()

    stmt = one["operation"][1]
    call(exe, "read-at-pc", pkg, stmt, "0", error="E_VIEW")
    call(exe, "read-at-pc", raw, stmt, "0", error="E_VIEW")
    call(exe, "read-at-pc", pkg, stmt, "-1", error="E_VIEW")

    code = '1 record Card\n1-1 field nums type:list<integer>\n1-2 field note type:text\n'
    code += fn(2, "main", [], "result<Card,text>", ["const score value:5", 'return ok(Card(note:"a,b",nums:[score,score]))'])
    r, p, b, c = snapshot("typed-record", code)
    for product in (r, p, b):
        typed = tree(product)
        assert typed["tag"] == "ok" and typed["payload"]["fields"]["note"] == {"type": "text", "value": "a,b"}
        assert typed["payload"]["fields"]["nums"]["list"][0]["value"] == "5"
    record_id = next(n["id"] for n in json.loads(p.read_bytes())["nodes"] if n["kind"] == "record")
    assert tree(p)["payload"]["type"] == ["record", record_id]
    nested = review(c, p, ["nums", "02"], -11, exe=exe)
    assert nested["path"] == ["nums","2"]
    assert nested["choices"]["single"]["available"] and nested["choices"]["shared"]["changedCount"] == 2
    checks["record-and-tag"] = overview(nested)

    # The closest integer read runs twice. Editing that lexical occurrence
    # changes both output slots, so offering it as a one-slot edit is invalid.
    helper = fn(1, "get", [], "integer", ["const score value:5", "return score"])
    main = fn(2, "main", [], "list<integer>", ["return [get(),get()]"])
    _, p, _, c = snapshot("repeated-call", helper + main)
    twice = review(c, p, ["1"], 9, exe=exe)
    assert not twice["choices"]["single"]["available"] and twice["choices"]["single"]["changedCount"] == 2
    assert twice["choices"]["shared"]["available"]
    reject("repeated-call-cross-impact", lambda: review(c, p, ["1"], 9, exe=exe, publish="single",
                                                        out=dest, ticket=twice["review"]), "후보를 저장")
    checks["repeated-call"] = overview(twice)

    # Equal outputs do not imply equal edits: replacing one use severs its
    # reference, while changing the sole declaration retains that connection.
    unique = fn(1, "main", [], "list<integer>", ["const score value:5", "return [score]"])
    _, p, _, c = snapshot("unique-use", unique)
    alternatives = review(c, p, ["1"], 9, exe=exe)["choices"]
    single, global_edit = alternatives["single"], alternatives["shared"]
    assert single["available"] and global_edit["available"]
    assert single["resultSha256"] == global_edit["resultSha256"] and single["revision"] != global_edit["revision"]

    code = fn(1, "inspect", [("f","file.source")], "list<integer>",
              ["const x value:5", "const quotient value:1/x", "return [x,x]"])
    file = work / "bytes.bin"
    file.write_bytes(b"alpha")
    _, p, _, c = snapshot("grant", code, "inspect", "--read-file", file)
    def with_file(**kw):
        return review(c, p, ["2"], 0, exe=exe, entry="inspect", inputs=[file], **kw)
    grant = with_file()
    assert grant["choices"]["single"]["available"] and not grant["choices"]["shared"]["available"]
    assert "E_ZERO_DIVIDE" in grant["choices"]["shared"]["reason"]
    file.write_bytes(b"beta")
    reject("changed-granted-file", lambda: with_file(publish="single", ticket=grant["review"], out=dest), "검토한")
    checks["failure-and-file"] = overview(grant)
    assert not dest.exists()

    code = fn(2, "body", [], "result<list<integer>,text>", ["const x value:5","return ok([x,x])"])
    _, p, _, c = snapshot("task", code + entry("list<integer>", "text", ()))
    task = review(c, p, ["1"], 11, exe=exe)
    assert task["choices"]["single"]["available"] and task["choices"]["shared"]["changedCount"] == 2
    checks["task-wait"] = overview(task)
    for typ, expr, expect in (("option<integer>", "none", "none"), ("result<integer,text>", 'err("bad")', "err"),
                              ("관측<정수>", '관측.미확인("자료 없음")', "unknown_value")):
        a, p, b, _ = snapshot(expect, fn(1, "main", [], typ, ["return "+expr]))
        for product in (a,p,b):
            assert tree(product)["tag"] == expect
            if expect == "unknown_value":
                assert tree(product)["payload"] == {"type":"text","value":"자료 없음"}
    opaque = {"type":"file.reader","opaque":True}
    assert list(differences(opaque, opaque)) == [{"path":[],"state":"unverified"}]
    shape_a = {"type":"list<file.reader>","list":[opaque]}
    shape_b = {"type":"list<file.reader>","list":[]}
    assert list(differences(shape_a, shape_b))[-1] == {"path":["1"],"state":"unverified"}
    if archive:
        archive.mkdir(exist_ok=True, parents=True)
        for name, path in {"score.ons":pkg,"score.jsonl":cap, **{s+".ons":f for s,f in results.items()}}.items():
            (archive / name).write_bytes(path.read_bytes())
        (archive / "review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    return {"runtime":sha(exe.read_bytes()), "bytecodeIdentical":True, "checks":checks, "rejected":rejected}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", nargs="?", type=Path, default=ROOT/"build/omnis.exe")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        report = suite(args.exe.resolve(), Path(folder), args.out)
    if args.out:
        (args.out/"verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print("PASS", len(report["checks"]), "review cases,", len(report["rejected"]), "guarded rejections")
