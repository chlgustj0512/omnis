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
        files = None
        if self.report.get("format") == "omnis-app-readers/1":
            files = {row["file"] for row in self.report["sources"]}
            result["inputKey"] = self.report["inputKey"]

        def location(site):
            at = {"unit": site["unit"], "path": site["path"]}
            if files is not None and not at["unit"]:
                if site.get("appFile") not in files:
                    raise ValueError("missing or unknown application file")
                at["appFile"] = site["appFile"]
            return at

        if files is not None:
            entry = self.report["selected"]
            result["selected"] = location(entry) if entry else None
        for key in ("unexpandedCalls", "unexpandedLoops", "unresolvedOrders", "omittedLimits"):
            if key in self.report:
                result[key] = self.report[key]
        if "limits" in self.report:
            result["limits"] = []
            for row in self.report["limits"]:
                if not row["path"]:
                    raise ValueError("empty reader limit path")
                last = row["path"][-1]
                stop = dict(reason=row["reason"], count=row["count"], site=location(last["site"]))
                if "target" in last:
                    stop.update(target=location(last["target"]), index=last["index"])
                result["limits"].append(stop)
        for group in ("findings", "conditional"):
            result[group] = []
            for hit in self.report[group]:
                row = {"use": location(hit["use"]), "operation": hit["operation"]}
                if "cleanupOrder" in hit:
                    row["cleanupOrder"] = [location(v["register"]) for v in hit["cleanupOrder"]]
                if "iterations" in hit:
                    row["iterations"] = [dict(location(v["loop"]), visit=v["visit"]) for v in hit["iterations"]]
                result[group].append(row)
        return result

    def detail(self, digest, group, index):
        if digest != self.digest:
            raise ValueError("report changed; obtain a new overview")
        if group not in ("findings", "conditional", "limits") or not 0 <= index < len(self.report.get(group, [])):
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
