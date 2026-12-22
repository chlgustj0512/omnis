"""Check real task boundaries without treating dispatch order as program identity."""
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
from functools import partial
from io import BytesIO
from hashlib import file_digest, sha256
from itertools import product
import json
from unicodedata import normalize
from uuid import UUID

from refactor_app import TaskOrigins
from refactor_fold import read_only, visible_fields, run_bytes, record_run
import refactor_task_files as files
from refactor_trace import Groups, Journal, differences
from refactor_ops import Refusal, encode, require
from refactor_scope import absolute


def key(args):
    if not getattr(args, "task_case", []) and not getattr(args, "app_task_case", []):
        return None
    result = [args.task_case, args.app_task_case, args.task_quantum, args.channel_bytes]
    if getattr(args, "chunk_bytes", None) is not None:
        result.append(args.chunk_bytes)
    if getattr(args, "require_virt", False):
        result.append("--require-virt")
    return result


def bind(args, main, resolve):
    cases = {}
    if not key(args):
        return cases
    for spec in [[None, *case] for case in args.task_case] + args.app_task_case:
        require(2 <= len(spec) <= 18 and spec[1], "E_CASE 작업 예시에 함수와 필요한 인자를 지정하세요.")
        app, entry, *values = spec
        name = main if app is None else resolve(app)
        cases.setdefault(name, []).append((normalize("NFC", entry), values))
    return cases


def valid(test):
    require(test, "E_TASK_RESULT 작업 기록이 빠졌거나 실행 조건·연결·전달값이 맞지 않습니다.")


def task_runner(run, limit):
    return partial(run, review_limit=limit) if limit is not None else run


def fingerprint(s):
    return isinstance(s, str) and len(s) == 64 and all(c in "0123456789abcdef" for c in s)


def digest(value):
    return sha256(encode(value)).hexdigest()


class InputSlots:
    """Compare only a verified change of physical slot, never values or order."""
    def __init__(self, unit, target, slots, sites, checks):
        self.unit, self.target, self.slots = unit, target, slots
        self.sites, self.checks = sites, checks
        self.count = 0
        self.accepted, self.denied = Counter(), Counter()

    def validate_start(self, history, row):
        if history.sites[row["target"]] == self.target:
            # Refuse ambiguous cross-package IDs before reducing the journal
            # to declaration IDs. Only the chosen function may be projected.
            site = history.sites[row["site"]]
            match = (history.locations[row["target"]][0] == self.unit and history.locations[row["site"]][0] == self.unit
                     and site in self.sites)
            if self.slots:
                valid(match)
            if match:
                counts = self.accepted if row["event"] == "admit" else self.denied
                counts[site] += 1

    def project(self, group):
        # Per-actor journals already preserve evaluation order. The input
        # records immediately follow their admission (also on rejection).
        pending = set()
        site = child = None
        for line in group.lines():
            if line.startswith((b'["admit",', b'["deny",')):
                valid(not pending)
                event, source, item = json.loads(line)
                site = child = None
                if item[2] == self.target:
                    site = source
                    child = item[3] if event == "admit" else None
                    pending = set(range(len(self.slots)))
            elif site is not None and line.startswith(b'["input",'):
                row = json.loads(line)
                ticket, slot, _ = row[2]
                valid(row[1] == site and ticket == child and type(slot) is int)
                if slot == -1:  # optional task budget
                    valid(not pending)
                    site = None
                else:
                    valid(slot in pending)
                    pending.remove(slot)
                    row[2][1] = self.slots[slot]
                    self.count += 1
                    line = encode(row)
            else:
                valid(not pending)
                site = None
            yield line + b"\n"
        valid(not pending)

    def record(self, history, raw):
        sample = dict(accepted=dict(self.accepted), denied=dict(self.denied))
        if self.slots:
            aligned = history.records.digest(project=self.project)
            valid(self.count == (self.accepted.total() + self.denied.total()) * len(self.slots))
            sample.update(rawSha256=raw, alignedSha256=aligned, arguments=self.count)
        self.checks.append(sample)


@dataclass(slots=True)
class Admission:
    """A task can be read outside its scope without settling the owner's failure."""
    operation: str
    owner: int
    read: bool = False
    settled: bool = False


def check_counts(row, expected):
    valid(isinstance(row, dict))
    for name, value in expected.items():
        valid(type(row[name]) is int and row[name] == value)


class TaskSites:
    """Only sites from completed, verified reviews can witness an edit."""
    def __init__(self):
        self.used = set()
        self.granted = set()
        self.actions = set()

    def include(self, history):
        reached = {history.locations[k] for k in history.reached}
        self.used.update(reached)
        if history.files:
            self.granted.update(reached)
            for k, operation, actor in history.file_sites:
                self.actions.add((*history.locations[k], operation, history.finished.get(actor) == "resource"))


class History:
    """Use a parent's local birth order and the declaration, never a global serial.
    Keep per-actor order. Pair each accepted item with the actual receive/recovery.
    """
    def __init__(self, fixed_app, pins, chunks, journal):
        self.files = files.Files(pins, chunks, journal) if pins else None
        self.fixed_app = fixed_app is True
        self.origins = fixed_app if isinstance(fixed_app, TaskOrigins) else None
        self.sites = {}
        self.locations = {}
        self.reached = self.alignment = None
        self.file_sites = set()
        self.workers = {0: "root"}
        self.admissions = [Admission("root", 0)]
        self.cells = {}
        self.sequence = Counter()
        self.counts = Counter()
        self.records = Groups(journal)
        self.messages = Groups(journal)
        self.returned = {}
        self.finished = {}
        self.pending = {}
        self.closed = {}
        self.closers = {}
        self.started_at = {}
        self.opened = {}
        self.direct = set()
        self.refs = 0

    def scope(self, actor):
        task = self.admissions[actor]
        return actor if task.operation in ("task.scope", "task.cleanup") else task.owner

    def identity(self, uid, unit, path, file=None, line=None, *, entry=False):
        valid(type(unit) is int and unit >= 0)
        if self.origins and unit == 0:
            return self.origins.resolve(file, path, uid, line, entry)
        if uid:
            valid(isinstance(uid, str) and str(UUID(uid)) == uid)
            if self.origins:
                # Multi-source edits freeze all imports and their unit
                # numbers. A library stamp cannot identify an app site.
                valid(file is None)
                return f"lib/{unit}/{uid}"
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
            valid(type(serial) is int and serial > 0)
            if kind in ("channel", "ticket"):
                link = (self.cells if kind == "channel" else self.workers)[serial]
            else:
                valid(self.files is not None)
                link = self.files.link(kind, serial, self.workers)
            refs.append((kind, link))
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
            uid = self.identity(r.get("id"), r["unit"], r["path"], r.get("appFile"), r.get("line"))
            valid(self.sites.setdefault(r["site"], uid) == uid)
            if self.reached is not None:
                unit = r["unit"]
                # The journal namespaces imported IDs for a multi-source
                # app. For source lookup the unit is already a separate key.
                location = unit, r["id"] if unit else uid
                valid(self.locations.setdefault(r["site"], location) == location)
            return
        # A site declaration alone (including a denied task's target) is
        # not execution. Record only used sites and accepted task entries.
        if self.reached is not None:
            if "site" in r:
                self.reached.add(r["site"])
            if event in ("admit", "deny") and r["operation"] != "file.close":
                if self.alignment:
                    self.alignment.validate_start(self, r)
                if event == "admit":
                    self.reached.add(r["target"])
            if event == "connection" and "receiver" in r:
                self.reached.add(r["receiveSite"])
        if self.files and event in ("file-open", "file-read", "file-move", "file-receiver", "file-close"):
            self.files.add(self, r)
            if self.reached is not None and event != "file-close":
                operation = files.operation(r)
                self.file_sites.add((r["site"], operation, r["actor"]))
            return
        self.counts[event] += 1
        if event in ("finish", "returned"):
            ticket = r["ticket"]
            valid(type(ticket) is int and ticket >= 0)
            actor = self.workers[ticket]
            valid(ticket not in self.finished)
            if event == "returned":
                valid(ticket not in self.returned)
                value = self.value(r)
                self.records[actor].append(["return", value])
                self.returned[ticket] = value if ticket == 0 else None
            else:
                outcome = r["outcome"]
                valid(ticket and outcome in ("done", "failed", "cancelled", "resource", "child-failed"))
                valid((ticket in self.returned) == (outcome in ("done", "failed")))
                self.finished[ticket] = outcome
                self.records[actor].append(["finish", outcome])
            return

        who = r["actor"]
        valid(type(who) is int and who >= 0 and who not in self.finished)
        actor = self.workers[who]
        if event == "seal":
            k = r["channel"]
            cell = self.cells[k]
            valid(cell not in self.closed and r["buffered"] is (k in self.pending))
            valid(r["reason"] in ("closed", "peer_failed", "peer_cancelled", "peer_limited"))
            self.closed[cell] = (r["reason"], r["buffered"])
            self.closers[cell] = actor
            self.records[actor].append(["seal", self.cells[k], r["reason"], r["buffered"]])
            return
        site = self.sites[r["site"]]
        if event == "connection":
            self.connection(r, actor, site)
            return
        if event in ("admit", "deny"):
            operation = r["operation"]
            owner = self.scope(who)
            valid(type(r["owner"]) is int and r["owner"] == owner)
            closer = operation == "file.close"
            valid(operation in ("task.start", "task.scope", "task.cleanup")
                  or (closer and self.files and event == "admit"))
            if event == "admit":
                ticket = r["ticket"]
                valid(type(ticket) is int and ticket == len(self.workers))
                valid(closer or (type(r["frameLimit"]) is int and 1 <= r["frameLimit"] <= 64))
                valid(owner or operation in ("task.start", "task.scope"))
                self.admissions.append(Admission(operation, owner))
                self.counts[operation] += 1
                child = self.workers[ticket] = self.born("task", actor, site)
                self.started_at[child] = site
                if closer:
                    self.files.reserved[ticket] = who, owner, r["site"]
            else:
                child = r["reason"]
                valid(child in ("capacity", "budget", "no-scope"))
                self.counts[child] += 1
            item = [self.workers[r["owner"]], operation, None if closer else self.sites[r["target"]], child]
        elif event == "input":
            item = [self.workers[r["ticket"]] if r["ticket"] else None, r["parameter"], self.value(r)]
        elif event in ("read", "park", "request"):
            ticket = r["ticket"]
            valid(type(ticket) is int and ticket > 0)
            peer = self.workers[ticket]
            task = self.admissions[ticket]
            valid(task.operation in ("task.start", "task.scope"))
            if event == "park":
                valid(ticket not in self.finished)
                return  # Resuming the same instruction is not a second read.
            if event == "read":
                valid(self.finished[ticket] == r["outcome"])
                settle = bool(task.owner and task.owner == self.scope(who) and
                              r["outcome"] != "done" and not task.settled)
                valid(r["first"] is (not task.read) and r["settled"] is settle)
                task.read = True
                task.settled |= settle
                item = [peer, r["outcome"], r["settled"]]
            else:
                valid(type(r["accepted"]) is bool)
                self.counts["accepted"] += r["accepted"]
                item = [peer, r["accepted"]]
        else:
            valid(False)
        self.records[actor].append([event, site, item])

    def check_totals(self, end):
        c = self.counts
        outcomes = Counter(self.finished.values())
        totals = dict(distinctRead=0, unread=0, unreadFailures=0, unreadRootFailures=0,
                      settledMembers=0, unsettledMemberFailures=0, cleanupFailures=0)
        # A cleanup has no waitable ticket. Its failure is reported only
        # through the responsible scope, including after a reader transfer.
        for ticket, result in self.finished.items():
            task = self.admissions[ticket]
            failed = result != "done"
            if task.operation in ("file.close", "task.cleanup"):
                totals["cleanupFailures"] += failed
                continue
            totals["distinctRead" if task.read else "unread"] += 1
            if failed and not task.read:
                totals["unreadFailures"] += 1
                totals["unreadRootFailures"] += not task.owner
            if failed and task.owner:
                totals["settledMembers" if task.settled else "unsettledMemberFailures"] += 1
        check_counts(end, dict(**totals, started=c["admit"], denied=c["deny"], reads=c["read"],
                               requests=c["request"], accepted=c["accepted"], parks=c["park"],
                               tasks=c["task.start"], scopes=c["task.scope"], cleanups=c["task.cleanup"],
                               fileClosers=c["file.close"]))
        for key, expected in (
            ("outcomes", dict(done=outcomes["done"], failed=outcomes["failed"], cancelled=outcomes["cancelled"],
                              resource=outcomes["resource"], childFailed=outcomes["child-failed"])),
            ("refusals", dict(capacity=c["capacity"], budget=c["budget"], noScope=c["no-scope"])),
        ):
            check_counts(end[key], expected)
            valid(len(end[key]) == len(expected))

    def summary(self, head, end):
        c = self.counts
        valid(type(end["recordPaths"]) is bool)
        require(not end["recordPaths"] or self.fixed_app or self.origins,
                "E_TASK_ID 변경하는 작업에서 사용하는 묶음 선언에 고정 ID가 필요합니다.")
        valid(0 in self.returned and len(self.workers)-1 == len(self.finished) == end["started"])
        extra = {}
        file_calls = 0
        if self.files:
            extra["files"] = self.files.summary(end, self.finished)
            file_calls = self.files.total
        valid(end["reviewEvents"] == file_calls + sum(c[k] for k in ("admit", "deny", "finish", "read", "request",
                                                        "park", "input", "connection", "seal")) + self.refs)
        self.check_totals(end)
        valid(c["sent"] == c["delivered"] + len(self.pending))
        # The scheduler may interleave independent histories differently.
        entry = self.identity(head.get("entryId"), head["entryUnit"], head["entryPath"],
                              head.get("entryFile"), entry=True)
        return dict(**extra, entryId=entry,
                    argumentsSha256=head.get("entryDataSha256"), root=self.returned[0],
                    workers=end["started"], channels=len(self.cells), sent=c["sent"], delivered=c["delivered"],
                    denied=end["denied"], outcomes=end["outcomes"], unreadFailures=end["unreadFailures"],
                    messagesSha256=self.messages.digest(),
                    historySha256=self.records.digest())


def rows(stream, *, numbered):
    # The transport sequence detects lost, repeated and permuted rows, even
    # when the final counts still match. Do not include it in semantic hashes.
    for position, line in enumerate(stream):
        row = json.loads(line, object_pairs_hook=visible_fields)
        valid(isinstance(row, dict))
        if position == 0:
            numbered = numbered or "sequence" in row
        if numbered:
            sequence = row.pop("sequence")
            valid(type(sequence) is int and sequence == position)
        else:
            valid("sequence" not in row)
        yield row


def review(raw, image_hash, entry, args, quantum, budget, fixed_app, *, details=None, pins=None, chunk_bytes=None,
           observed=None, alignment=None):
    # The ordinary call owns its scratch space. On a mismatch the caller
    # holds both validated journals until the first difference is described.
    try:
        with ExitStack() as local:
            journal = Journal(local if details is None else details[0])
            if isinstance(raw, str):
                raw = raw.encode("utf8")
            with (BytesIO(raw) if isinstance(raw, bytes) else raw) as stream:
                events = rows(stream, numbered=not isinstance(raw, bytes))
                head = next(events, None)
                valid(head is not None)
                history = begin(head, image_hash, entry, args, quantum, budget, fixed_app,
                                pins or {}, chunk_bytes, journal)
                if observed is not None:
                    history.reached = set()
                if alignment:
                    valid(observed is not None)
                    history.alignment = InputSlots(*alignment)
                end = None
                for row in events:
                    valid(end is None)
                    if row["event"] == "result":
                        end = row
                    else:
                        history.add(row)
            # Require EOF, subprocess success, the final counts and every
            # history checksum before allowing the caller to use a result.
            valid(end is not None)
            if chunk_bytes is None:
                valid(not any(k.startswith("chunk") for k in end))
            summary = history.summary(head, end)
            if history.alignment:
                history.alignment.record(history, summary["historySha256"])
            if observed is not None:
                observed.include(history)
            if details is not None:
                details[1].append(history)
            return end, summary
    except Refusal:
        raise
    except OSError as error:
        raise Refusal(f"E_TASK_IO 작업 기록을 읽거나 임시 저장하지 못했습니다 (오류 {error.errno}).") from error
    except (KeyError, TypeError, ValueError, IndexError):
        raise Refusal("E_TASK_RESULT 작업 비교 기록을 해석할 수 없습니다.") from None


def begin(head, image_hash, entry, args, quantum, budget, fixed_app, pins, chunk_bytes, journal):
    literals = ["" if i in pins else s for i, s in enumerate(args, 1)]
    request = sha256(b"".join(s.encode()+b"\0" for s in (entry, *literals))).hexdigest()
    valid(head.get("filePositions", []) == list(pins) and all(
        type(i) is int and 1 <= i <= len(args) for i in head.get("filePositions", [])))
    require(head.get("review") != "omnis-task-review/1",
            "E_TASK_RESULT 이전 작업 기록은 묶음 선언을 구별하지 못합니다. 실행기를 다시 빌드하세요.")
    mode = "omnis-task-files/1" if pins else "omnis-task-review/2"
    chunks = None
    if chunk_bytes is not None:
        valid(bool(pins))
        mode = "omnis-task-chunks/1"
        chunks = files.ChunkBudget(head, chunk_bytes)
    else:
        valid(not any(k.startswith("chunk") for k in head))
    valid(head["event"] == "capture"
          and head["format"] == "omnis-task-audit/1"
          and head["review"] == mode
          and head["artifactSha256"] == image_hash and head["fileGrants"] is bool(pins)
          and head["quantum"] == quantum and head["channelLimitBytes"] == budget
          and head["requestSha256"] == request and (len(args) > len(pins)) == ("entryDataSha256" in head)
          and (len(args) == len(pins) or fingerprint(head["entryDataSha256"])))
    return History(fixed_app, pins, chunks, journal)


def explain(run, images, old, new, options=None):
    """Re-read only a failing pair. A digest alone cannot locate the changed statement."""
    with ExitStack() as stack:
        return explain_pair(run, images, old, new, options, stack)


def explain_pair(run, images, old, new, options, stack):
    checks = []
    for (image, expected, fixed_app), result in zip(images, (old, new), strict=True):
        with read_only(absolute(image)) as stream:
            require(file_digest(stream, "sha256").hexdigest() == expected,
                    "E_STALE 차이를 찾는 중 검증한 실행 파일이 바뀌었습니다.")
            entry, args = result["entry"], result["args"]
            quantum, budget = result["quantum"], result["channelBytes"]
            pins = files.inputs(options, args)
            chunk_bytes = result.get("chunkBytes")
            limit = options.run_memory if "runLimitBytes" in result else None
            invoke = task_runner(run, limit)
            raw = invoke("audit-tasks", image, "--review-files" if pins else "--review",
                         *arguments(entry, args, quantum, budget, pins, chunk_bytes))
            end, summary = review(raw, expected, entry, args, quantum, budget, fixed_app, details=(stack, checks),
                                  pins=pins, chunk_bytes=chunk_bytes)
            valid(end["value"] == result["value"] and summary == result["tasks"])
            if limit is not None:
                valid(run_bytes(end, valid)[0] == result["runLimitBytes"])
            stream.seek(0)
            valid(file_digest(stream, "sha256").hexdigest() == expected)
    first, second = checks
    if first.files and second.files:
        detail = files.explain(first.files, second.files)
        if detail:
            return detail
    # Ordering is local to a connection. Do not impose a global event
    # order on unrelated workers. UUIDs are safe to show; message data,
    # machine-dependent sequence numbers and user strings are not.
    for cell in sorted(first.messages.keys() | second.messages.keys()):
        for i, a, b in differences(first.messages.get(cell), second.messages.get(cell)):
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
        if first.closers[cell] != second.closers[cell]:
            def closer(history):
                actor = history.closers[cell]
                return "시작 함수" if actor == "root" else f"문장 {history.started_at[actor]}에서 시작한 작업"
            return (f" 연결 {first.opened[cell]}을 닫은 작업이 달라졌습니다."
                    f" 변경 전 {closer(first)}, 변경 후 {closer(second)}.")
    return ""


def arguments(entry, values, quantum, budget, pins=None, chunk_bytes=None):
    tail = [entry, "--task-quantum", str(quantum), "--channel-bytes", str(budget)]
    if chunk_bytes is not None:
        valid(bool(pins))
        tail += ["--chunk-bytes", str(chunk_bytes)]
    for i, literal in enumerate(values, 1):
        if pins and i in pins:
            pins[i].check()
            tail += ["--read-file", pins[i].path]
        else:
            tail += ["--arg", literal]
    return tail


def virt_builds(run, source, args, cases, options, image, phase):
    """Use the same linked inputs. Keep guest images private to this step."""
    profiles = {}
    for entry, values in cases:
        require(not values or (len(values) == 1 and files.inputs(options, values)),
                "E_CASE 가상 기기 시작 함수는 입력이 없거나 파일 하나를 받아야 합니다.")
        profiles[entry] = "--file-in" if values else "--task"
    results = []
    for i, (entry, mode) in enumerate(profiles.items()):
        target = image.with_suffix(f".{i}.elf")
        try:
            raw = run("build", source, target, "--rv64-virt", mode, entry, "--trace-switches", *args)
        except Refusal as error:
            raise Refusal(f"E_VIRT_BUILD {phase} {source.name} · {entry} 기기 변환을 확인하세요. {error}") from None
        info = json.loads(raw)
        with target.open("rb") as stream:
            valid(info["sha256"] == file_digest(stream, "sha256").hexdigest())
        results.append(dict(entry=entry, mode=mode, sha256=info["sha256"], bytes=target.stat().st_size))
    return results


def schedule(options, pins):
    # Preserve normal coverage. A low budget could otherwise make both
    # versions stop before reaching the changed read or channel operation.
    requested = getattr(options, "run_memory", None)
    budgets = [None, requested] if requested is not None else [None]
    limits = getattr(options, "chunk_bytes", None) if pins else None
    return product(limits or [None], options.task_quantum, budgets)


def execute(run, image, cases, options, fixed_app, original=None, *, observed=None, alignment=None):
    results, samples, frequency = [], [], None
    with read_only(absolute(image)) as stream:
        image_hash = file_digest(stream, "sha256").hexdigest()
        for entry, values in cases:
            pins = files.inputs(options, values)
            for chunk_bytes, quantum, limit in schedule(options, pins):
                extra = {"chunkBytes": chunk_bytes} if chunk_bytes is not None else {}
                tail = arguments(entry, values, quantum, options.channel_bytes, pins, chunk_bytes)
                invoke = task_runner(run, limit)
                regular = invoke("run", image, *tail)
                if original:
                    valid(regular == invoke("run", original, *tail))
                memory = None
                if limit is not None:
                    regular, memory = regular
                    extra["runLimitBytes"] = memory[0]
                end, summary = review(invoke("audit-tasks", image, "--review-files" if pins else "--review", *tail),
                                      image_hash, entry, values, quantum, options.channel_bytes, fixed_app,
                                      pins=pins, chunk_bytes=chunk_bytes,
                                      observed=observed.setdefault((quantum, chunk_bytes, limit), TaskSites())
                                      if observed is not None else None, alignment=alignment)
                valid(regular.decode("utf8").rstrip("\r\n") == end["value"])
                if limit is not None:
                    valid(run_bytes(end, valid) == memory)
                if options.usage:
                    measure = "--usage-files" if pins else "--usage"
                    sample = json.loads(invoke("audit-tasks", image, measure, *tail), object_pairs_hook=visible_fields)
                    trace_only = {"reviewEvents", "recordPaths", "fileEffects", "fileObservations"}
                    valid(sample["artifactSha256"] == image_hash and sample["quantum"] == quantum
                          and sample["fileGrants"] is bool(pins)
                          and all(sample[k] == v for k, v in end.items() if k not in trace_only))
                    usage = sample["usage"]
                    if limit is not None:
                        valid(run_bytes(sample, valid) == memory)
                        usage["runPeakBytes"] = memory[1]
                    if chunk_bytes is not None:
                        usage["chunkPeakBytes"] = end["chunkPeakBytes"]
                    hz = usage.pop("ticksPerSecond")
                    valid(frequency is None or frequency == hz)
                    frequency = hz
                    samples.append(usage)
                row = dict(**extra, entry=entry, args=list(values), quantum=quantum, channelBytes=options.channel_bytes,
                           value=end["value"], tasks=summary)
                record_run(row, len(results), pins.values(), limit, memory)
                results.append(row)
        stream.seek(0)
        valid(file_digest(stream, "sha256").hexdigest() == image_hash)
    return results, dict(ticksPerSecond=frequency, samples=samples,
                         imageSha256=image_hash, imageBytes=image.stat().st_size)
