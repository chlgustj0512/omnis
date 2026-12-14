"""Read-only projection of one source_bindings or equivalent control response."""
import json


FORMAT = "binding-targets-v1"
LINKS = ("declaration", "candidate")
TARGET_TABLE_GUIDE = " In this response declaration and candidate numbers index the targets list starting at zero."
FIELD_USAGE_GUIDE = (" For an exact count, copy selection.declaration.path verbatim into path and count.known into uses; "
                     "fieldReads counts all fields in the statement.")


def target_table(report):
    """Keep each distinct target record once, in first-use order in this reply."""
    if "bindings" not in report:
        return report
    if "format" in report or "targets" in report:
        raise ValueError("Expected an inline binding response.")
    targets, indices, rows = [], {}, []
    for binding in report["bindings"]:
        row = binding.copy()
        for field in LINKS:
            if field in row:
                target = row[field]
                key = json.dumps(target, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                if key not in indices:
                    indices[key] = len(targets)
                    targets.append(target)
                row[field] = indices[key]
        rows.append(row)
    return {**report, "format": FORMAT, "targets": targets, "bindings": rows}


def expand_targets(report):
    """Reconstruct the inline JSON value. Table indices have no external meaning."""
    if "format" not in report:
        if "targets" in report:
            raise ValueError("Missing binding table format.")
        return report
    if report["format"] != FORMAT or type(report.get("targets")) is not list or type(report.get("bindings")) is not list:
        raise ValueError("Unknown or incomplete binding table.")
    targets = report["targets"]
    if any(type(target) is not dict for target in targets):
        raise ValueError("Expected target records.")
    rows = []
    for binding in report["bindings"]:
        row = binding.copy()
        for field in LINKS:
            if field in row:
                index = row[field]
                if type(index) is not int or not 0 <= index < len(targets):
                    raise ValueError("Target outside this binding table.")
                row[field] = targets[index].copy()
        rows.append(row)
    return {k: rows if k == "bindings" else v for k, v in report.items() if k not in ("format", "targets")}


def field_usage(report, occurrence):
    """Count field reads of the selected declaration within this complete statement."""
    if type(occurrence) is not int or occurrence < 1:
        raise ValueError("칸을 읽은 순번은 1부터 셉니다.")
    if "bindings" not in report:
        return report
    report = expand_targets(report)
    fields = [row for row in report["bindings"] if row["role"] == "field" and row.get("access")!="replacement"]
    result = {k:v for k,v in report.items() if k != "bindings"}
    result.update(occurrence=occurrence, fieldReads=len(fields))
    if occurrence > len(fields):
        return {**result, "selection":"missing"}
    selected = fields[occurrence-1]
    result.update(selection=selected)
    if selected["state"] != "found":
        return {**result, "count":{"state":"unknown"}}
    known = sum(r["declaration"] == selected["declaration"] for r in fields if r["state"] == "found")
    pending = sum(r["state"] != "found" for r in fields)
    result["count"] = {"state":"lower-bound" if pending else "exact","known":known,"unresolved":pending}
    return result
