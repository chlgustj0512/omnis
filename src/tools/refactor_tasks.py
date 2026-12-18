"""Check real task boundaries without treating dispatch order as program identity."""
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from itertools import zip_longest
import json
from unicodedata import normalize
from uuid import UUID

from refactor_fold import read_only, visible_fields
from refactor_ops import Refusal, encode, require
from refactor_scope import absolute


def key(args):
    if not getattr(args, "task_case", []) and not getattr(args, "app_task_case", []):
        return None
    return [args.task_case, args.app_task_case, args.task_quantum, args.channel_bytes]


def bind(args, main, workspace, consumers, folds):
    cases = {}
    if not key(args):
        return cases
    for spec in [[None, *case] for case in args.task_case] + args.app_task_case:
        require(2 <= len(spec) <= 18 and spec[1], "E_CASE 작업 예시에 함수와 필요한 인자를 지정하세요.")
        app, entry, *values = spec
        name = main
        if app is not None:
            name = workspace.option(app, ".omni") if workspace else app
            require(name in consumers, f"E_CASE 검사 대상에 없는 앱입니다. {name}")
        require(name not in folds, f"E_CASE {name}에 작업 예시와 파일 예시를 함께 지정할 수 없습니다.")
        cases.setdefault(name, []).append((normalize("NFC", entry), values))
    return cases


def valid(test):
    require(test, "E_TASK_RESULT 작업 기록이 빠졌거나 실행 조건·연결·전달값이 맞지 않습니다.")


def fingerprint(s):
    return isinstance(s, str) and len(s) == 64 and all(c in "0123456789abcdef" for c in s)


def digest(value):
    return sha256(encode(value)).hexdigest()


class History:
    """Use a parent's local birth order and the declaration, never a global serial.
    Keep per-actor order. Pair each accepted item with the actual receive/recovery.
    """
    def __init__(self, fixed_app):
        self.fixed_app = fixed_app
        self.sites = {}
        self.workers = {0: "root"}
        self.cells = {}
        self.sequence = Counter()
        self.counts = Counter()
        self.records = defaultdict(list)
        self.messages = defaultdict(list)
        self.returned = {}
        self.finished = {}
        self.pending = {}
        self.closed = {}
        self.opened = {}
        self.direct = set()
        self.refs = 0

    def identity(self, uid, unit, path):
        if uid:
            valid(isinstance(uid, str) and str(UUID(uid)) == uid)
            return uid
        # Only a byte-identical, unedited consumer may use its own source
        # paths. No path fallback for libraries or a rewritten application.
        require(self.fixed_app and unit == 0 and isinstance(path, str) and path and all(
                    part.isascii() and part.isdecimal() for part in path.split("-")),
                "E_TASK_ID 변경하는 작업의 선언과 문장에 고정 ID가 필요합니다.")
        return "app/" + path

    def born(self, kind, actor, site):
        self.sequence[actor, kind] += 1
        return digest([kind, actor, site, self.sequence[actor, kind]])

    def value(self, row):
        valid(fingerprint(row["dataSha256"]) and isinstance(row["links"], list))
        refs = []
        for kind, serial in row["links"]:
            valid(kind in ("channel", "ticket") and type(serial) is int and serial > 0)
            refs.append((kind, (self.cells if kind == "channel" else self.workers)[serial]))
        self.refs += len(refs)
        return [row["dataSha256"], refs]

    def connection(self, r, actor, site):
        key, op, ok = r["channel"], r["operation"], r["ok"]
        valid(type(ok) is bool and type(key) is int and key >= 0)
        opening = op in ("open", "direct")
        valid(opening or op in ("sender", "arm", "send", "receive", "recover", "close"))
        if opening and ok:
            valid(key == len(self.cells)+1)
            self.cells[key] = self.born("channel", actor, site)
            self.opened[self.cells[key]] = site
            if op == "direct":
                self.direct.add(key)
        valid(bool(key) == (not opening or ok))
        cell = self.cells[key] if key else None
        result = self.value(r)
        if opening and ok:
            valid(result[1] == [("channel", cell)])
        self.records[actor].append(["connection", site, op, cell, ok, result])
        valid(("sent" in r) == (op == "send"))
        handoff = op == "send" and ok and key in self.direct
        valid(("receiver" in r) == handoff and ("receiveSite" in r) == handoff)
        valid(("received" in r) == (handoff or ok and op in ("receive", "recover")))
        if op == "send":
            sent = self.value(r["sent"])
            self.records[actor].append(["sent", sent])
            if ok:
                valid(key not in self.pending and cell not in self.closed)
                self.pending[key] = (actor, site, sent)
                self.counts["sent"] += 1
        if "receiver" in r:
            valid(op == "send" and ok)
            actor, site = self.workers[r["receiver"]], self.sites[r["receiveSite"]]
            self.records[actor].append(["handoff", site, cell])
        if ok and (op in ("receive", "recover") or "receiver" in r):
            sender, source, sent = self.pending.pop(key)
            received = self.value(r["received"])
            valid(sent == received and (op != "recover" or cell in self.closed))
            self.messages[cell].append([sender, source, actor, site, received, op])
            self.counts["delivered"] += 1

    def add(self, r):
        event = r["event"]
        if event == "site":
            uid = self.identity(r.get("id"), r["unit"], r["path"])
            valid(self.sites.setdefault(r["site"], uid) == uid)
            return
        self.counts[event] += 1
        if event in ("finish", "returned"):
            ticket = r["ticket"]
            actor = self.workers[ticket]
            valid(ticket not in self.finished)
            if event == "returned":
                valid(ticket not in self.returned)
                self.returned[ticket] = self.value(r)
                self.records[actor].append(["return", self.returned[ticket]])
            else:
                outcome = r["outcome"]
                valid(ticket and outcome in ("done", "failed", "cancelled", "resource", "child-failed"))
                valid((ticket in self.returned) == (outcome in ("done", "failed")))
                self.finished[ticket] = outcome
                self.records[actor].append(["finish", outcome])
            return

        actor = self.workers[r["actor"]]
        if event == "seal":
            k = r["channel"]
            cell = self.cells[k]
            valid(cell not in self.closed and r["buffered"] is (k in self.pending))
            valid(r["reason"] in ("closed", "peer_failed", "peer_cancelled", "peer_limited"))
            self.closed[cell] = (r["reason"], r["buffered"])
            self.records[actor].append(["seal", self.cells[k], r["reason"], r["buffered"]])
            return
        site = self.sites[r["site"]]
        if event == "connection":
            self.connection(r, actor, site)
            return
        if event in ("admit", "deny"):
            operation = r["operation"]
            valid(operation in ("task.start", "task.scope", "task.cleanup"))
            if event == "admit":
                ticket = r["ticket"]
                valid(ticket == len(self.workers) and type(r["frameLimit"]) is int and 1 <= r["frameLimit"] <= 64)
                child = self.workers[ticket] = self.born("task", actor, site)
            else:
                child = r["reason"]
            item = [self.workers[r["owner"]], operation, self.sites[r["target"]], child]
        elif event == "input":
            item = [self.workers[r["ticket"]] if r["ticket"] else None, r["parameter"], self.value(r)]
        elif event in ("read", "park", "request"):
            ticket = r["ticket"]
            peer = self.workers[ticket]
            if event == "park":
                return  # Resuming the same instruction is not a second read.
            if event == "read":
                valid(self.finished[ticket] == r["outcome"])
                item = [peer, r["outcome"], r["settled"]]
            else:
                item = [peer, r["accepted"]]
        else:
            valid(False)
        self.records[actor].append([event, site, item])

    def summary(self, head, end):
        c = self.counts
        valid(type(end["recordPaths"]) is bool)
        require(not end["recordPaths"] or self.fixed_app,
                "E_TASK_ID 변경하는 작업에서 사용하는 묶음 선언에 고정 ID가 필요합니다.")
        valid(0 in self.returned and len(self.workers)-1 == len(self.finished) == end["started"])
        valid(end["reviewEvents"] == sum(c[k] for k in ("admit", "deny", "finish", "read", "request",
                                                        "park", "input", "connection", "seal")) + self.refs)
        for k, label in (("deny", "denied"), ("read", "reads"), ("request", "requests"), ("park", "parks")):
            valid(c[k] == end[label])
        valid(c["sent"] == c["delivered"] + len(self.pending))
        # The scheduler may interleave independent histories differently.
        return dict(entryId=self.identity(head.get("entryId"), head["entryUnit"], head["entryPath"]),
                    argumentsSha256=head.get("entryDataSha256"), root=self.returned[0],
                    workers=end["started"], channels=len(self.cells), sent=c["sent"], delivered=c["delivered"],
                    denied=end["denied"], outcomes=end["outcomes"], unreadFailures=end["unreadFailures"],
                    messagesSha256=digest(sorted(self.messages.items())),
                    historySha256=digest(sorted(self.records.items())))


def review(raw, image_hash, entry, args, quantum, budget, fixed_app, *, details=None):
    try:
        rows = [json.loads(line, object_pairs_hook=visible_fields) for line in raw.splitlines() if line]
        valid(all(isinstance(row, dict) for row in rows))
        head, *events, end = rows
        request = sha256(b"".join(s.encode()+b"\0" for s in (entry, *args))).hexdigest()
        require(head.get("review") != "omnis-task-review/1",
                "E_TASK_RESULT 이전 작업 기록은 묶음 선언을 구별하지 못합니다. 실행기를 다시 빌드하세요.")
        valid(head["event"] == "capture" and end["event"] == "result"
              and head["format"] == "omnis-task-audit/1" and head["review"] == "omnis-task-review/2"
              and head["artifactSha256"] == image_hash and head["fileGrants"] is False
              and head["quantum"] == quantum and head["channelLimitBytes"] == budget
              and head["requestSha256"] == request and bool(args) == ("entryDataSha256" in head)
              and (not args or fingerprint(head["entryDataSha256"])))
        history = History(fixed_app)
        for row in events:
            history.add(row)
        summary = history.summary(head, end)
        if details is not None:
            details.append(history)
        return end, summary
    except Refusal:
        raise
    except (KeyError, TypeError, ValueError, IndexError):
        raise Refusal("E_TASK_RESULT 작업 비교 기록을 해석할 수 없습니다.") from None


def explain(run, images, old, new):
    """Re-read only a failing pair. A digest alone cannot locate the changed statement."""
    checks = []
    for (image, expected, fixed_app), result in zip(images, (old, new), strict=True):
        with read_only(absolute(image)) as stream:
            require(file_digest(stream, "sha256").hexdigest() == expected,
                    "E_STALE 차이를 찾는 중 검증한 실행 파일이 바뀌었습니다.")
            entry, args = result["entry"], result["args"]
            quantum, budget = result["quantum"], result["channelBytes"]
            raw = run("audit-tasks", image, "--review", *arguments(entry, args, quantum, budget))
            end, summary = review(raw, expected, entry, args, quantum, budget, fixed_app, details=checks)
            valid(end["value"] == result["value"] and summary == result["tasks"])
            stream.seek(0)
            valid(file_digest(stream, "sha256").hexdigest() == expected)
    first, second = checks
    # Ordering is local to a connection. Do not impose a global event
    # order on unrelated workers. UUIDs are safe to show; message data,
    # machine-dependent sequence numbers and user strings are not.
    for cell in sorted(first.messages.keys() | second.messages.keys()):
        left = first.messages.get(cell, ())
        right = second.messages.get(cell, ())
        for i, (a, b) in enumerate(zip_longest(left, right), 1):
            if a != b:
                def sites(row):
                    if row is None:
                        return "전달 없음"
                    action = "회수" if row[5] == "recover" else "수신"
                    return f"송신 {row[1]} → {action} {row[3]}"
                site = first.opened.get(cell) or second.opened[cell]
                prefix = f" 연결 {site}의 {i}번째 전달"
                if a and b and a[:4] == b[:4] and a[5] == b[5]:
                    return f"{prefix}에서 자료형·값 또는 참조가 달라졌습니다. {sites(a)}."
                return f"{prefix}. 변경 전 {sites(a)}, 변경 후 {sites(b)}."
    for cell in sorted(first.closed.keys() | second.closed.keys()):
        a, b = first.closed.get(cell), second.closed.get(cell)
        if a != b:
            def describe(item):
                if not item:
                    return "닫힘 없음"
                reason, pending = item
                return reason + ("(보관 중)" if pending else "(빈 칸)")
            site = first.opened.get(cell) or second.opened[cell]
            return f" 연결 {site}의 닫힘. 변경 전 {describe(a)}, 변경 후 {describe(b)}."
    return ""


def arguments(entry, values, quantum, budget):
    tail = [entry, "--task-quantum", str(quantum), "--channel-bytes", str(budget)]
    for literal in values:
        tail += ["--arg", literal]
    return tail


def execute(run, image, cases, options, fixed_app, original=None):
    results, samples, frequency = [], [], None
    with read_only(absolute(image)) as stream:
        image_hash = file_digest(stream, "sha256").hexdigest()
        for entry, values in cases:
            for quantum in options.task_quantum:
                tail = arguments(entry, values, quantum, options.channel_bytes)
                regular = run("run", image, *tail)
                if original:
                    valid(regular == run("run", original, *tail))
                end, summary = review(run("audit-tasks", image, "--review", *tail),
                                      image_hash, entry, values, quantum, options.channel_bytes, fixed_app)
                valid(regular.decode("utf8").rstrip("\r\n") == end["value"])
                if options.usage:
                    sample = json.loads(run("audit-tasks", image, "--usage", *tail), object_pairs_hook=visible_fields)
                    valid(sample["artifactSha256"] == image_hash and sample["quantum"] == quantum
                          and all(sample[k] == v for k, v in end.items() if k not in ("reviewEvents", "recordPaths")))
                    usage = sample["usage"]
                    hz = usage.pop("ticksPerSecond")
                    valid(frequency is None or frequency == hz)
                    frequency = hz
                    samples.append(usage)
                results.append(dict(entry=entry, args=values, quantum=quantum, channelBytes=options.channel_bytes,
                                    value=end["value"], tasks=summary))
        stream.seek(0)
        valid(file_digest(stream, "sha256").hexdigest() == image_hash)
    return results, dict(ticksPerSecond=frequency, samples=samples,
                         imageSha256=image_hash, imageBytes=image.stat().st_size)
