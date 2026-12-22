"""Interactive extraction. Rebuild the chosen range from a fresh checked snapshot."""
from copy import copy, deepcopy
from hashlib import sha256
import json
import re
from tempfile import TemporaryDirectory
from pathlib import Path
from unicodedata import normalize

from refactor_assist import marked_names, requested_name, QUOTED, wire
from refactor_block import Flow, HEADS
from refactor_explore import function_root, overview
from refactor_intent import clauses
from refactor_ops import children, descend, encode, expressions, invariant, Refusal, require
from refactor_sources import addresses


def helper_name(request, explicit):
    # "묶어" alone could also describe a change to parameters. In guide, ask
    # the user to choose a function extraction explicitly before proceeding.
    marked = {next(v for v in m.groups() if v) for m in
              re.finditer(QUOTED + r"\s*(?:으)?로\s*묶", request)}
    if explicit is not None:
        marked.add(normalize("NFC", explicit))
    require(len(marked) <= 1, "E_NAME 새 함수 이름을 하나만 지정하세요.")
    selected = next(iter(marked), None)
    return requested_name(request, selected) if marked_names(request, selected) else None


def hints(request):
    """Literal hints for sorting the manual menu. Never authorize an edit."""
    request = " ".join(part for part, protected in clauses(request) if not protected)
    widths = set()
    for word, size in (("한|하나|one", 1), ("두|둘|two", 2), ("세|셋|three", 3)):
        if re.search(r"(?<!\w)(?:(?:" + word + r")\s*(?:단계|계산|문장|steps?|calculations?)|"
                     r"(?:계산|단계|문장)\s*(?:" + word + r"))(?:만|을|를|씩)?(?!\w)", request, re.I):
            widths.add(size)
    operations = {op for pattern, op in (
        (r"곱하|곱해|곱한|곱셈|\bmultip(?:ly|lied|lication)\b", "*"),
        (r"더하|더해|더한|덧셈|\b(?:add|addition)\b", "+"),
        (r"빼서|차감하|뺄셈|\bsubtract\b", "-"),
        (r"나누|나눠|나눗셈|\bdivide\b", "/")) if re.search(pattern, request, re.I)}
    return widths, operations


def calculations(nodes, fn, protected):
    """Only adjacent declarations. Stop on effects, writes, returns and branch boundaries."""
    for parent in descend(nodes, fn):
        if parent["kind"] not in HEADS:
            continue
        run = []
        for row in children(nodes, parent):
            if row["kind"] not in ("const", "var") or row["attributes"]["name"] in protected:
                run.clear()
                continue
            ops = set()
            def visit(expr):
                if expr[0] == "binary":
                    ops.add(expr[1])
                elif expr[0] == "propagate":
                    ops.add("@propagate")
                return expr
            expressions(deepcopy(row), visit)
            if "@propagate" in protected and "@propagate" in ops:
                run.clear()
                continue
            run.append((row["id"], ops))
            # The fallback is a short menu, not an exhaustive range search.
            for size in range(1, min(3, len(run))+1):
                yield [uid for uid, _ in run[-size:]], set.union(*(s for _, s in run[-size:]))


def excerpt(lines, group, span, count):
    first, last = span.split("..")[0], span.split("..")[-1]
    start, stop = group.index(first), group.index(last)
    selected = set(group[start:stop+1])
    body = [v for k, v in lines.items() if k in selected or
            any(k.startswith(p+"-") for p in selected)]
    require(len(body) == count, "E_SCOPE 선택한 원문을 대조하지 못했습니다.")
    return dict(source="\n".join(body), before=lines.get(group[start-1]) if start else None,
                after=lines.get(group[stop+1]) if stop+1 < len(group) else None)


class Menu:
    """Keep stable review text separate from the pack-local IDs used for the actual edit."""
    PAGE_SIZE = 6

    def __init__(self, project, helper, existing=None):
        self.project = project
        self.helper = helper
        self.documents = {}
        self.functions = {}
        self.rows = {}
        self.omitted = {}
        self.widths, self.ops = hints(project.a.request)
        self.pending = []
        self.visited = {}
        _, plan = overview(project, existing=existing, helper=helper, offer=self.offer)
        self.question = plan["question"]
        # Stable sort by visible names, not the random IDs of unpinned source.
        self.pending.sort(key=lambda pair: pair[0])
        self.pages = max(1, (len(self.pending)+self.PAGE_SIZE-1)//self.PAGE_SIZE)
        self.open_page(project.a.page or 1)

    def open_page(self, page):
        require(1 <= page <= self.pages, "E_PAGE 후보 목록의 페이지를 다시 확인하세요.")
        self.page = page
        if page not in self.visited:
            self.rows, self.omitted, self.issues = {}, {}, []
            start = (page-1)*self.PAGE_SIZE
            for _, args in self.pending[start:start+self.PAGE_SIZE]:
                self.add(*args)
            self.visited[page] = self.rows, self.omitted, self.issues
        self.rows, self.omitted, self.issues = self.visited[page]

    @property
    def question_text(self):
        if self.rows:
            return "새 함수로 옮길 계산을 골라 주세요."
        if self.issues:
            return self.issues[0]
        if self.omitted:
            return "이 페이지에서 분리할 수 있는 계산이 없습니다."
        return self.question

    def offer(self, target, file, nodes, fn, path, ids, plan):
        if ids is None:
            for chosen, ops in calculations(nodes, fn, set(plan["keep"])):
                self.queue(target, file, nodes, fn, path, chosen, plan, ops)
        else:
            self.queue(target, file, nodes, fn, path, ids, plan, None)

    def queue(self, target, file, nodes, fn, path, ids, plan, ops):
        manual = ops is not None
        labels = []
        if manual and len(ids) in self.widths:
            labels.append(f"{len(ids)}단계")
        if manual:
            labels.extend(sorted(ops & self.ops))
        rank = (manual and len(ids) not in self.widths, -len(labels), file, target)
        self.pending.append((rank, (target, file, nodes, fn, path, ids, plan, manual, labels)))

    def add(self, target, file, nodes, fn, path, ids, plan, manual, labels):
        if file not in self.documents:
            p = self.project
            rows = json.loads(p.run("locate", path, "--type"))["statements"]
            raw = p.run("show", p.base/file, "--lang", "ko", "--compact").decode("utf8")
            lines = {line.partition(" ")[0]: line for line in raw.splitlines() if line.strip()}
            self.documents[file] = rows, {r["id"]: r["type"] for r in rows}, lines
        rows, types, lines = self.documents[file]
        key = (file, fn["id"])
        if key not in self.functions:
            root = function_root(self.project, file, fn, rows)
            require(root, "E_RANGE 동명 함수의 원문을 구별할 수 없습니다.")
            self.functions[key] = root, addresses(nodes, fn, root)
        root, paths = self.functions[key]
        if callable(ids):
            plan = ids(root=root)
            if "question" in plan:
                self.issues.append(plan["question"])
                self.omitted["E_FEED"] = 1 + self.omitted.get("E_FEED", 0)
                return
            ids, = plan["spans"].values()
        span = paths[ids[0]] if len(ids) == 1 else paths[ids[0]]+".."+paths[ids[-1]]
        try:
            flow = Flow(nodes, fn, span, types, root)
        except Refusal as exc:
            reason = str(exc).split()[0]
            self.omitted[reason] = 1 + self.omitted.get(reason, 0)
            return
        invariant(flow.chosen == ids)
        summary = flow.summary()
        group = [paths[n["id"]] for n in children(nodes, flow.parent)]
        view = excerpt(lines, group, span, summary["statements"])
        row = dict(target=target, file=file, span=span, manual=manual, hints=labels,
                   **view, **summary)
        a = self.project.a
        token = sha256(encode(["omnis-guide/1", self.project.seen, a.request, self.helper,
                               a.cases, a.app_case, getattr(a, "fold_key", None), getattr(a, "task_key", None),
                               a.pair, bool(a.workspace), a.siblings,
                               a.bundle_as, a.fields, a.move_to, self.page, row])).hexdigest()
        require(token not in self.rows, "E_SCOPE 같은 후보가 둘 이상입니다.")
        contract = dict(plan, target=target, spans={span: ids}, manual=manual)
        if manual:
            contract["take"] = [nodes[uid]["attributes"]["name"] for uid in ids]
        self.rows[token] = dict(row, pick=token), contract

    def options(self):
        return [v for v, _ in self.rows.values()]

    def select(self, token):
        require(token in self.rows,
                "E_STALE 선택한 요청이나 후보가 달라졌습니다. 목록을 다시 확인하세요.")
        return self.rows[token]


def confirm(project, existing, helper):
    # The fresh block pass uses a new ONS packing. Recompute every selected ID.
    menu = Menu(project, helper, existing)
    row, contract = menu.select(project.a.pick)
    require(row["target"] == project.a.target and row["span"] == project.a.item,
            "E_SCOPE 선택한 함수 또는 계산과 다릅니다.")
    return contract


def answer(prompt):
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return ""


def ask_user(menu):
    options = menu.options()
    print(f"새 함수 {menu.helper}에 옮길 계산을 골라 주세요.  {menu.page}/{menu.pages}")
    if not options:
        print(menu.question_text)
    if any(row["manual"] for row in options):
        print("코드 이름과 일치하는 계산을 찾지 못했습니다. 아래는 직접 고를 수 있는 후보입니다.")
        print("단계 수와 연산 기호는 정렬에만 사용했습니다. 해당하는 계산이 없으면 취소하세요.")
    for i, row in enumerate(options, 1):
        labels = " · " + ", ".join(row["hints"]) if row["hints"] else ""
        print(f'\n[{i}] {row["target"]} · {row["file"]}{labels}')
        if row["before"]:
            print("    앞에 남음  " + row["before"])
        for line in row["source"].splitlines():
            print("    옮길 부분  " + line)
        if row["after"]:
            print("    뒤에 남음  " + row["after"])
    valid = {str(i): row["pick"] for i, row in enumerate(options, 1)}
    if menu.pages > 1:
        print("\n다음 또는 이전으로 다른 후보를 볼 수 있습니다.")
    while True:
        choice = answer("\n번호를 입력하세요. 취소하려면 Enter를 누르세요. ")
        if choice in ("다음", "n") and menu.page < menu.pages:
            return menu.page+1
        if choice in ("이전", "p") and menu.page > 1:
            return menu.page-1
        if choice in ("", "0"):
            return None
        if choice in valid:
            return valid[choice]
        print("목록에 있는 번호를 입력하세요.")


def guide(a, project_type, prepare, publish, display):
    request = a.target
    helper = helper_name(request, a.new_name)
    if helper is None:
        if a.json:
            require(a.pick is None, "E_STALE 선택할 때 지정한 새 이름을 확인하세요.")
            print(wire(dict(status="ask", field="name", question="새 함수 이름을 알려 주세요.",
                            choices=[], compilerCalls=0)))
            return
        value = answer("새 함수 이름을 입력하세요. 취소하려면 Enter를 누르세요. ")
        if not value:
            print("편집을 취소했습니다. 저장한 사본은 없습니다.")
            return
        helper = requested_name(request, value)
    if a.out:
        require(not a.out.exists(), "E_DESTINATION 이미 있는 경로입니다. 새 폴더 이름을 지정하세요.")
    # Explore without executing user functions or discovering extra consumers.
    probe = copy(a)
    probe.action, probe.request, probe.target = "explore", request, ""
    probe.expect, probe.out, probe.app_case = None, None, []
    with TemporaryDirectory(prefix="om-guide-") as folder:
        project = project_type(probe, Path(folder))
        probe.app_case = a.app_case  # bind the requested probes in the selection
        project.build(project.base, project.work/"review.obc", project.app, project.lock)
        menu = Menu(project, helper)
        seen = project.seen
        project.freshness()
        if a.json and a.pick is None:
            print(wire(dict(status="choose" if menu.rows else "ask", name=helper, question=menu.question_text,
                            page=menu.page, pages=menu.pages, choices=menu.options(), omitted=menu.omitted,
                            seen=seen, compilerCalls=project.commands)))
            return
        if not a.json and not menu.rows and menu.pages == 1:
            print("확인 필요  " + menu.question_text)
            if menu.omitted:
                print("분리할 수 없는 구간  " + ", ".join(menu.omitted))
            return
        pick = a.pick if a.json else ask_user(menu)
        while isinstance(pick, int):
            menu.open_page(pick)
            project.freshness()
            pick = ask_user(menu)
        if pick is None:
            print("편집을 취소했습니다. 저장한 사본은 없습니다.")
            return
        row, _ = menu.select(pick)
    edit = copy(a)
    edit.page = menu.page
    edit.action, edit.target, edit.item, edit.name = "block", row["target"], row["span"], helper
    edit.request, edit.seen, edit.pick, edit.show = request, seen, pick, True
    edit.then = []
    if a.bundle_as:
        edit.then.append(["bundle", edit.target, a.bundle_as])
    if a.move_to:
        module = edit.target.rpartition("::")[0]
        require(module, "E_ALIAS 선택한 함수의 연결 별명을 찾지 못했습니다.")
        edit.then.append(["move", module, a.move_to])
    with TemporaryDirectory(prefix="om-refactor-", dir=a.out.parent if a.out else None) as folder:
        current = project_type(edit, Path(folder))
        final, report = prepare(current)
        current.freshness()
        if not a.json:
            print("\n분리 전\n" + row["source"] + "\n\n변경 후")
            display(report)
            if not a.out:
                print("미리보기입니다. 저장하려면 --out 뒤에 새 폴더를 지정하세요.")
                return
            if answer(f"새 폴더 {a.out}에 사본을 만들려면 저장을 입력하세요. ") != "저장":
                print("편집을 취소했습니다. 저장한 사본은 없습니다.")
                return
        else:
            message = wire(dict(status="saved" if a.out else "candidate", name=helper, choice=row,
                                report=report, compilerCalls=project.commands+report["compilerCalls"]))
        publish(current, final, report)
    if a.json:
        print(message)
    else:
        print(f"새 사본  {a.out}")
