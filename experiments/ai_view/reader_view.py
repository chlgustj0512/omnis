"""Read a saved native reader-ownership report at two levels of detail."""
import argparse
import hashlib
import json
from pathlib import Path


class ReaderView:
    """Rows are read-only positions in this exact report, scoped by its byte digest."""

    def __init__(self, raw):
        self.digest = hashlib.sha256(raw).hexdigest()
        self.report = json.loads(raw)
        if self.report.get("analysis") != "reader-after-handoff":
            raise ValueError("expected a native reader-after-handoff report")
        if not all(isinstance(self.report.get(k), list) for k in ("findings", "conditional")):
            raise ValueError("reader report is missing diagnostic lists")

    def overview(self):
        result = {"report": self.digest}
        for key in ("unexpandedCalls", "unexpandedLoops"):
            if key in self.report:
                result[key] = self.report[key]
        for group in ("findings", "conditional"):
            result[group] = []
            for hit in self.report[group]:
                row = {"use": {k: hit["use"][k] for k in ("unit", "path")},
                       "operation": hit["operation"]}
                if "iterations" in hit:
                    row["iterations"] = [{"unit": v["loop"]["unit"], "path": v["loop"]["path"],
                                          "visit": v["visit"]} for v in hit["iterations"]]
                result[group].append(row)
        return result

    def detail(self, digest, group, index):
        if digest != self.digest:
            raise ValueError("report changed; obtain a new overview")
        if group not in ("findings", "conditional") or not 0 <= index < len(self.report[group]):
            raise ValueError("no such diagnostic in this report")
        return self.report[group][index]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--detail", nargs=3, metavar=("REPORT_SHA256", "GROUP", "INDEX"))
    args = parser.parse_args()
    try:
        view = ReaderView(args.file.read_bytes())
        if args.detail:
            digest, group, index = args.detail
            value = view.detail(digest, group, int(index))
        else:
            value = view.overview()
        print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
