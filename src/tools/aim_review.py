"""Pinned, example-directed scalar editing. No answer key or caller-supplied path."""
from copy import deepcopy
from itertools import product
from math import prod
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import re

from public_review import PinnedSession, Reject, form, menu, parse, fingerprint, WIDTH
from alternative_review import require, validate, partition, select, encoded, digest_data

AIM_SHA = "709d8d0a4ef4105ed9a03d7b2372c1328171af11d3ea70b38ead41101968b4b9"
CURRENT_AIM_SHA = "4ad06e848db609c958bd18ee37a32f9c1d59b66d297dcc63225003474bc5de4c"
KINDS = {"글자": "text", "정수": "integer", "판정": "boolean"}
MAX_PLANS = 15
MAX_PROPOSALS = 2
MAX_GOALS = 8


def spelling(kind, value):
    require(type(value) is str and "\0" not in value and len(value) <= 2048, "E_VALUE")
    try:
        value.encode("utf8")
    except UnicodeError:
        raise Reject("E_VALUE") from None
    if kind == "integer":
        require(re.fullmatch(r"0|-?[1-9][0-9]*", value), "E_INTEGER")
    elif kind == "boolean":
        require(value in ("true", "false"), "E_BOOLEAN")
    else:
        require(kind == "text", "E_GOAL_TYPE")
    return value


def scalar(row, value):
    kind = KINDS.get(row["type"])
    if kind == "text":
        value = json.loads(value)
    if kind == "boolean":
        value = {"참": "true", "거짓": "false"}.get(value)
    return spelling(kind, value)


def interface(sites, cases, proposals, choices):
    base = menu(sites, proposals, False)
    if sites and proposals < MAX_PROPOSALS:
        item = dict(type="object", properties={
            "cases":dict(type="array", items=dict(type="integer", minimum=1, maximum=cases),
                         minItems=1, maxItems=cases),
            "value":dict(type="string")}, required=["cases", "value"], additionalProperties=False)
        seek = form(["seek"], goals="array")
        seek["properties"]["goals"].update(items=item, minItems=1, maxItems=min(MAX_GOALS, cases))
        base["oneOf"].insert(1, seek)
    if choices:
        use = form(["apply"], candidate="integer")
        use["properties"]["candidate"].update(minimum=min(choices), maximum=max(choices))
        base["oneOf"].append(use)
    return base


class AimReview:
    """All changing proposals are isolated. Explicit apply links a newly verified copy once."""

    def __init__(self, exe, aim, witness, package, revision, examples, sha, work):
        self.engine = PinnedSession(exe, package, revision, examples, sha)
        self.work = Path(work).resolve(strict=True)
        self.aim = Path(aim).resolve(strict=True)
        self.witness = Path(witness).resolve(strict=True)
        self._list = []
        self._choices = {}
        self._issued = 0
        self.attempts = 0
        self.closed = False
        self.audit = []
        self.native = []  # receipts from verified isolated proposals only

    @property
    def destination(self):
        return self.work / "reviewed.ons"

    def schema(self):
        require(not self.closed, "E_CLOSED")
        return interface(len(self._list), len(self.engine.spec["cases"]), self.attempts, self._choices)

    def _listing(self):
        engine = self.engine
        rows = engine.observe_inputs()["results"]
        if not self._list:
            self._list = engine.list(True)["값목록"]
        examples = []
        for i, row in enumerate(rows, 1):
            value = scalar(row, row["before"]) if row["type"] in KINDS else row["before"]
            examples.append([i, row["entry"], row["args"], row["type"], value])
        return {"예시열":["case", "기능", "입력", "종류", "현재값"], "예시":examples,
                "위치열":["site", "함수", "문장", "순번", "종류", "기존값", "사용처"],
                "위치":[[v[k] for k in ("site","함수","문장","순번","종류","값","사용처")] for v in self._list]}

    def _goals(self, goals):
        rows = self.engine.first["results"]
        wanted = {}
        inputs = {}
        for goal in goals:
            for case in goal["cases"]:
                require(case not in wanted, "E_DUPLICATE_CASE")
                row = rows[case - 1]
                value = spelling(KINDS.get(row["type"]), goal["value"])
                require(value != scalar(row, row["before"]), "E_UNCHANGED")
                wanted[case] = value
        for i, row in enumerate(rows, 1):
            key = (row["id"], tuple(row["args"]))
            require(inputs.setdefault(key, wanted.get(i)) == wanted.get(i), "E_INCONSISTENT")
        return wanted

    def _singles(self, wanted):
        edits = {}
        for case, value in wanted.items():
            row = self.engine.first["results"][case - 1]
            old = scalar(row, row["before"])
            for v in self._list:
                if row["entry"] not in [v["함수"], *v["사용처"]]:
                    continue
                if v["종류"] == KINDS[row["type"]] and v["값"] == old:
                    site = v["site"]
                    edits[site, value] = [dict(site=site, old=old, new=value)]
        return [edits[k] for k in sorted(edits)]

    def _evaluate(self, edits, mode):
        engine = self.engine
        bound = validate(engine, edits)
        for item in bound:
            spelling(item["kind"], item["new"])
        receipt, args = engine.plan_many(edits)
        with TemporaryDirectory(dir=self.work) as folder:
            path = Path(folder) / "proposal.ons"
            revision = engine.materialize(path, receipt, args)
            proof = fingerprint(path)
            data = engine.observe_inputs(path, revision)
            require(fingerprint(path) == proof, "E_EDIT_MISMATCH")
        changed = {}
        for i, row in enumerate(data["results"], 1):
            require(row["changed"] == (row["beforeState"] != row["afterState"]), "E_STATE")
            if row["changed"]:
                changed[i] = (scalar(row, row["after"]) if row["type"] in KINDS else row["after"])
        self.native.append(dict(mode=mode, bound=bound, revision=revision, proof=proof,
                                states=[r["afterState"] for r in data["results"]]))
        return dict(changes=edits, bound=bound, receipt=receipt, args=args,
                    proof=proof, revision=revision, report=data, changed=changed)

    def _matches(self, plans, wanted):
        # Use native typed state equality for protected cases. For changed cases
        # only scalar types have an injective, checked representation here.
        s = self.engine
        matrix = []
        expected = []
        for i, before in enumerate(s.first["results"], 1):
            states = [before["beforeState"], *[p["report"]["results"][i-1]["afterState"] for p in plans]]
            labels = partition(states)
            matrix.append(labels)
            if i not in wanted:
                expected.append(0)
                continue
            acceptable = {labels[j] for j, p in enumerate(plans, 1) if p["changed"].get(i) == wanted[i]}
            require(len(acceptable) <= 1 and 0 not in acceptable, "E_STATE")
            expected.append(next(iter(acceptable), max(labels)+1))
        pinned = fingerprint(self.aim)
        require(pinned in (AIM_SHA, CURRENT_AIM_SHA), "E_AIM_IMAGE")
        raw = s.run("run", self.aim, "목표::일치", "--arg", encoded(expected), "--arg", encoded(matrix))
        require(fingerprint(self.aim) == pinned and raw.startswith("성공(") and raw.endswith(")"), "E_AIM_IMAGE")
        matches = json.loads(raw[3:-1])
        direct = [j for j, p in enumerate(plans, 1) if p["changed"] == wanted]
        require(type(matches) is list and all(type(j) is int for j in matches) and matches == direct, "E_AIM_RESULT")
        return [plans[j-1] for j in matches], matrix

    def _seek(self, goals):
        wanted = self._goals(goals)
        singles = self._singles(wanted)
        require(0 < len(singles) <= MAX_PLANS, "E_EMPTY" if not singles else "E_SEARCH_LIMIT")
        plans = [self._evaluate(edits, "single") for edits in singles]
        # Join only independently matching single-feature proposals, then
        # execute every combination again. Never infer that effects add up.
        by_entry = {}
        for case, value in wanted.items():
            key = self.engine.first["results"][case-1]["id"]
            by_entry.setdefault(key, {})[case] = value
        if 1 < len(by_entry) <= WIDTH:
            factors = [self._matches(plans, part)[0] for part in by_entry.values()]
            if all(factors):
                require(len(plans) + prod(map(len, factors)) <= MAX_PLANS, "E_SEARCH_LIMIT")
                for group in product(*factors):
                    edits = [p["changes"][0] for p in group]
                    if len(set(c["site"] for c in edits)) == len(edits):
                        plans.append(self._evaluate(edits, "combined"))
        elif len(by_entry) > WIDTH:
            raise Reject("E_SEARCH_LIMIT")
        eligible, matrix = self._matches(plans, wanted)
        witnesses = select(self.engine, self.witness, matrix)
        self.audit.append(dict(goals=goals, expected=sorted(wanted.items()), considered=len(plans),
                               witnesses=witnesses, qualified=[p["revision"] for p in eligible]))
        return self._offer(eligible, len(plans), witnesses, "seek")

    def _offer(self, eligible, tried, witnesses, mode):
        answers = []
        for p in eligible:
            self._issued += 1
            self._choices[self._issued] = (p, digest_data(p))
            answers.append(dict(candidate=self._issued, sites=[c["site"] for c in p["changes"]]))
        output = {"검토수":tried, "후보":answers}
        if eligible:
            output["바뀐예시"] = [[i,v] for i,v in sorted(eligible[0]["changed"].items())]
            output["나머지예시유지"] = True
        if mode == "seek":
            output.update(구별입력=witnesses, 범위="같은 기존값 단일 교체와 기능별 일치안 조합. 전체 해법은 미확인.")
        return output

    def _apply(self, number):
        require(number in self._choices, "E_CHOICE")
        p, digest = self._choices[number]
        require(digest_data(p) == digest, "E_EDIT_MISMATCH")
        engine = self.engine
        dest = self.destination
        require(not dest.exists(), "E_CONFLICT")
        with TemporaryDirectory(dir=self.work) as folder:
            staged = Path(folder) / "approved.ons"
            rev = engine.materialize(staged, p["receipt"], p["args"])
            require(rev == p["revision"] and fingerprint(staged) == p["proof"], "E_EDIT_MISMATCH")
            report = engine.observe_inputs(staged, rev)
            require(report == p["report"] and fingerprint(staged) == p["proof"], "E_EDIT_MISMATCH")
            engine.current()
            try:
                # Both paths live in the same session directory. Windows rename
                # refuses an existing target. POSIX rename would overwrite it.
                if os.name == "nt":
                    os.rename(staged, dest)
                else:
                    os.link(staged, dest)
            except FileExistsError:
                raise Reject("E_CONFLICT") from None
            except OSError as exc:
                raise Reject("E_PUBLISH") from exc
        self.closed = engine.saved = True
        return dict(candidate=number, revision=rev, proof=p["proof"], ticket=deepcopy(p["receipt"]))

    def act(self, action):
        schema = self.schema()
        op = action.get("tool") if type(action) is dict else None
        try:
            require(op and parse(encoded(action), schema) == action, "E_TOOL")
            self.engine.current()
            if op == "ask":
                require(action["question"].strip(), "E_QUESTION")
                self._choices.clear()
                self.closed = True
                return dict(question=action["question"])
            if op == "list":
                return self._listing()
            if op == "source":
                return self.engine.source()
            if op == "apply":
                return self._apply(action["candidate"])
            self._choices.clear()
            self.attempts += 1
            if op == "seek":
                return self._seek(deepcopy(action["goals"]))
            changes = deepcopy(action["changes"])
            plan = self._evaluate(changes, "explicit")
            require(plan["changed"], "E_NO_OBSERVED_CHANGE")
            return self._offer([plan], 1, [], "edit")
        except Exception:
            self._choices.clear()
            raise
