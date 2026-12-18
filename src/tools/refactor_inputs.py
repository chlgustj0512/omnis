"""Validate input changes against the request, immutable imports and executed sites."""
from hashlib import sha256
import json

from refactor_ops import children, descend, function, index, require, serialize
from refactor_scope import identity, parse_links
from refactor_task_files import inputs


def scope(condition):
    require(condition, "E_SCOPE 요청한 패키지·함수·입력 구성과 실제 변경 대상이 다릅니다.")


def internal_only(attrs, args):
    # Position-based invocation (including run-many) can use data and
    # file.source, but cannot manufacture a live ticket or receiving grant.
    if attrs.get("visibility") == "module":
        return True
    if "module" in attrs:
        return False
    for arg in args:
        t = arg["type"]
        if isinstance(t, str) and (t in ("file.reader", "file.receiver") or
                                  t.startswith(("channel.send_end<", "channel.receive_end<", "task<"))):
            return True
        if isinstance(t, list) and t[0] in ("task", "channel.receive_end", "channel.send_end"):
            return True
    return False


class InputChange:
    def __init__(self, project):
        # Resolve from the initial lock, independently of the editor's subject
        # selector. A module name, a function name or a return value is not a key.
        a = project.a
        self.file = project.app
        module, _, name = a.target.rpartition("::")
        self.locks = {k: parse_links(k, (project.base/k).read_bytes()) for k in project.locks}
        if project.lock:
            link = self.locks[project.lock].get(module)
            require(link, f"E_ALIAS 잠금에 {module} 별명이 없습니다.")
            self.file, module = project.libs[identity(link)], link["module"]
        doc, _ = project.read(self.file)
        self.pair = identity(doc)
        if project.lock:
            scope(self.pair == identity(link))
        entry = function(doc, name, module or None)
        self.uid = entry["id"]
        self.attrs = entry["attributes"]
        self.bundle = a.action == "bundle"
        self.helper = (a.name or self.attrs["name"]+"구현") if self.bundle else a.item
        self.record = a.item if self.bundle else None
        self.args = [n["attributes"] for n in children(index(doc), entry) if n["kind"] == "input"]
        self.direct = a.action == "reorder"
        self.inspect_launches = self.direct or getattr(a, "usage", False)
        self.layout = None
        if self.direct:
            require(internal_only(self.attrs, self.args),
                    "E_ENTRY 기존 입력 순서로 실행할 수 있는 함수입니다. signature로 기존 입구를 유지하세요.")
            self.original = doc
        self.fields = set(getattr(a, "fields", None) or [n["name"] for n in self.args]) if self.bundle else set()
        if not self.bundle:
            self.order = list(a.order or [n["name"] for n in self.args if n["name"] not in (a.drop or [])])
        self.effects = {}
        self.apps = {project.app: project.lock}
        for app, (lock, _) in project.consumers.items():
            if any(identity(row) == self.pair for row in self.locks[lock].values()):
                self.apps[app] = lock

    def check_order(self, edit, info):
        # Independently reconstruct exactly the allowed edge change, using
        # the immutable package and the requested names, not the edit's IDs.
        fn = index(self.original)[self.uid]
        ids = [row["id"] for row in fn["children"][:len(self.args)]]
        names = [a["name"] for a in self.args]
        scope(info["inputs"] == names and info["order"] == self.order)
        mapping = [names.index(n) for n in self.order]
        scope(info["inputIds"] == ids and info["orderedIds"] == [ids[k] for k in mapping])
        for i, slot in enumerate(mapping):
            fn["children"][i]["id"] = ids[slot]
        scope(not edit.new and edit.doc == self.original)
        self.seal = sha256(serialize(self.original)).hexdigest()
        self.layout = tuple(mapping)

    def unit(self, app):
        # finalize_lock assigns one unit per distinct sorted package ID.
        lock = self.apps[app]
        if not lock:
            return 0
        packages = sorted({r["packageId"] for r in self.locks[lock].values()})
        return 1 + packages.index(self.pair[0])

    def comparison(self, app):
        if self.inspect_launches and self.launches and app in self.apps:
            return self.unit(app), self.uid, self.layout, self.launches, self.checks.setdefault(app, [])

    def check_shape(self, edit, info):
        scope(edit.fn["id"] == self.uid == info["functionId"] and identity(edit.original) == self.pair)
        scope(edit.fn["attributes"] == self.attrs)
        info.update(packageId=self.pair[0], sourceRevision=self.pair[1], sourceFile=self.file)
        self.launches = set(info["launchSites"])
        # A pure child may have no effect sites. Reaching the caller's
        # start statement does not imply the runtime accepted that child.
        ordinary = (len(info["namedSites"]) if self.direct else
                    info["calls"] + len(info["forwardedSites"]) - len(info["launchSites"]))
        self.only_launches = bool(self.launches) and ordinary == 0
        self.checks = {}
        if self.inspect_launches and self.launches:
            info["bindingChecks"] = self.checks
        if self.direct:
            self.check_order(edit, info)
            return
        helper = edit.nodes[info["helperId"]]
        scope(helper["id"] in edit.new and helper["attributes"]["name"] == self.helper)
        scope(helper["attributes"].get("module") == self.attrs.get("module"))
        actual = [n["attributes"] for n in children(edit.nodes, helper) if n["kind"] == "input"]
        by_name = {n["name"]: n for n in self.args}
        if self.bundle:
            fields = [n for n in self.args if n["name"] in self.fields]
            position = self.args.index(fields[0])
            scope(position < len(actual))
            slot = actual[position]
            kind = slot["type"]
            scope(isinstance(kind, list) and len(kind) == 2 and kind[0] == "record" and kind[1] in edit.new)
            shape = kind[1]
            record = edit.nodes[shape]
            scope(record["attributes"]["name"] == self.record)
            scope([n["attributes"] for n in children(edit.nodes, record)] == fields)
            expected = [n for n in self.args if n["name"] not in self.fields]
            expected.insert(position, slot)
        else:
            expected = [by_name[n] for n in self.order]
        scope(actual == expected)
        self.seal = edit.input_digest
        if not self.bundle:
            info["canReorder"] = (not info["dropped"] and not edit.original["extensions"]
                                  and internal_only(self.attrs, self.args))

    def observe(self, project, path, uid, original):
        effects = project.effects(path, uid)
        if not effects:
            return
        for app in self.apps:
            require(app in project.tasks, f"E_EFFECT {app}의 동시 작업 실행 예시가 필요합니다.")
            if any(row["operation"].startswith("file.") for row in effects):
                require(all(inputs(project.a, args) for _, args in project.tasks[app]),
                        f"E_EFFECT {app}에 --task-file과 file:이름이 있는 작업 예시가 필요합니다.")
        require(all(row["operation"].startswith(("file.", "channel.", "task.")) for row in effects),
                "E_EFFECT 이 함수에 비교할 수 없는 외부 동작이 있습니다.")
        self.effects[uid] = effects, {n["id"] for n in descend(original, original[uid])}

    def written(self, project, candidate):
        scope(project.saved == {self.file} and sha256(candidate.read_bytes()).hexdigest() == self.seal)
        for uid, (effects, _) in self.effects.items():
            require(project.effects(candidate, uid) == effects,
                    "E_EFFECT 입력 변경 후 함수의 외부 동작이 달라졌습니다.")

    def verify(self, project, info):
        # Lock serialization can change. Only the selected revision may advance.
        if self.file.endswith(".ons"):
            scope(project.generated[self.file] == self.seal)
        if project.lock:
            package, revision = project.versions[self.file]
            scope(package == self.pair[0])
            for lock, links in self.locks.items():
                expected = {k: dict(r, revision=revision) if identity(r) == self.pair else r
                            for k, r in links.items()}
                scope(parse_links(lock, (project.after/lock).read_bytes()) == expected)
        if not self.effects:
            return
        # A denied launch, an idle app, and an identically named function in
        # another unit cannot supply evidence for this transformation.
        previous = {}
        for directory in (project.base, project.after):
            covered = set()
            for app in self.apps:
                unit = self.unit(app)
                observations = project.task_sites[directory][app]
                require(observations, f"E_COVERAGE {app}의 작업 기록이 없습니다.")
                for (quantum, limit), sites in observations.items():
                    reached = {uid for number, uid in sites if number == unit}
                    active = {key for key, (_, ids) in self.effects.items() if not ids.isdisjoint(reached)}
                    key = app, quantum, limit
                    if directory == project.base:
                        previous[key] = active
                    require(not self.only_launches or self.uid in reached,
                            f"E_COVERAGE {app}의 차례당 {quantum}명령 예시에서 자식 작업 시작이 접수되지 않았습니다.")
                    require(active and (self.uid not in self.effects or self.uid in active)
                            and previous.get(key) == active,
                            f"E_COVERAGE {app}의 차례당 {quantum}명령 예시에서 변경한 작업을 확인하지 못했습니다.")
                    covered.update(active)
            require(covered == self.effects.keys(), "E_COVERAGE 변경한 함수나 호출자의 작업 실행 예시가 더 필요합니다.")
        info["taskChecks"] = dict(apps=sorted(self.apps), functions=sorted(self.effects))
