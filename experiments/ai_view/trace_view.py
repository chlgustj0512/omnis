"""Read-only projections of a completed trace-tasks capture. Tickets are local to one run."""
import argparse
import hashlib
import json
from pathlib import Path


def select_events(raw, tickets, expected_digest=None):
    fingerprint = hashlib.sha256(raw).hexdigest()
    if expected_digest is not None and fingerprint != expected_digest:
        raise ValueError("the requested trace has changed")
    if not tickets or any(type(t) is not int or t < 0 for t in tickets):
        raise ValueError("choose at least one nonnegative task ticket")
    rows = [json.loads(line) for line in raw.splitlines()]
    if not rows or any(not isinstance(row, dict) or not isinstance(row.get("event"), str)
                       for row in rows):
        raise ValueError("invalid trace events")
    if rows[-1]["event"] != "result" or any(row["event"] == "result" for row in rows[:-1]):
        raise ValueError("expected a single terminal result")
    # Keep the full native event, including fields unknown to this adapter.
    seen = set()
    events = []
    wanted = set(tickets)
    for line_number, row in enumerate(rows[:-1], 1):
        matched = {row[key] for key in ("ticket", "actor", "from", "to")
                   if type(row.get(key)) is int and row[key] in wanted}
        if matched:
            seen.update(matched)
            events.append([line_number, row])
    if seen != wanted:
        raise ValueError("ticket absent from this trace")
    return {"sha256": fingerprint, "lines": len(rows), "events": events, "result": rows[-1]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("tickets", nargs="+", type=int)
    parser.add_argument("--sha256", help="require the same capture when expanding the view")
    args = parser.parse_args()
    try:
        packet = select_events(args.trace.read_bytes(), args.tickets, args.sha256)
    except (OSError, ValueError) as exc:
        parser.exit(2, str(exc) + "\n")
    print(json.dumps(packet, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
