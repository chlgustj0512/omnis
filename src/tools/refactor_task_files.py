"""File inputs and ownership events in a single reviewed task execution."""
from hashlib import sha256
import re
from unicodedata import normalize

from refactor_fold import Pinned
from refactor_ops import require
from refactor_trace import Groups, differences
from refactor_scope import absolute


def pin(args, stack):
    """Bind named inputs once, before any original/intermediate/candidate run."""
    named = {}
    for label, path in getattr(args, "task_file", []):
        label = normalize("NFC", label)
        require(label.isidentifier() and label not in named and path,
                "E_CASE --task-file에 서로 다른 이름과 파일을 지정하세요.")
        named[label] = absolute(path)
    args.task_files = {}
    if not named:
        return
    used = {normalize("NFC", arg[5:]) for cases, start in ((args.task_case, 1), (args.app_task_case, 2))
            for case in cases for arg in case[start:] if arg.startswith("file:")}
    require(used == named.keys(), "E_CASE file:이름 인자마다 --task-file 이름 경로를 한 번씩 지정하세요.")
    pins = {}
    for label, path in named.items():
        key = str(path)
        if key not in pins:
            pins[key] = Pinned.open(path, stack)
        args.task_files[label] = pins[key]
    args.task_key.append(sorted([k, p.identity, p.size, p.fingerprint] for k, p in args.task_files.items()))


def inputs(args, values):
    files = getattr(args, "task_files", {})
    if not files:
        return {}
    return {i: files[normalize("NFC", arg[5:])] for i, arg in enumerate(values, 1) if arg.startswith("file:")}


def check_inputs(args):
    for item in getattr(args, "task_files", {}).values():
        item.check(contents=True)


def valid(test):
    require(test, "E_TASK_RESULT 파일 권한·인계·읽기·닫기 기록이 빠졌거나 서로 맞지 않습니다.")


def serial(row, key):
    value = row[key]
    valid(type(value) is int and value > 0)
    return value


class ChunkBudget:
    """Replay the Windows file pool at read boundaries. Collection can
    release earlier buffers, never create additional retained bytes."""
    def __init__(self, head, limit):
        valid(type(limit) is int and 0 <= limit <= 134217728)
        valid(type(head["chunkLimitBytes"]) is int and head["chunkLimitBytes"] == limit)
        self.limit = limit
        self.header = serial(head, "chunkHeaderBytes")
        self.maximum = serial(head, "chunkMaxBytes")
        valid(self.header == 48 and self.maximum == 4096)  # Windows x64 review v1
        self.retained = self.peak = self.parks = self.refused = self.retried = 0
        self.waiting = {}

    def observe(self, row, item, live, size, requested):
        actor = row["actor"]
        retry = row["retry"]
        valid(type(retry) is bool and retry == (actor in self.waiting))
        key = row["site"], row["reader"], item["offset"], item.get("maximum")
        if retry:
            valid(self.waiting.pop(actor) == key)
            self.retried += 1
        item["retry"] = retry
        if not live or "invalidOffset" in row or not requested:
            valid("heldBytes" not in row and "reservedBytes" not in row)
            return 0
        held, reserved = row["heldBytes"], row["reservedBytes"]
        valid(type(held) is int and type(reserved) is int and 0 <= held <= self.retained
              and (held == 0 or held > self.header))
        capacity = min(self.maximum, requested, max(0, self.limit - held - self.header))
        valid(reserved == (self.header + capacity if capacity else 0))
        self.peak = max(self.peak, held + reserved)
        state = row["state"]
        self.retained = held + (reserved if state == "data" else 0)
        # A one-byte probe distinguishes EOF from exhaustion only on retry
        # or if the entire pool can never fit one byte.
        park = not capacity and not retry and self.limit > self.header
        valid((state == "park") == park)
        if park:
            self.waiting[actor] = key
            self.parks += 1
        elif row.get("code") == "chunk_budget":
            valid(not capacity and item["offset"] < size)
            self.refused += 1
        return capacity

    def summary(self, end, finished):
        for key, value in (("chunkLimitBytes", self.limit), ("chunkPeakBytes", self.peak),
                           ("chunkParks", self.parks), ("chunkRefusals", self.refused)):
            valid(type(end[key]) is int and end[key] == value)
        valid(self.parks == self.retried + len(self.waiting))
        valid(all(finished[actor] == "cancelled" for actor in self.waiting))
        # Peak space is a measured cost. It may improve without changing
        # the observed stream or the order of an actor's operations.
        return dict(limitBytes=self.limit, parks=self.parks, retries=self.retried,
                    cancelledWhileParked=len(self.waiting), refusals=self.refused)


class Files:
    """Resolve ephemeral generations and cleanup tickets across all actors.

    Keep expired readers in the map. A later read or argument can still
    refer to the old generation after the physical slot has been recycled.
    """
    def __init__(self, pins, chunks, journal):
        self.pins = pins
        self.chunks = chunks
        self.scopes = {0: 0}
        self.parent = {}
        self.receivers = set()
        self.reserved = {}
        self.issued = {}
        self.live = {}
        self.closed = {}
        self.events = Groups(journal)
        self.reads = self.total = self.moves = self.failures = 0

    def admit(self, row):
        ticket, actor, owner = row["ticket"], row["actor"], row["owner"]
        valid(self.scopes[actor] == owner)
        if row["operation"] == "file.close":
            valid(owner > 0)
            self.reserved[ticket] = actor, owner, row["site"]
        elif row["operation"] == "task.start":
            self.scopes[ticket] = owner
        else:
            self.scopes[ticket] = ticket
            self.parent[ticket] = owner

    def link(self, kind, serial_no, workers):
        if kind == "grant":
            valid(serial_no in self.pins)
            return serial_no
        if kind == "reader":
            return self.issued[serial_no][0]
        valid(kind == "receiver" and serial_no in self.receivers)
        return workers[serial_no]

    def issue(self, row, ticket, owner, grant, location, workers, version=0):
        generation = serial(row, "nextReader")
        valid(generation == len(self.issued) + 1)
        identity = workers[ticket], location, version
        self.issued[generation] = identity, ticket, grant
        self.live[ticket] = generation, owner
        return identity

    def read(self, item, r, live, ticket, grant):
        self.reads += 1
        valid(("offset" in r) != ("invalidOffset" in r))
        offset = r.get("offset", r.get("invalidOffset"))
        op, state, err = r["operation"], r["state"], r.get("code")
        valid(op in ("byte", "chunk"))
        valid(("ticket" in r) == ("grant" in r) == live and (err == "expired") == (not live))
        valid(("bytes" in r) == ("readSha256" in r) == (state == "data"))
        item.update(operation=op, offset=offset, bytes=r.get("bytes"), readSha256=r.get("readSha256"))
        pin = self.pins[grant]
        managed = self.chunks is not None and op == "chunk"
        capacity = 1 if op == "byte" else 4096
        if "maximum" in r:
            # Keep the exact request even at EOF or when two different
            # maxima both saturate. Avoid parsing unbounded integer strings.
            text = r["maximum"]
            valid(op == "chunk" and isinstance(text, str) and re.fullmatch(r"0|-?[1-9][0-9]*", text))
            item["maximum"] = text
            if text[0] in "-0":
                capacity = 0
            elif len(text) <= 4:
                capacity = min(capacity, int(text))
        invalid_length = not capacity
        if managed:
            capacity = self.chunks.observe(r, item, live, pin.size, capacity)
        else:
            valid("retry" not in r and "heldBytes" not in r and "reservedBytes" not in r
                  and state != "park" and err != "chunk_budget")
        if not live:
            return
        valid(serial(r, "ticket") == ticket and serial(r, "grant") == grant)
        if "invalidOffset" in r:
            valid(err == "offset_range" and isinstance(offset, str))
            return
        valid(type(offset) is int and 0 <= offset < 1 << 63)
        if invalid_length:
            valid(err == "length_range")
            return
        if state == "park" or err == "chunk_budget":
            return  # Accounted for by the pool. No data was delivered.
        if state == "data":
            length = serial(r, "bytes")
            valid(length == min(capacity, pin.size - offset))
            pin.stream.seek(offset)
            data = pin.stream.read(length)
            valid(len(data) == length and sha256(data).hexdigest() == r["readSha256"])
        else:
            valid((state == "end" and offset >= pin.size) or err == "read_failed")

    def add(self, h, r):
        event, state = r["event"], r["state"]
        valid(event in ("file-open", "file-receiver", "file-read", "file-move", "file-close"))
        self.total += 1
        self.failures += state == "error"
        self.moves += event == "file-move" and state == "ok"
        err = r.get("code")
        valid((state == "error") == ("code" in r) and (not err or isinstance(err, str)))
        valid(state in (("data", "end", "error", "park") if event == "file-read" else ("ok", "error")))
        if "osCode" in r:
            valid(err in ("open_failed", "read_failed", "close_failed"))
            serial(r, "osCode")
        close = event == "file-close"
        who = r["owner"] if close else r["actor"]
        valid(type(who) is int and who >= 0 and who not in h.finished)
        actor = h.workers[who]
        site = None if close else h.sites[r["site"]]
        owner = who if close else self.scopes[who]
        if event != "file-read":
            valid(type(r["owner"]) is int and r["owner"] == owner)
        item = dict(event=event, site=site, owner=h.workers[owner], state=state, code=err, osCode=r.get("osCode"))
        if event == "file-receiver":
            if state == "ok":
                valid(serial(r, "to") == owner)
                self.receivers.add(owner)
            else:
                valid(err == "scope_required" and "to" not in r)
        elif event == "file-open":
            grant = serial(r, "grant")
            valid(grant in self.pins)
            item['grant'] = grant
            if state == "ok":
                ticket = serial(r, "ticket")
                valid(self.reserved.pop(ticket) == (who, owner, r["site"]))
                item["issued"] = self.issue(r, ticket, owner, grant, site, h.workers)
            else:
                valid(err in ("scope_required", "capacity", "open_failed")
                      and "nextReader" not in r and "ticket" not in r)
        else:
            generation = serial(r, "reader")
            identity, ticket, grant = self.issued[generation]
            current, owning = self.live.get(ticket, (None, None))
            live = current == generation
            item.update(reader=identity, grant=grant)
            if close:
                valid(live and serial(r, "ticket") == ticket and serial(r, "grant") == grant
                      and owning == owner and ticket not in h.finished and ticket not in self.closed)
                valid(state == "ok" or err == "close_failed")
                del self.live[ticket]
                self.closed[ticket] = "done" if state == "ok" else "failed"
            elif event == "file-read":
                self.read(item, r, live, ticket, grant)
            else:
                destination = serial(r, "to")
                valid(destination in self.receivers)
                item["destination"] = h.workers[destination]
                if state == "ok":
                    valid(live and owner == owning and serial(r, "ticket") == ticket
                          and destination not in h.finished)
                    ancestor = self.parent[owner]
                    while ancestor and ancestor != destination:
                        ancestor = self.parent[ancestor]
                    valid(ancestor == destination)
                    item["issued"] = self.issue(r, ticket, destination, grant, identity[1],
                                                h.workers, identity[2] + 1)
                else:
                    valid(err in ("expired", "not_owner", "receiver_unavailable", "capacity")
                          and (err == "expired") == (not live) and "nextReader" not in r and "ticket" not in r)
        # A close belongs to the owner's cleanup order. Keep it next to
        # waits and cancellations as well as in the file-only comparison.
        self.events[actor].append(item)
        h.records[actor].append(item)

    def summary(self, end, finished):
        valid(not self.reserved and not self.live and self.total == end["fileEffects"]
              and self.reads == end["fileObservations"] and len(self.closed) == end["fileClosers"])
        valid(all(finished[ticket] == outcome for ticket, outcome in self.closed.items()))
        extra = {"chunks": self.chunks.summary(end, finished)} if self.chunks else {}
        return dict(**extra, inputs=[[i, pin.size, pin.fingerprint] for i, pin in self.pins.items()],
                    opens=len(self.closed), reads=self.reads, moves=self.moves, failures=self.failures,
                    effects=self.total,
                    historySha256=self.events.digest())


def explain(before, after):
    """Locate the changed operation without logging file contents, offsets or paths."""
    names = {"file-open": "열기", "file-move": "인계", "file-read": "읽기",
             "file-receiver": "인수권 발급", "file-close": "닫기"}
    labels = {"event": "동작 종류", "site": "실행 문장", "owner": "담당 구역", "grant": "입력 파일",
              "reader": "읽기표", "destination": "인수 구역", "operation": "읽기 방식", "offset": "읽기 위치",
              "maximum": "요청한 최대 길이",
              "state": "처리 상태", "retry": "공간 대기 후 재시도", "code": "실패 사유", "osCode": "장치 오류", "bytes": "읽은 길이",
              "readSha256": "읽은 내용", "issued": "발급한 표"}

    def describe(row):
        if not row:
            return "해당 동작 없음"
        location = " " + row["site"] if row["site"] else ""
        opened = f' (연 곳 {row["reader"][1]})' if "reader" in row else ""
        return names[row["event"]] + location + opened

    for actor in sorted(before.events.keys() | after.events.keys()):
        for i, a, b in differences(before.events.get(actor), after.events.get(actor)):
            changed = "동작 수"
            if a and b:
                changed = next(label for k, label in labels.items() if a.get(k) != b.get(k))
            return f" 작업 내 {i}번째 파일 동작에서 {changed} 차이. 변경 전 {describe(a)}, 변경 후 {describe(b)}."
    return ""
