"""Deterministic, model-free replay with 1, 16 and 96 real diagnostic rows."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from benchmark import Counts, measure
from compare import wire
from omnis_view import EXE, ROOT
from reader_view import ReaderView
from source_fixture import pin
from test_files import fn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    count = Counts()
    sizes = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = folder / "probe.omni"
        saved = folder / "report.json"
        client = ROOT / "experiments/ai_view/reader_view.py"
        def cli(*argv):
            return subprocess.run([sys.executable, "-X", "utf8", client, saved, *argv], capture_output=True)
        for n in (1, 16, 96):
            program = "1 record Box\n1-1 field primary type:file.reader\n"
            for i in range(n):
                body = ["const given value:propagate(file.move_read(box.primary,dst))", f"return file.byte_at(box.primary,{i})"]
                program += fn(i+2, f"inspect{i}", [("box","Box"),("dst","file.receiver")], "result<option<integer>,file.error>", body)
            path.write_bytes(pin(program, f"reader-scale/{n}", 1, True).encode())
            result, native_metrics = measure(lambda: subprocess.run([EXE, "review-readers", path], capture_output=True))
            assert result.returncode == 1, result.stderr
            saved.write_bytes(result.stdout)
            view = ReaderView(result.stdout)
            assert len(view.report["findings"]) == n and view.report["conditional"] == []
            assert [h["use"]["path"] for h in view.report["findings"]] == [f"{i+2}-5" for i in range(n)]
            short = json.loads(cli().stdout)
            assert short == view.overview()
            assert cli("--detail", "0"*64, "findings", str(n-1)).returncode == 2
            assert cli("--detail", view.digest, "findings", str(n)).returncode == 2
            assert cli("--detail", view.digest, "findings", "-1").returncode == 2
            assert cli("--detail", view.digest, "conditional", "0").returncode == 2
            last = json.loads(cli("--detail", view.digest, "findings", str(n-1)).stdout)
            assert last == view.report["findings"][-1]
            transfer = f"{n+1}-4"
            assert last["transfers"][0]["site"]["path"] == transfer and last["fields"][0]["name"] == "primary"
            def transaction(question, answer, parts):
                return count(wire([{"task": question}, *parts, {"answer": answer, "verified": True}]))
            full = [{"request": ["read"], "response": {"report": view.digest, "body": view.report}}]
            summary = [{"request": ["overview"], "response": short}]
            detail = [{"request": ["detail", view.digest, "findings", n-1], "response": last}]
            answers = [r["use"]["path"] for r in short["findings"]]
            location = f"{n+1}-5"
            assert location == answers[-1]
            sizes[n] = {"sourceBytes": path.stat().st_size, "reportBytes": len(result.stdout), "sourceTokens": count(path.read_bytes().decode()),
                        "native": native_metrics, "overviewTask": {
                            "full": transaction("List all definite use paths.", answers, full),
                            "overview": transaction("List all definite use paths.", answers, summary)},
                        "evidenceTask": {
                            "full": transaction("Last definite use and its transfer site?", [location, transfer], full),
                            "overviewAndDetail": transaction("Last definite use and its transfer site?", [location, transfer], summary + detail)}}
    args.out.write_text(json.dumps(sizes, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
