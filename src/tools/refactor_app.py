"""Verify an in-place expression lift against two compiler views of the whole app."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re

from refactor_inputs import TaskChecks
from refactor_ops import Edit, children, descend, function, index, invariant, require
from refactor_scope import identity, package_order
from refactor_share import quote


def type_text(kind, records):
    if isinstance(kind, (str, int)):
        return str(kind)
    head, *args = kind
    if head == "record":
        require(args[0] in records, "E_TYPE 앱에서 쓸 수 있는 묶음 이름을 찾지 못했습니다.")
        return records[args[0]]
    return head + "<" + ",".join(type_text(arg, records) for arg in args) + ">"


def declared_type(raw, span):
    # Even equal concrete types may stand for different parameters.
    # Keep the compiler's original spelling, including nested constructors.
    require(span and len(span) == 2,
            "E_TYPE 공유 원문에서는 새 함수에 쓸 자료형이 명시되어야 합니다. 자료형 위치를 지원하는 실행기를 사용하세요.")
    start, end = span
    require(0 <= start < end <= len(raw), "E_RANGE 자료형 위치가 원문을 벗어났습니다.")
    return raw[start:end].decode()


class SourceEdit(Edit):
    """Existing ONS transform, with file-local keys for unpinned source."""

    def __init__(self, doc, fn, rows, files):
        super().__init__(doc, fn)
        self.file = rows[fn["id"]]["file"]
        self.prefix = f"${files.index(self.file)}/"
        self.pinned = any(not n["id"].startswith("$") for n in descend(self.nodes, fn))
        used = {int(row["path"]) for row in rows.values()
                if row["file"] == self.file and "-" not in row["path"]}
        number = max(used) + 1
        if number > 1_000_000:
            number = next(i for i in range(1, len(used)+2) if i not in used)
        self.number = str(number)

    def new_id(self, kind):
        if self.pinned:
            return super().new_id(kind)
        # Edit.extract creates inputs, output and return in child order.
        return self.prefix + self.number + ("" if kind == "function" else f"-{len(self.new)+1}")

    def add(self, kind, attrs, ids=()):
        if kind == "function" and not self.module:
            require(attrs["name"] not in ("main", "주함수"),
                    "E_ENTRY 새 함수가 앱의 기본 실행 입구를 바꿀 수 있습니다.")
        return super().add(kind, attrs, ids)

    def inferred_type(self, node, checked_types):
        kind = checked_types[node["id"]].get("inferred")
        require(kind, "E_TYPE 새 함수에서 사용할 자료형을 확인하지 못했습니다.")
        return kind

    def module_annotation(self, attrs, inherited_module):
        # A list-imposed module already applies to every declaration in
        # this file. Keep it in the semantic edit but never spell it twice.
        if inherited_module:
            invariant(inherited_module == self.module and attrs["visibility"] in ("package", "module"))
            return " visibility:module" if attrs["visibility"] == "module" else ""
        elif self.module:
            return f' module:{quote(self.module)} visibility:{attrs["visibility"]}'
        return ""

    def lift_types(self, site):
        helper, args = self.nodes[site]["attributes"]["value"][1:]
        types = {key: ref[1] for key, ref in args}
        *_, output, ret = children(self.nodes, self.nodes[helper])
        if self.nodes[site]["kind"] == "return":
            origin, = [n["id"] for n in children(self.nodes, self.fn) if n["kind"] == "output"]
        else:
            origin = site
        types[output["id"]] = origin
        return types, ret["id"]

    def render(self, raw, site, rows, records, *, inherited_module=None, origins=None):
        entry = rows[site]
        uid, args = self.nodes[site]["attributes"]["value"][1:]
        helper = self.nodes[uid]
        attrs = helper["attributes"]
        name = quote(attrs["name"])
        module = self.module_annotation(attrs, inherited_module)
        values = {ref[1]: key for key, ref in args}
        require(len(values) == len(args), "E_CAPTURE 새 함수의 입력을 구별하지 못했습니다.")
        start, end = entry["valueRange"]
        if raw.startswith(b"\xef\xbb\xbf"):
            start, end = start+3, end+3
        invariant(0 <= start < end <= len(raw))
        original = raw[start:end]
        # Change only reference suffixes the parser bound to a captured
        # declaration. Strings and visually identical labels are untouched.
        body, bound = original, len(original)
        for first, last, old in sorted(entry["pinnedReads"], reverse=True):
            lo, hi = first-entry["valueRange"][0], last-entry["valueRange"][0]
            invariant(0 <= lo < hi <= bound and old in values and self.pinned)
            body = body[:lo] + f'@"{values[old]}"'.encode() + body[hi:]
            bound = lo
        lines = []
        def line(pos, text, key):
            suffix = f' @id:"{key}"' if self.pinned else ""
            lines.append(f"{self.number}{pos} {text}{suffix}")

        line("", f"함수 {name}{module}", uid)
        params = []
        def spelling(node):
            if origins:
                return declared_type(unmarked, rows[origins[node["id"]]].get("typeRange"))
            return type_text(node["attributes"]["type"], records)

        unmarked = raw.removeprefix(b"\xef\xbb\xbf")
        *inputs, out, ret = children(self.nodes, helper)
        for i, (node, (key, ref)) in enumerate(zip(inputs, args, strict=True), 1):
            invariant(node["id"] == key)
            label = rows[ref[1]]["display"]
            kind = spelling(node)
            line(f"-{i}", f"입력 {label} 종류:{kind}", key)
            params.append(label + ":" + label + (f'@"{ref[1]}"' if not ref[1].startswith("$") else ""))
        line(f"-{len(inputs)+1}", "출력 " + spelling(out), out["id"])
        line(f"-{len(inputs)+2}", "반환 " + body.decode(), ret["id"])
        # Preserve later line numbers and the file's existing line endings.
        breaks = b"".join(re.findall(rb"\r?\n[ \t]*", original))
        pin = f'@"{uid}"' if self.pinned else ""
        call = f"{name}{pin}(".encode() + breaks + (", ".join(params) + ")").encode()
        nl = b"\r\n" if b"\r\n" in raw else b"\n"
        addition = nl.join(s.encode() for s in lines)
        edited = raw[:start] + call + raw[end:]
        return edited + (nl if edited.endswith(b"\n") else nl*2) + addition + nl, call, addition


class TaskOrigins:
    """Resolve a single image's task sites back to the original checked app."""

    def __init__(self, view, previous, inputs, files):
        # Single-source images omit appFile. Never guess a missing file
        # from a path shared by multiple documents.
        self.single = files[0] if len(files) == 1 else None
        # Only use a relocation after verifying every node and reference.
        # An inserted forwarding return may occupy the old body's address.
        prior = previous.labels if previous else {}
        labels = {(inputs.ids[k] if inputs else k): v for k, v in prior.items()}
        reserved = set(labels.values())
        self.labels, self.sites = {}, {}
        for row in view["statements"]:
            node = row["node"]
            uid = node["id"]
            pin = None if uid.startswith("$") else uid
            label = labels.get(uid, "+" + uid if uid in reserved else uid)
            invariant(not pin or label == pin)
            self.labels[uid] = label
            self.sites[row["file"], row["path"]] = pin, row["line"], node["kind"], label
        count = len(view["statements"])
        invariant(len(self.sites) == len(self.labels) == len(set(self.labels.values())) == count
                  and labels.keys() <= self.labels.keys())
        # Only the verified signature transform may insert a transparent
        # forwarding return. Keep its identity through subsequent edits.
        self.forward = previous.forward if previous else None
        if inputs and not inputs.direct:
            wrapper = inputs.nodes[inputs.uid]["children"][-1]["id"]
            helper = inputs.app.info["helperId"]
            self.forward = tuple(self.labels[inputs.ids[k]] for k in (wrapper, helper, inputs.uid))

    def resolve(self, file, path, uid, line, entry):
        row = self.sites.get((self.single if file is None else file, path))
        require(row and uid == row[0] and
                (row[2] == "function" if entry else type(line) is int and line == row[1]),
                "E_TASK_ID 작업 기록의 파일·문장·고정 ID가 검사한 앱과 다릅니다.")
        return row[3]

    def reader_site(self, site):
        unit = site["unit"]
        if unit:
            # Relocking preserves the package slot and existing declaration IDs.
            return f'lib/{unit}/{site["id"]}'
        row = self.sites.get((site.get("appFile", self.single), site["path"]))
        require(row and (row[0], row[2]) == (site.get("id"), site["kind"]),
                "E_READER 읽기표 진단 위치가 검사한 원문과 다릅니다.")
        return row[3]


class ReaderCheck:
    def finding(self, hit):
        # Ignore intermediate forwarding calls. Retain the observed use,
        # the actual move or acquisition, and the enclosing task scope.
        site = self.reader_site
        moves = sorted((site((move["route"] or [move["site"]])[-1]),
                        site(move["taskStart"]) if "taskStart" in move else "")
                       for move in hit["transfers"])
        exits = sorted((site(item["site"]), site(item["body"]), site(item["acquire"]))
                       for item in hit.get("scopeExits", []))
        orders = sorted((item["operation"], *(site(item[k]) for k in
                         ("register", "launch", "channel", "receive", "acquire")))
                        for item in hit.get("cleanupOrder", []))
        return hit["operation"], site(hit["use"]), moves, exits, orders, bool(hit.get("concurrent"))

    def limit_path(self, path):
        result = []
        for i, edge in enumerate(path):
            site = self.reader_site(edge["site"])
            last = i == len(path)-1
            if "target" not in edge:
                require(last and edge["site"]["kind"] == "loop", "E_READER 반복 위치가 잘못되었습니다.")
                result.append((site,))
                continue
            target = self.reader_site(edge["target"])
            index = edge["index"]
            require(type(index) is int and index >= 0 and edge["target"]["kind"] == "function",
                    "E_READER 호출 위치가 잘못되었습니다.")
            if self.forward and target == self.forward[1]:
                # Never skip a cut at the wrapper itself. Its body used to be inspected.
                if not last and site == self.forward[0] and index == 0:
                    continue
                target = self.forward[2]
            result.append((site, index, target))
        return tuple(result)

    def __init__(self, origins, data, forward=None):
        self.reader_site = origins.reader_site
        self.forward = forward or origins.forward
        self.evidence = {group: sorted(map(self.finding, data[group])) for group in ("findings", "conditional")}
        self.counts = {k: data.get(k, 0) for k in ("unexpandedCalls", "unexpandedLoops")}
        if data.get("unresolvedOrders"):
            self.counts["unresolvedOrders"] = data["unresolvedOrders"]
        self.limits, self.places = Counter(), {}
        require(not data.get("omittedLimits"), "E_READER_SCOPE 읽기표 검사의 일부 경로가 상세 기록에서 빠졌습니다.")
        totals = Counter()
        for row in data.get("limits", []):
            count, path = row["count"], row["path"]
            require(path and type(count) is int and count > 0, "E_READER 미분석 경로 또는 횟수가 잘못되었습니다.")
            key = row["reason"], self.limit_path(path)
            self.limits[key] += count
            end = path[-1]
            category = "unexpandedCalls" if "target" in end else "unexpandedLoops"
            totals["unresolvedOrders" if row["reason"] == "cleanup-order" else category] += count
            site = end["site"]
            file = site.get("appFile") or (f'패키지 {site["unit"]}' if site["unit"] else "")
            self.places[key] = f'{file} {site["path"]}'.strip()
        require(totals == Counter(self.counts),
                "E_READER_SCOPE 미분석 경로와 합계가 일치하지 않습니다. 실행기 판본을 확인하세요.")

    def compare(self, before, app, name):
        for key, count in self.limits.items():
            require(count <= before.limits[key],
                    f"E_READER_SCOPE {app} · {name} · {self.places[key]}에서 읽기표 검사가 멈춘 경로가 늘었습니다 "
                    f"({key[0]}, {before.limits[key]} → {count}).")
        require(before.evidence == self.evidence,
                f"E_READER_CHANGE {app} · {name} · 읽기표 만료 진단이나 인계 위치가 달라졌습니다.")
        counts = {group: len(items) for group, items in self.evidence.items()}
        return dict(entry=name, **counts, **self.counts)


class DocumentSites:
    """A packed program or one consumer with a checked lock and fixed library IDs."""
    def __init__(self, packages):
        self.packages = packages
        self.forward = None

    def reader_site(self, site):
        unit, uid = site["unit"], site.get("id")
        require(type(unit) is int and unit in self.packages, "E_READER 읽기표 검사의 모듈이 다릅니다.")
        if self.packages[unit] is not None:
            require(uid, "E_READER 패키지 안의 진단 위치에 고정 ID가 필요합니다.")
            return self.packages[unit] + "/" + uid
        return uid or "app/" + site["path"]


def document_report(project, directory, app, lock, entry):
    """Use the exact package used for the task trace, including IDs assigned on pack."""
    source = directory / app
    if lock:
        libs = project.libraries(directory, lock)
        raw = (directory / lock).read_bytes()
        links = json.loads(raw)["imports"]
        pairs = package_order(links)
        data = project.run("review-readers-linked", entry.removeprefix("app/"), directory / lock, source, *libs)
        consumer, *units = data["units"]
        require(consumer["kind"] == "consumer" and
                consumer["sourceTextSha256"] == sha256(source.read_bytes().removeprefix(b"\xef\xbb\xbf")).hexdigest() and
                data["lockSha256"] == sha256(raw).hexdigest() and
                units == [dict(kind="package", packageId=k, revision=v) for k, v in pairs],
                "E_READER 읽기표 검사와 실행의 원문·잠금·패키지 판본이 다릅니다.")
        packages = dict(enumerate([None, *(k for k, _ in pairs)]))
    else:
        if source.suffix == ".omni":
            source, expected = project.packed_sources[directory]
        else:
            expected = project.checked[app]
            if directory == project.after:
                expected = project.generated.get(app, expected)
        data = project.run("review-readers", source, entry)
        raw = source.read_bytes()
        require(sha256(raw).hexdigest() == expected, "E_STALE 읽기표를 검사한 패키지가 달라졌습니다.")
        pair = identity(json.loads(raw))
        require(identity(data) == pair, "E_READER 읽기표 검사와 실행의 패키지 판본이 다릅니다.")
        packages = {0: pair[0]}
    sites = DocumentSites(packages)
    focus = data["selected"]
    prefix = packages.get(focus["unit"])
    require(data["analysis"] == "reader-after-handoff" and focus["kind"] == "function" and
            sites.reader_site(focus) == (prefix + "/" + entry if prefix else entry),
            "E_READER 읽기표 검사와 실행의 시작 함수가 다릅니다.")
    return sites, data


def reader_checks(project, app, lock, results):
    """One comparison per actual file entry, across inputs, quanta and limits."""
    linked = project.linked_apps.get(app)

    def review(directory, entry):
        if linked:
            return linked.reader_review(project, directory, entry)
        return document_report(project, directory, app, lock, entry)

    checks = []
    entries = {r["tasks"]["entryId"]: r["entry"] for r in results if "files" in r.get("tasks", {})}
    for entry, name in entries.items():
        key = app, entry
        before = project.reader_reports.get(key)
        if before is None:
            before = ReaderCheck(*review(project.base, entry))
        sites, data = review(project.after, entry)
        change = project.input_change
        # Only this step's verified wrapper is transparent. The following
        # step compares against the actual new call path, not a rewritten one.
        forward = change.forward if change and app in change.apps else None
        after = ReaderCheck(sites, data, forward)
        checks.append(after.compare(before, app, name))
        project.reader_reports[key] = ReaderCheck(sites, data) if forward else after
    return checks


APP_EDITS = ("extract", "signature", "reorder")


def view_option_error(a):
    """Apply the same scope rules whether the app was explicit or inferred."""
    if (a.action != "explore" and a.action not in APP_EDITS) or any(s[0] not in APP_EDITS for s in a.then):
        return "앱 원문은 explore, extract, reorder, signature 단계에서 조회·편집하세요."
    if a.siblings or a.require_virt:
        return "앱 원문 편집은 Windows에서 검사합니다. --siblings와 --require-virt는 지원하지 않습니다."
    if a.member is not None or a.new_name is not None:
        return "앱 원문에서는 --request로 이름을 찾고 explore 함수 --choices로 분리 후보를 조회하세요."


def single_app_view(a, imports):
    """Keep package-only inquiries and workspace edits on their existing path."""
    if getattr(a, "workspace", None) or getattr(a, "siblings", False):
        return False
    if a.action != "explore" and a.action not in APP_EDITS:
        return False
    if not a.lock:
        # Table callbacks report physical failure sites. Repacking could
        # move even untouched statements. Require a source-capable sequence
        # up front, never switch identity policies after a failed comparison.
        return bool(getattr(a, "app_file", None) or
                    (getattr(a, "table_stream_case", None) and not view_option_error(a)))
    steps = [(a.action, a.target), *(step[:2] for step in a.then)]
    local = any(target and target.rpartition("::")[0] not in imports
                for op, target in steps if op == "explore" or op in APP_EDITS)
    if not (a.app_file or local):
        return False
    problem = view_option_error(a)
    require(not problem, f"E_SCOPE {problem}")
    return True


class Application:
    def __init__(self, name, files, prior, members=None):
        previous = prior.linked_apps[name] if prior else None
        self.name = name
        self.files = files
        self.members = members
        self.labels = [m[0] for m in members] if members else [Path(file).name for file in files]
        self.paths = dict(zip(self.labels, files, strict=True))
        self.bindings = {label: args for label, _, args in members or () if args}
        self.groups = {}
        self.copied_types, self.lifted_values = {}, {}
        for label, path in self.paths.items():
            self.groups.setdefault(path, []).append(label)
        if previous and (members or previous.members):
            require(previous.members == members and previous.files == files,
                    "E_STALE 편집 단계 사이에 모듈과 원문의 연결이 바뀌었습니다.")
        self.modules = previous.modules if previous else {}
        self.manifest = previous.manifest if previous else None
        self.info = {}
        self.view = previous.view if previous else None
        self.key = previous.key if previous else None
        self.inputs = None
        self.origins = previous.origins if previous else None
        self.pending_sites = previous.pending_sites if previous else False

    def lock(self, project):
        return project.lock if self.name == project.app else project.consumers[self.name][0]

    def command_inputs(self, project, directory, args):
        """One source selection for inspection, compilation and reader review."""
        if project.input_list:
            invariant(not args)
            return ["--inputs", directory/project.input_list], []
        options = list(args)
        for file in self.files[1:]:
            options.extend(["--source", directory/file])
        return [directory/self.files[0]], options

    @staticmethod
    def source_digest(project, directory, file):
        # Compare the compiler's view to the captured input, not to a
        # second read of the same temporary file the compiler inspected.
        raw = ((directory/file).read_bytes() if directory == project.after and file in project.generated
               else project.snapshots[file])
        return sha256(raw.removeprefix(b"\xef\xbb\xbf")).hexdigest()

    def inspect(self, project, directory, inputs):
        listed = project.input_list
        if directory == project.base:
            self.pending_sites = "signature" in (project.a.action, *(step[0] for step in project.a.then))
        elif project.a.action == "signature":
            # Only one signature step is allowed. Keep sites across earlier
            # intermediate copies, then stop collecting them.
            self.pending_sites = False
        report = json.loads(project.run("check-target", *inputs, "--json", "--edit-view",
                                        *(["--input-sites"] if self.pending_sites else [])))
        view = report["editView"]
        require(view["format"] == "omnis-app-view/1" and report["buildable"] and
                [r["file"] for r in report["sources"]] == self.labels,
                "E_SCOPE 편집을 위해 확인한 앱의 원문 목록이 달라졌습니다.")
        standalone = len(self.files) == 1 and not self.lock(project)
        key = report.get("inputKey")
        require(key is None if standalone else isinstance(key, str) and key,
                "E_STALE 편집할 앱의 제작 입력 키를 확인할 수 없습니다.")
        if self.members:
            require([(r["file"], r.get("module"), r.get("bindings")) for r in report["sources"]] == self.members,
                    "E_STALE 입력 목록과 검사한 모듈·자료형·칸의 연결이 다릅니다.")
        if listed:
            modules = {r["file"]: r["module"] for r in report["sources"] if "module" in r}
            if directory == project.after:
                require(modules == self.modules, "E_SCOPE 입력 목록의 모듈 소속이 바뀌었습니다.")
            self.modules = modules
            self.manifest = (key, report["sources"])
        if listed or standalone or project.a.action == "anchor":
            for file, row in zip(self.files, report["sources"], strict=True):
                require(self.source_digest(project, directory, file) == row["sourceTextSha256"],
                        f"E_STALE 편집을 위해 확인한 원문이 달라졌습니다. {file}")
        if project.scope or (listed and project.lock):
            lock = self.lock(project)
            expected = project.checked[lock]
            if directory == project.after:
                expected = project.generated.get(lock, expected)
            require(key.endswith("." + expected), f"E_STALE {self.name}의 검토 키와 잠금 판본이 다릅니다.")
        if directory == project.after:
            if self.name != project.app:
                require(key.rpartition(".")[0] == self.key.rpartition(".")[0] and view == self.view,
                        f"E_INVERSE {self.name}의 원문 순서·참조·자료형 또는 효과가 달라졌습니다.")
            elif self.inputs:
                self.inputs.verify(project, view)
            elif "packageFile" in self.info:
                # A private helper may change the dependency's revision, never
                # the application's resolved references, types, sites or effects.
                require(key.rpartition(".")[0] == self.key.rpartition(".")[0] and view == self.view,
                        "E_INVERSE 패키지 편집으로 앱의 원문·선언·참조·자료형 또는 효과가 달라졌습니다.")
                package, revision = project.versions[self.info["packageFile"]]
                require(package == self.info["packageId"] and revision != self.info["beforeRevision"]
                        and key != self.key, "E_REVISION 분리한 패키지와 앱의 새 판본을 확인하지 못했습니다.")
                self.info["afterRevision"] = revision
            else:
                self.verify(view)
            if self.bindings:
                self.verify_parameters(project, view)
            self.info["inputKeys"] = dict(before=self.key, after=key)
        if self.name in project.tasks:
            self.origins = TaskOrigins(view, self.origins, self.inputs, self.labels)
        self.view, self.key = view, key
        return report["sha256"]

    def verify_parameters(self, project, checked):
        # Concrete nodes alone cannot tell T from U when both happen to be
        # integers. Preserve selectors even if two slots bind the same function.
        def slots(view, after):
            types, fields, texts = {}, {}, {}
            for row in view["statements"]:
                file = row["file"]
                if file not in self.bindings:
                    continue
                key = row["node"]["id"]
                path = self.paths[file]
                if "typeRange" in row or "inlineTypes" in row:
                    if path not in texts:
                        data = (project.after/path).read_bytes() if after else project.snapshots[path]
                        texts[path] = data.removeprefix(b"\xef\xbb\xbf")
                    if "typeRange" in row:
                        types[key] = declared_type(texts[path], row["typeRange"])
                if "fieldSlots" in row or "inlineTypes" in row or "callSlots" in row:
                    spelled = [declared_type(texts[path], span) for span in row.get("inlineTypes", ())]
                    fields[key] = row.get("fieldSlots"), spelled, row.get("callSlots")
            return types, fields

        types, fields = slots(self.view, False)
        for new, original in self.copied_types.items():
            types[new] = types[original]
        for original, new in self.lifted_values.items():
            if original in fields:
                fields[new] = fields.pop(original)
        if self.inputs:
            types = {self.inputs.ids[k]: v for k, v in types.items()}
            fields = {self.inputs.ids[k]: v for k, v in fields.items()}
        require((types, fields) == slots(checked, True),
                "E_INVERSE 공유 원문의 자료형 표기 또는 칸·함수 선택이 달라졌습니다.")

    def build(self, project, directory, image, args):
        source, options = self.command_inputs(project, directory, args)
        expected = self.inspect(project, directory, [*source, *options])
        if self.key:
            options.extend(["--expect-inputs", self.key])
        project.run("build", *source, image, *options)
        require(sha256(image.read_bytes()).hexdigest() == expected,
                "E_STALE 편집을 위해 검사한 실행 파일과 제작 결과가 달라졌습니다.")

    def reader_review(self, project, directory, entry):
        key = self.info["inputKeys"]["before" if directory == project.base else "after"]
        origins = project.task_images[directory][self.name][2]
        # Select the root from the real execution, not an unqualified
        # function name or a path copied from another document.
        pos = next((pos for pos, row in origins.sites.items()
                    if row[2] == "function" and row[3] == entry), None)
        require(pos, "E_READER 작업 시작 함수를 앱 원문에서 확인하지 못했습니다.")
        file, path = pos
        args = project.library_args(directory, self.lock(project))
        source, options = self.command_inputs(project, directory, args)
        if key:
            options.extend(["--expect-inputs", key])
        data = project.run("review-readers", *source, path, "--app-file", file, *options)
        if not key:
            # A standalone, unlocked file has only a source digest.
            invariant(len(self.files) == 1 and not self.lock(project))
            digest = self.source_digest(project, directory, self.files[0])
            require(data["sources"] == [dict(file=file, sourceTextSha256=digest)],
                    "E_READER 작업 실행과 읽기표 검사의 원문이 다릅니다.")
        require(data["format"] == "omnis-app-readers/1" and data.get("inputKey") == key and
                origins.reader_site(data["selected"]) == entry,
                "E_READER 작업 실행과 읽기표 검사의 판본 또는 시작 함수가 다릅니다.")
        return origins, data

    def document(self, checked=None):
        statements = (checked or self.view)["statements"]
        rows = {r["node"]["id"]: r for r in statements}
        invariant(len(rows) == len(statements))
        doc = dict(nodes=[r["node"] for r in rows.values()], packageId=None, extensions={},
                   roots=[k for k, r in rows.items() if "-" not in r["path"]])
        return rows, doc

    @staticmethod
    def select(a, rows, doc):
        module, sep, name = a.target.rpartition("::")
        if sep:
            require(module and any(n["attributes"].get("module") == module for n in doc["nodes"]),
                    f"E_ALIAS 앱 모듈 또는 연결된 패키지 별명을 확인하세요. {a.target}")
        # Temporary position keys must never select a new target on a later revision.
        local = [n for n in doc["nodes"] if (not a.app_file or rows[n["id"]]["file"] == a.app_file)
                 and not (n["id"].startswith("$") and n["id"] == name)]
        return function({"nodes": local}, name, module or None)

    def edit_target(self, a, rows, doc):
        # A valid edit of a different declaration can pass both the inverse
        # check and every example. Bind the request to the compiler's row.
        fn = self.select(a, rows, doc)
        uid = fn["id"]
        row = rows[uid]
        attrs = row["node"]["attributes"]
        names = {attrs["name"]}
        if not uid.startswith("$"):
            names.add(uid)
        if "module" in attrs:
            names |= {attrs["module"] + "::" + name for name in names}
        require(fn == row["node"] and fn["kind"] == "function" and a.target in names
                and (not a.app_file or a.app_file == row["file"]),
                "E_SCOPE 요청한 앱 함수와 검사한 원문의 선언이 다릅니다.")
        return fn

    def instances(self, rows, fn):
        """Match the same source declaration, never a homonym in a different file."""
        first = rows[fn["id"]]
        labels = self.groups[self.paths[first["file"]]]
        if len(labels) == 1:
            return [fn]
        matches = {row["file"]: row["node"] for row in rows.values()
                   if row["path"] == first["path"] and row["line"] == first["line"]}
        ordered = [first["file"], *(f for f in labels if f != first["file"])]
        for file in ordered:
            node = matches.get(file)
            require(node and node["kind"] == "function" and
                    node["attributes"]["name"] == fn["attributes"]["name"] and
                    node["attributes"].get("module") == self.modules[file],
                    "E_SCOPE 공유 원문의 함수 선언을 모두 확인할 수 없습니다.")
        return [matches[file] for file in ordered]

    def changes(self, project, candidates):
        """A change to a physical source necessarily affects every use."""
        changes, shared = {}, {}
        for label, data in candidates.items():
            path = self.paths[label]
            if path in changes:
                continue
            group = self.groups[path]
            if len(group) > 1:
                require(not project.a.app_file,
                        "E_SCOPE 한 모듈만 바꿀 수 없습니다. --app-file 없이 공유 원문 전체를 확인하세요.")
                require(all(candidates.get(other) == data for other in group),
                        f"E_SCOPE 모듈마다 필요한 원문 변경이 다릅니다. {path}")
                shared[path] = [dict(file=f, module=self.modules[f], bindings=self.bindings[f]) for f in group]
            changes[path] = data
        if shared:
            self.info["sharedSources"] = shared
        return changes

    def package_alias(self, project):
        # The compiler rejects local modules shadowing an import during
        # inspect. Never widen a file-scoped or unqualified selection.
        alias = project.a.target.rpartition("::")[0]
        if alias in project.imports:
            require(not project.a.app_file, "E_SCOPE --app-file로 한정한 원문 밖의 패키지는 선택할 수 없습니다.")
            return alias

    def extract(self, project):
        a = project.a
        alias = self.package_alias(project)
        if alias:
            require(not project.input_list or alias in a.edit_library,
                    f"E_SCOPE 패키지 사본을 바꾸려면 --edit-library {alias} 옵션을 지정하세요.")
            link = project.imports[alias]
            file = project.libs[identity(link)]
            self.info = project.edit_function()
            invariant(project.saved == {file})
            # Two aliases can select different modules in the same file.
            module, _, name = self.info["function"].rpartition("::")
            require(module == link["module"] and a.target in (alias + "::" + name, alias + "::" + self.info["functionId"]),
                    "E_SCOPE 요청한 별명·함수와 분리한 패키지의 선언이 다릅니다.")
            self.info.update(packageFile=file, alias=alias, packageId=link["packageId"],
                             beforeRevision=link["revision"])
            return self.info
        rows, doc = self.document()
        doc = deepcopy(doc)
        fn = self.edit_target(a, rows, doc)
        require(not a.item.startswith("$") or a.item not in rows,
                "E_STALE 임시 문장 위치 대신 이름이나 고정 ID를 지정하세요.")
        self.lifts, self.added = [], {}
        changes = {}
        targets = self.instances(rows, fn)
        for target in targets:
            uid = target["id"]
            edit = SourceEdit(doc, index(doc)[uid], rows, self.labels)
            if self.view["effects"][uid]:
                require(len(targets) == 1, "E_EFFECT 여러 모듈의 외부 작용을 함께 옮길 수 없습니다.")
                project.task_checks = TaskChecks(project, uid)
                project.task_checks.observe_effects(project, uid, edit.nodes, self.view["effects"][uid])
            info = edit.extract(a.item, a.name, rows)
            site = info["site"]
            row = rows[site]
            invariant(row["file"] == edit.file)
            file = self.paths[edit.file]
            origins = None
            if edit.file in self.bindings:
                origins, ret = edit.lift_types(site)
                self.copied_types.update(origins)
                self.lifted_values[site] = ret
            edited, call, addition = edit.render(project.snapshots[file], site, rows, self.view["records"],
                                                 inherited_module=self.modules.get(edit.file), origins=origins)
            changes[edit.file] = edited
            helper = edit.nodes[site]["attributes"]["value"][1]
            self.added.update(dict.fromkeys(edit.new, edit.file))
            info.update(appFile=edit.file, line=row["line"], path=row["path"], addedIds=int(edit.pinned)*len(edit.new),
                        preservedIds=sum(not k.startswith("$") for k in rows), helperPath=edit.number)
            if project.input_list:
                info["sourcePath"] = file
            self.lifts.append((helper, info))
        self.expected = index(doc)
        self.info = self.lifts[0][1]
        if len(self.lifts) > 1:
            self.info["alsoChanged"] = [r for _, r in self.lifts[1:]]
        (file, edited), = self.changes(project, changes).items()
        (project.after / file).write_bytes(edited)
        project.generated[file] = sha256(edited).hexdigest()
        project.saved.add(file)
        if a.show:
            project.views[file] = dict(removed=[], source=call.decode() + "\n\n" + addition.decode())
        return self.info

    def verify(self, checked):
        # Reparse the real candidate with the original dependencies. No
        # comparison by result alone can detect a retargeted equal-value call.
        actual = {r["node"]["id"]: r for r in checked["statements"]}
        require(checked["records"] == self.view["records"] and len(actual) == len(checked["statements"]) and
                {k: r["node"] for k, r in actual.items()} == self.expected,
                "E_INVERSE 새 원문의 선언·참조·호출이 계획한 함수 분리와 다릅니다.")
        for r in self.view["statements"]:
            new = actual[r["node"]["id"]]
            require(all(r.get(field) == new.get(field) for field in ("file", "line", "path", "inferred")),
                    "E_SCOPE 기존 문장의 파일·위치·자료형이 달라졌습니다.")
        require(all(actual[k]["file"] == file for k, file in self.added.items()) and
                all(actual[uid]["path"] == info["helperPath"] for uid, info in self.lifts),
                "E_SCOPE 분리한 함수를 다른 파일이나 위치에서 찾았습니다.")
        require(checked["effects"] == self.view["effects"] | {uid: [] for uid, _ in self.lifts},
                "E_EFFECT 함수 분리 후 파일·동시 작업의 효과가 달라졌습니다.")
        # A failure in the lifted expression now names the helper's return.
        # Keep both coordinates, including the real pins when present.
        def position(row):
            data = {k: row[k] for k in ("file", "path", "line")}
            uid = row["node"]["id"]
            if not uid.startswith("$"):
                data["id"] = uid
            return data

        before = {r["node"]["id"]: r for r in self.view["statements"]}
        for helper, info in self.lifts:
            ret = self.expected[helper]["children"][-1]["id"]
            info["movedValue"] = dict(before=position(before[info["site"]]), after=position(actual[ret]))
