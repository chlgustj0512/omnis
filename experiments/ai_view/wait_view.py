"""Look up observed waits in a saved native trace-waits capture, without rerunning it."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def integer(row, key, minimum=0):
    value = row.get(key)
    if type(value) is not int or value < minimum:
        raise ValueError(f"invalid {key}")
    return value


def capture_header(row, format_name):
    if row.get("event") != "capture" or row.get("format") != format_name:
        raise ValueError(f"expected a native {format_name} header")
    for key in ("artifactSha256", "packageRevision"):
        if key in row or key == "artifactSha256":
            if not isinstance(row.get(key), str) or not re.fullmatch("[0-9a-f]{64}", row[key]):
                raise ValueError(f"invalid {key}")
    return row


def add_site(sites, row):
    site = integer(row, "site")
    integer(row, "unit")
    integer(row, "line", 1)
    if site in sites or not isinstance(row.get("path"), str) or not re.fullmatch(r"[1-9]\d*(?:-[1-9]\d*)*", row["path"]):
        raise ValueError("duplicate or invalid statement")
    if "id" in row and (not isinstance(row["id"], str) or not re.fullmatch(
            r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", row["id"])):
        raise ValueError("invalid statement UUID")
    sites[site] = row


def select_waits(lines, field, number, *, events=False, expected_digest=None):
    if field not in ("ticket", "actor") or type(number) is not int or number < 0 or (field == "ticket" and number == 0):
        raise ValueError("choose a nonnegative actor or positive ticket")
    digest = hashlib.sha256()
    sites, selected, groups, pending, outcomes = {}, {}, {}, {}, {}
    parks = maximum = 0
    detail = []
    header = result = None
    for line_no, raw in enumerate(lines, 1):
        digest.update(raw)
        row = json.loads(raw)
        if not isinstance(row, dict) or result is not None:
            raise ValueError("unexpected row after result or invalid record")
        kind = row.get("event")
        if header is None:
            header = capture_header(row, "omnis-waits/1")
        elif kind == "site":
            add_site(sites, row)
        elif kind == "result":
            result = row
            if integer(row, "started") < maximum or integer(row, "waits") != parks or not isinstance(row.get("value"), str):
                raise ValueError("inconsistent terminal result")
        elif kind in ("park", "read"):
            actor, ticket = integer(row, "actor"), integer(row, "ticket", 1)
            site, pc = integer(row, "site"), integer(row, "pc")
            if site not in sites:
                raise ValueError("unknown statement")
            maximum = max(maximum, actor, ticket)
            key = (actor, ticket, site, pc)
            # A task can have one suspended wait. Cancellation may end it before it reads.
            if kind == "park":
                if actor in pending or ticket in outcomes or "outcome" in row:
                    raise ValueError("inconsistent park event")
                pending[actor] = key
                parks += 1
            else:
                outcome = row.get("outcome")
                if outcome not in ("done", "failed", "cancelled", "resource", "child-failed"):
                    raise ValueError("invalid outcome")
                if pending.pop(actor, key) != key or outcomes.setdefault(ticket, outcome) != outcome:
                    raise ValueError("inconsistent read event")
            if row[field] == number:
                selected[site] = sites[site]
                group = groups.setdefault(key, {"actor":actor, "ticket":ticket, "site":site, "pc":pc, "parks":0, "reads":0})
                group["parks" if kind == "park" else "reads"] += 1
                if kind == "read":
                    group["outcome"] = outcome
                if events:
                    detail.append([line_no, row])
        else:
            raise ValueError("unknown capture event")
    fingerprint = digest.hexdigest()
    if result is None or number > result["started"]:
        raise ValueError("incomplete capture or unknown actor/ticket")
    if expected_digest is not None and fingerprint != expected_digest:
        raise ValueError("capture changed")
    for key in pending.values():
        if key in groups:
            groups[key]["parkWithoutRead"] = True
    packet = {"captureSha256":fingerprint, "artifactSha256":header["artifactSha256"], field:number,
              "sites":list(selected.values()), "waits":list(groups.values())}
    if "packageRevision" in header:
        packet["packageRevision"] = header["packageRevision"]
    if events:
        packet["events"] = detail
    return packet


def ticket_facts(packet):
    """A receipt is immutable, even where several different tasks read it."""
    if "ticket" not in packet:
        raise ValueError("ticket facts require a single ticket")
    result = {k:packet[k] for k in ("captureSha256","artifactSha256","packageRevision","ticket") if k in packet}
    waits = packet["waits"]
    if waits:
        first = waits[0]
        site = packet["sites"][0]
        result["first"] = {k:site[k] for k in ("unit","path","line","id") if k in site}
        result["first"].update(actor=first["actor"], pc=first["pc"])
    result["parks"] = sum(g["parks"] for g in waits)
    result["reads"] = sum(g["reads"] for g in waits)
    result["parksWithoutRead"] = sum(g.get("parkWithoutRead",False) for g in waits)
    result["outcome"] = next((g["outcome"] for g in waits if g["reads"]), "unread")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--actor", type=int)
    target.add_argument("--ticket", type=int)
    detail = parser.add_mutually_exclusive_group()
    detail.add_argument("--events", action="store_true", help="include original sequence and line numbers")
    detail.add_argument("--facts", action="store_true", help="answer first wait site, counts and observed result for one ticket")
    parser.add_argument("--sha256", help="require this capture fingerprint on a follow-up")
    parser.add_argument("--artifact", type=Path, help="verify the exact program file before navigating")
    args = parser.parse_args()
    try:
        with args.capture.open("rb") as stream:
            field = "actor" if args.actor is not None else "ticket"
            packet = select_waits(stream, field, getattr(args, field), events=args.events, expected_digest=args.sha256)
        if args.facts:
            packet = ticket_facts(packet)
        if args.artifact:
            with args.artifact.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != packet["artifactSha256"]:
                    raise ValueError("program file changed")
    except (ValueError, OSError) as exc:
        parser.exit(2, str(exc) + "\n")
    print(json.dumps(packet, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
