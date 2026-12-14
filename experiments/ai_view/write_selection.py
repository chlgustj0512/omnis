"""Short-lived menus for a reviewed destination that has multiple writes.

A role like 'set' does not identify an occurrence. Selection happens inside a
single response channel. The host must separately identify the reviewed
statement, base revision and whether the request covers the whole statement.
"""
from dataclasses import dataclass
from pathlib import Path
from unicodedata import normalize
from member_selection import Proposal, ask_choice, query_members


@dataclass(frozen=True)
class Write:
    identity: str
    path: str
    role: str
    source: str
    in_loop: bool


@dataclass(frozen=True)
class WriteReview:
    package: Path
    revision: str
    query: tuple
    filters: tuple
    into: str
    selected: Write
    value: int

    def confirmed(self, *, revision, statement, scope):
        """A caller's independent confirmation must cover all invocations."""
        if scope != "statement":
            raise ValueError("이 명령은 소스 한 곳 전체에 적용됩니다. 특정 회차만 바꿀 수 없습니다.")
        if self.revision != revision or self.selected.identity != statement:
            raise ValueError("검토한 판본 또는 대입 문장과 일치하지 않습니다.")
        filters = (*self.filters, "--write", self.selected.role, "--site-id", statement)
        return Proposal(self.package, revision, self.query, filters, self.into, self.selected.source, self.value)


def _rows(report, revision, into):
    if report.get("revision") != revision or report.get("status") not in ("unique","ambiguous"):
        raise ValueError("현재 판본의 대입 위치를 확인할 수 없습니다.")
    rows = report.get("matches", [])
    if not rows or len(rows) != report.get("count"):
        raise ValueError("전체 후보를 확인할 수 없습니다.")
    options = []
    identities = set()
    for i,row in enumerate(rows):
        identity = row.get("statement")
        if (row.get("into") != into or not identity or identity in identities or row.get("choice") != i
                or row.get("write") not in ("init","set") or type(row.get("inLoop")) is not bool
                or not row.get("from") or not row.get("path")):
            raise ValueError("서로 다른 대입 문장과 직접 연결된 값만 지원합니다.")
        identities.add(identity)
        options.append(Write(identity, row["path"], row["write"], row["from"], row["inLoop"]))
    return tuple(options)


def menu(options):
    return [{"번호":str(i), "위치":row.path, "현재 연결":row.source,
             "동작":"초기화" if row.role=="init" else "대입", "반복문 안":row.in_loop}
            for i,row in enumerate(options)]


_TAGS = {"some":"있음", "none":"없음", "confirmed":"확인", "unknown_value":"미확인",
         "ok":"성공", "err":"실패", "execution_failed":"실행실패", "stopped":"작업중단"}


def pattern_menu(report, options):
    """Narrow opt-in view for peer cases on one direct subject. Never
    flatten an enclosing loop or a computed condition to a pattern name."""
    controls = report.get("controls", [])
    if len(controls) != 1 or controls[0].get("kind") != "match":
        raise ValueError("같은 대조 하나 아래의 후보만 요약합니다.")
    expr = controls[0].get("expression")
    if not (isinstance(expr, list) and len(expr) == 2 and expr[0] == "ref"
            and isinstance(expr[1], str) and report.get("names", {}).get(expr[1])):
        raise ValueError("직접 읽은 값의 대조만 요약합니다.")
    items = menu(options)
    seen = set()
    for item, row in zip(items, report["matches"], strict=True):
        trail = row.get("trail", [])
        if row["inLoop"] or len(trail) != 1 or trail[0].get("control") != 0:
            raise ValueError("중첩된 실행 조건은 상세 조회로 확인하세요.")
        node = trail[0].get("pattern")
        tags = []
        while True:
            if (not isinstance(node, list) or len(node) not in (1, 2) or len(tags) >= 32
                    or not isinstance(node[0], str) or node[0] not in _TAGS):
                raise ValueError("정확한 경우 경로가 필요합니다.")
            tags.append(_TAGS[node[0]])
            if len(node) == 1:
                break
            node = node[1]
        label = " / ".join(tags)
        if label in seen:
            raise ValueError("같은 경우 안의 여러 문장은 따로 확인하세요.")
        seen.add(label)
        item["경우"] = label
    return items


def review(tool, package, revision, caller, kind, owner, member, *,
           into, value, scope=None, ask=None, statement=None, module=None, owner_module=None, form=None,
           patterns=False, by_pattern=False):
    # Only an explicit, host-supplied source scope opens this route. Never
    # infer it from a model answer. A selected statement needs no model.
    if scope != "statement":
        return None
    if (statement is None) == (ask is None):
        raise ValueError("고정 문장 하나 또는 후보표에 답할 한 통로가 필요합니다.")
    if type(value) is not int or not into:
        raise ValueError("정수와 값을 받는 이름이 필요합니다.")
    into = normalize("NFC", into)
    query = (caller,kind,owner,member)
    pin = ("--site-id", statement) if statement is not None else ()
    expand = (patterns or by_pattern) and statement is None
    package, filters, report = query_members(tool,package,revision,query,module,owner_module,form,
                                             "--into",into,*pin,"--branches" if expand else "--writes")
    options = _rows(report,revision,into)
    if statement is not None:
        if len(options)!=1 or options[0].identity!=statement:
            raise ValueError("검토한 문장에 직접 연결된 값이 하나여야 합니다.")
        return WriteReview(package,revision,query,filters,into,options[0],value)
    choices = {str(i):row for i,row in enumerate(options)}
    display = pattern_menu(report, options) if expand else menu(options)
    if by_pattern:
        # Unique whole patterns from the checked tree. No arbitrary source
        # names, values, paths or UUIDs are accepted as response keys.
        display = [item["경우"] for item in display]
        choices = dict(zip(display, options, strict=True))
    item = ask_choice(choices, display, ask)
    if item is None:
        return None
    return WriteReview(package,revision,query,filters,into,item,value)
