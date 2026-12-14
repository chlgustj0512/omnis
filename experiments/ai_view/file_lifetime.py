"""Answer who took and closed one observed read lease, with line references to the capture."""
import argparse
import hashlib
import json
from pathlib import Path

from trace_view import select_events


def lifetime(raw, ticket, expected_digest=None):
    window = select_events(raw, [ticket], expected_digest)
    relevant = [(line, event) for line, event in window["events"] if event.get("ticket") == ticket and
                (event["event"].startswith("file-") or event["event"] == "cleanup-run")
                and event["event"] != "file-read-chunk"]
    tags = [event["event"] for _, event in relevant]
    if (len(tags) < 3 or tags[0] != "file-open" or tags[-2] != "cleanup-run"
            or tags[-1] not in ("file-close", "file-close-failed")
            or any(tag != "file-move" for tag in tags[1:-2])):
        raise ValueError("expected the complete native open, transfers and close outcome for this file ticket")
    owner = relevant[-2][1].get("actor")
    destinations = []
    for _, event in relevant[1:-2]:
        source, destination = event.get("from"), event.get("to")
        if (type(source) is not int or type(destination) is not int or source <= 0 or destination <= 0
                or source == destination or (destinations and destinations[-1] != source)):
            raise ValueError("inconsistent transfer chain")
        destinations.append(destination)
    if type(owner) is not int or owner <= 0 or (destinations and destinations[-1] != owner):
        raise ValueError("missing or inconsistent cleanup owner")
    return {"sha256": window["sha256"], "ticket": ticket, "destinations": destinations,
            "owner": owner, "closed": tags[-1] == "file-close", "lines": [line for line, _ in relevant]}


def chunk_reads(lines, ticket, expected_digest=None):
    """Summarize positional reads on one lease. Offsets may repeat or skip."""
    if type(ticket) is not int or ticket <= 0:
        raise ValueError("choose a positive file ticket")
    digest = hashlib.sha256()
    opened = closed = terminal = False
    totals = {"data": 0, "end": 0, "error": 0}
    total_bytes = 0
    last = None
    parks = refusals = 0
    all_parks = all_refusals = 0
    last_pressure = pool = None
    seen_peak = 0
    event_limit = None
    has_budget_fields = None
    for line, raw in enumerate(lines, 1):
        digest.update(raw)
        row = json.loads(raw)
        if terminal or not isinstance(row, dict) or not isinstance(row.get("event"), str):
            raise ValueError("invalid event or data after terminal result")
        event = row["event"]
        if event in ("chunk-park","chunk-refused"):
            held,limit,offset=(row.get(k) for k in ("heldBytes","limitBytes","offset"))
            if (type(row.get("actor")) is not int or row["actor"]<0
                    or type(row.get("ticket")) is not int or row["ticket"]<=0
                    or any(type(x) is not int for x in (held,limit,offset))
                    or not 0 <= held <= limit or not 0 <= offset < 2**63
                    or (event_limit is not None and limit != event_limit)):
                raise ValueError("invalid chunk pressure event")
            event_limit=limit
            seen_peak=max(seen_peak,held)
            all_parks+=event=="chunk-park"
            all_refusals+=event=="chunk-refused"
        if event=="file-read-chunk":
            budgeted="reservedBytes" in row or "poolBytes" in row
            if has_budget_fields is not None and has_budget_fields!=budgeted:
                raise ValueError("mixed chunk accounting modes")
            has_budget_fields=budgeted
        if event=="file-read-chunk" and has_budget_fields:
            reserved,held,size=(row.get(k) for k in ("reservedBytes","poolBytes","bytes"))
            if (any(type(x) is not int for x in (reserved,held,size)) or
                    not 0 <= size <= reserved <= held or (reserved>0)!=(size>0)):
                raise ValueError("invalid chunk reservation")
            seen_peak=max(seen_peak,held)
        if event == "result":
            if not isinstance(row.get("value"), str):
                raise ValueError("missing terminal result")
            fields=("chunkLimitBytes","chunkPeakBytes","chunkParks","chunkRefusals")
            if any(k in row for k in fields) or event_limit is not None or has_budget_fields:
                limit,peak,p,r=(row.get(k) for k in fields)
                if (any(type(x) is not int for x in (limit,peak,p,r))
                        or not seen_peak <= peak <= limit or (p,r)!=(all_parks,all_refusals)
                        or has_budget_fields is False or (event_limit is not None and limit!=event_limit)):
                    raise ValueError("inconsistent terminal chunk budget")
                pool={"runLimitBytes":limit,"runPeakBytes":peak,"ticketParks":parks,
                      "ticketRefusals":refusals,"lastPressure":last_pressure}
            terminal = True
        if type(row.get("ticket")) is not int or row["ticket"] != ticket:
            continue
        if event == "file-open":
            if opened:
                raise ValueError("duplicate file ticket")
            opened = True
        elif event in ("chunk-park","chunk-refused"):
            if not opened or closed:
                raise ValueError("pressure outside file lifetime")
            parks+=event=="chunk-park"
            refusals+=event=="chunk-refused"
            last_pressure={"event":event,"offset":offset,"line":line}
        elif event in ("file-close", "file-close-failed", "file-read-chunk"):
            if not opened or closed:
                raise ValueError("event outside file lifetime")
            if event != "file-read-chunk":
                closed = True
                continue
            state, offset, size, code = (row.get(k) for k in ("state", "offset", "bytes", "osCode"))
            if (not isinstance(state, str) or state not in totals
                    or any(type(x) is not int for x in (offset, size, code))
                    or not 0 <= offset < 2**63 or not 0 <= size <= 4096 or not 0 <= code < 2**32
                    or (size > 0) != (state == "data") or (code > 0) != (state == "error")):
                raise ValueError("inconsistent positional read")
            totals[state] += 1
            total_bytes += size
            last = {"state": state, "offset": offset, "bytes": size, "osCode": code, "line": line}
    fingerprint = digest.hexdigest()
    if expected_digest is not None and fingerprint != expected_digest:
        raise ValueError("the requested trace has changed")
    if not terminal or not closed:
        raise ValueError("expected completed capture and file lifetime")
    answer={"sha256": fingerprint, "ticket": ticket, "reads": totals, "readBytes": total_bytes,
            "lastRead": last if last is not None else "unobserved"}
    if pool is not None:
        answer["chunkBudget"]=pool
    return answer


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("trace", type=Path)
    p.add_argument("ticket", type=int)
    p.add_argument("--chunks", action="store_true", help="count observed chunk reads and locate the last one")
    p.add_argument("--sha256", help="bind this query to the expected capture")
    args = p.parse_args()
    try:
        if args.chunks:
            with args.trace.open("rb") as lines:
                answer = chunk_reads(lines, args.ticket, args.sha256)
        else:
            answer = lifetime(args.trace.read_bytes(), args.ticket, args.sha256)
    except (OSError, ValueError) as exc:
        p.exit(2, str(exc) + "\n")
    print(json.dumps(answer, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
