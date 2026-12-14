"""Bind one synchronous selection to a native, revision-checked edit proposal.

The trusted host supplies all paths, query, revision and integer, and owns the
request/response channel. The responder sees a menu and schema, never argv.
This module only invokes find-reads. It cannot approve or publish an edit.
"""
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess


@dataclass(frozen=True)
class Proposal:
    package: Path
    revision: str
    query: tuple
    filters: tuple
    into: str
    previous: str
    value: int

    def arguments(self, candidate):
        """Shared argv tail for edit-members and verify-members after review."""
        target = Path(candidate).resolve()
        if target == self.package:
            raise ValueError("원본을 후보 파일로 사용할 수 없습니다.")
        return (self.package, self.revision, target, *self.query, self.previous,
                "int", str(self.value), *self.filters, "--into", self.into)


def _select(report, revision, style, ask):
    if report.get("revision") != revision or report.get("status") not in ("unique", "ambiguous"):
        raise ValueError("조회한 판본이나 후보 상태가 맞지 않습니다.")
    rows = report.get("matches", [])
    if not rows or len(rows) != report.get("count"):
        raise ValueError("후보표가 완전하지 않습니다.")
    names = set()
    entries = {}
    menu = []
    forms = {"copy":"복사", "record":"생성", "call":"호출"}
    for i, row in enumerate(rows):
        into, previous = row.get("into"), row.get("from")
        if (row.get("choice") != i or row.get("form") not in forms or
                not into or into in names or into == "보류" or not previous):
            raise ValueError("직접 연결과 받는 이름이 하나씩 분명한 범위로 좁혀 주세요.")
        names.add(into)
        entries[str(i) if style == "number" else into] = (into, previous)
        menu.append({"번호":str(i), "이름":into, "방식":forms[row["form"]], "현재 연결":previous})
    return ask_choice(entries, menu, ask)


def ask_choice(entries, menu, ask):
    """Only the host owns entries. Reject extra or duplicated JSON properties."""
    schema = {"type":"object", "properties":{"move":{"type":"string", "enum":[*entries, "보류"]}},
              "required":["move"], "additionalProperties":False}
    # No pending or global number table. Only this call's answer is consumed.
    # Menu and schema objects handed out do not share mutable data with entries.
    raw = ask(menu, schema)
    if not isinstance(raw, str):
        raise ValueError("응답은 JSON 문자열이어야 합니다.")
    pairs = json.loads(raw, object_pairs_hook=tuple)
    if not (isinstance(pairs, tuple) and len(pairs) == 1 and pairs[0][0] == "move"
            and isinstance(pairs[0][1], str)):
        raise ValueError("move 한 칸만 허용합니다.")
    key = pairs[0][1]
    if key == "보류":
        return None
    if key not in entries:
        raise ValueError("현재 후보표에 없는 답입니다.")
    return entries[key]


def query_members(tool, package, revision, query, module, owner_module, form, *options):
    filters = tuple(part for flag, arg in (("--module", module), ("--owner-module", owner_module),
                                            ("--form", form)) if arg is not None for part in (flag, arg))
    package = Path(package).resolve(strict=True)
    cmd = [Path(tool).resolve(strict=True), "find-reads", package, revision, *query, *filters, *options]
    output = subprocess.run(cmd, check=True, capture_output=True, timeout=60).stdout
    return package, filters, json.loads(output)


def propose(tool, package, revision, caller, kind, owner, member, *,
            value, style, ask, module=None, owner_module=None, form=None):
    """Read one complete native menu. Return None for hold, never guess a target."""
    if type(value) is not int or style not in ("number", "label"):
        raise ValueError("정수와 number 또는 label 방식이 필요합니다.")
    query = (caller, kind, owner, member)
    package,filters,report = query_members(tool,package,revision,query,module,owner_module,form,"--list")
    pick = _select(report, revision, style, ask)
    if pick is None:
        return None
    return Proposal(package, revision, query, filters, *pick, value)
