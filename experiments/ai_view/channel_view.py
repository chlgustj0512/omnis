"""Query one channel of a saved native trace-tasks capture without running the program."""
import argparse
import hashlib
import json
from pathlib import Path


def select_channel(lines, number, *, details=False, expected_digest=None):
    """Count observed deliveries in one channel of a completed trace-tasks stream."""
    if type(number) is not int or number < 1:
        raise ValueError("choose a positive channel number")
    digest = hashlib.sha256()
    events = []
    mode = None
    slot_bytes = None
    close = "unobserved"
    counts = dict(accepted=0, handedOff=0, read=0, recovered=0, sendParks=0, receiveParks=0)
    keys = {"channel-accept":"accepted", "channel-handoff":"handedOff", "channel-read":"read",
            "channel-recover":"recovered", "channel-wait-send":"sendParks", "channel-wait-receive":"receiveParks"}
    result_seen = False
    occupied = False
    direct_receipt_due = False
    all_parks = 0
    for line_no, raw in enumerate(lines, 1):
        digest.update(raw)
        row = json.loads(raw)
        if result_seen or not isinstance(row, dict) or not isinstance(row.get("event"), str):
            raise ValueError("invalid event or data after terminal result")
        event = row["event"]
        if event == "result":
            result_seen = True
            if type(row.get("channelParks")) is not int or row["channelParks"] != all_parks or not isinstance(row.get("value"), str):
                raise ValueError("inconsistent channel trace result")
        if not event.startswith("channel-"):
            continue
        if type(row.get("channel")) is not int or row["channel"] < 1 or type(row.get("actor")) is not int or row["actor"] < 0:
            raise ValueError("invalid channel event address")
        all_parks += event in ("channel-wait-send", "channel-wait-receive")
        if row["channel"] != number:
            continue
        if details:
            events.append([line_no, row])
        if direct_receipt_due and event != "channel-read":
            raise ValueError("missing direct receipt")
        if event in ("channel-open", "channel-open-direct"):
            if mode is not None:
                raise ValueError("duplicate channel opening")
            mode = "buffered" if event == "channel-open" else "direct"
            if "reservedSlotBytes" in row:
                slot_bytes = row["reservedSlotBytes"]
                if type(slot_bytes) is not int or slot_bytes < 0 or (mode=="direct" and slot_bytes!=0):
                    raise ValueError("invalid reserved slot size")
            continue
        if mode is None or (close != "unobserved" and event not in ("channel-read", "channel-recover")):
            raise ValueError("event outside channel lifetime")
        if event == "channel-close":
            close = row.get("reason")
            if close not in ("closed", "peer_cancelled", "peer_failed", "peer_limited") or row.get("buffered") is not occupied:
                raise ValueError("inconsistent channel close")
        elif event == "channel-permit":
            if mode != "buffered" or occupied:
                raise ValueError("invalid receive permit")
        elif event in keys:
            counts[keys[event]] += 1
            if event == "channel-accept":
                if mode != "buffered" or occupied:
                    raise ValueError("invalid buffered deposit")
                occupied = True
            elif event == "channel-handoff":
                if mode != "direct":
                    raise ValueError("invalid direct transfer")
                direct_receipt_due = True
            elif event == "channel-read":
                if not (occupied or direct_receipt_due):
                    raise ValueError("read without matching delivery")
                occupied = direct_receipt_due = False
            elif event == "channel-recover":
                if close == "unobserved" or not occupied:
                    raise ValueError("no closed deposit to recover")
                occupied = False
        else:
            raise ValueError("unsupported channel event")
    fingerprint = digest.hexdigest()
    if not result_seen or mode is None or direct_receipt_due:
        raise ValueError("incomplete trace or absent channel")
    if expected_digest is not None and fingerprint != expected_digest:
        raise ValueError("the requested trace has changed")
    packet = {"captureSha256":fingerprint, "channel":number, "mode":mode, **counts,
              "close":close, "leftInSlot":occupied}
    if slot_bytes is not None:
        packet["reservedSlotBytes"] = slot_bytes
    if details:
        packet["events"] = events
    return packet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--channel", type=int, required=True, help="positive channel number from this capture")
    parser.add_argument("--events", action="store_true", help="include the original numbered events")
    parser.add_argument("--sha256", help="require the same capture when expanding the view")
    args = parser.parse_args()
    try:
        with args.trace.open("rb") as lines:
            packet = select_channel(lines, args.channel, details=args.events, expected_digest=args.sha256)
    except (OSError, ValueError) as exc:
        parser.exit(2, str(exc) + "\n")
    print(json.dumps(packet, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
