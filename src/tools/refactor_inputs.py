"""Validate input changes against the request, immutable imports and executed sites."""
from hashlib import sha256
import json

from refactor_ops import Refusal, children, descend, function, index, require, serialize
from refactor_scope import identity, parse_links
from refactor_task_files import inputs


def scope(condition):
    require(condition, "E_SCOPE 요청한 패키지·함수·입력 구성과 실제 변경 대상이 다릅니다.")


def entry_policy(project, path, doc, entry, params=None):
    # Use the standalone package, even for a library. An alias in a particular
    # app cannot tell us who else may start this package by position.
    row = json.loads(project.run("entry-contract", path, "--id", entry["id"], "--json"))
    if params is None:
        params = [n for n in children(index(doc), entry) if n["kind"] == "input"]
    scope(identity(row) == identity(doc))
    return checked_entry(row, entry, params)


def checked_entry(row, entry, params):
    def stable(node):
        return None if node["id"].startswith("$") else node["id"]

    attrs = entry["attributes"]
    scope(row["format"] == "omnis-entry-contract/1")
    scope(row["unit"] == 0 and row.get("functionId") == stable(entry) and row["name"] == attrs["name"])
    scope(row.get("module") == attrs.get("module") and row.get("visibility") == attrs.get("visibility"))
    scope(len(row["inputs"]) == len(params))
    for i, (slot, param) in enumerate(zip(row["inputs"], params)):
        scope(slot["slot"] == i and slot.get("id") == stable(param) and slot["name"] == param["attributes"]["name"])
        scope(slot["mode"] in ("runtime", "read-file", "argument"))
    scope(type(row["protectPosition"]) is bool and type(row["accessAllowed"]) is bool)
    scope(type(row["requiresLiveInput"]) is bool)
    status = row["status"]
    scope(status in ("positional", "module-only", "runtime-required"))
    scope((status == "module-only") == (not row["accessAllowed"]))
    if row["accessAllowed"]:
        scope((status == "runtime-required") == any(p["mode"] == "runtime" for p in row["inputs"]))
    require("deviceBindings" in row, "E_ENTRY_POLICY 기기 입력 순서를 확인할 수 있는 컴파일러가 필요합니다.")
    bindings = row["deviceBindings"]
    scope(isinstance(bindings, list))
    for binding in bindings:
        scope(isinstance(binding["mode"], str) and isinstance(binding["providers"], list))
        scope(len(binding["providers"]) == len(params))
    scope(not bindings or (row["accessAllowed"] and row["protectPosition"]))
    if not row["protectPosition"]:
        scope(status == "module-only" or (status == "runtime-required" and row["requiresLiveInput"]
                                          and "module" not in attrs))
    return {"status": status, "protectPosition": row["protectPosition"], "requiresLiveInput": row["requiresLiveInput"],
            "modes": [slot["mode"] for slot in row["inputs"]], "deviceBindings": bindings}


def check_device(project, path, uid, attrs, binding, phase):
    # An app's test entry can run correctly with a broken device entry.
    # Pin this separate check to the actual standalone declaration.
    mode = binding["mode"]
    name = (attrs["module"] + "::" if "module" in attrs else "") + attrs["name"]
    try:
        result = json.loads(project.run("check-target", path, "--rv64-virt", mode, name, "--json"))
    except Refusal as err:
        raise Refusal(f"E_VIRT_BUILD {phase} {mode} {name} 기기 입력 확인 중단. {err}") from None
    scope(result["format"] == "omnis-check-target/1" and result["target"] == "rv64-virt")
    scope(result["buildable"] is True and result["executed"] is False and result["published"] is False)
    scope(len(result["deviceEntries"]) == 1)
    entry = result["deviceEntries"][0]
    scope(entry["functionId"] == uid and entry["slot"] == 1 and entry["binding"] == binding)
    scope(entry["name"] == attrs["name"] and entry.get("module") == attrs.get("module"))
    return {"sha256": result["sha256"], "bytes": result["bytes"]}


def check_permutation(doc, uid, names, order, edit, info):
    # Reconstruct the only allowed edge changes from the original declaration.
    fn = index(doc)[uid]
    ids = [row["id"] for row in fn["children"][:len(names)]]
    scope(info["inputs"] == names and info["order"] == order)
    mapping = [names.index(n) for n in order]
    scope(info["inputIds"] == ids and info["orderedIds"] == [ids[k] for k in mapping])
    for i, slot in enumerate(mapping):
        fn["children"][i]["id"] = ids[slot]
    scope(not edit.new and edit.doc == doc)
    return tuple(mapping)


def protect_entry(policy):
    devices = ", ".join(b["mode"] for b in policy["deviceBindings"])
    detail = f" ({devices})" if devices else ""
    require(not policy["protectPosition"],
            f"E_ENTRY 외부 호출{detail}을 위해 입력 순서를 보호합니다. signature로 기존 입구를 유지하세요.")


class TaskChecks:
    """Check effect coverage and actual input bindings for one declaration."""
    def __init__(self, project, uid):
        self.uid = uid
        self.direct = project.a.action == "reorder"
        self.inspect_launches = self.direct or getattr(project.a, "usage", False)
        self.layout = None
        self.launches = set()
        self.only_launches = False
        self.effects = {}
        self.apps = {project.app: project.lock}

    def unit(self, app):
        # The application itself, even when it imports libraries.
        return 0

    def comparison(self, app):
        if self.inspect_launches and self.launches and app in self.apps:
            return self.unit(app), self.uid, self.layout, self.launches, self.checks.setdefault(app, [])

    def bind(self, info):
        self.launches = set(info["launchSites"])
        # A pure child may have no effect sites. Reaching the caller's
        # start statement does not imply the runtime accepted that child.
        ordinary = (len(info["namedSites"]) if self.direct else
                    info["calls"] + len(info["forwardedSites"]) - len(info["launchSites"]))
        self.only_launches = bool(self.launches) and ordinary == 0
        self.checks = {}
        if self.inspect_launches and self.launches:
            info["bindingChecks"] = self.checks

    def observe_effects(self, project, uid, original, effects):
        if not effects:
            return
        for app in self.apps:
            require(app in project.tasks, f"E_EFFECT {app}의 동시 작업 실행 예시가 필요합니다.")
            if any(row["operation"].startswith("file.") for row in effects):
                require(all(inputs(project.a, args) for _, args in project.tasks[app]),
                        f"E_EFFECT {app}에 --task-file과 file:이름이 있는 작업 예시가 필요합니다.")
        require(all(row["operation"].startswith(("file.", "channel.", "task.")) for row in effects),
                "E_EFFECT 이 함수에 비교할 수 없는 외부 동작이 있습니다.")
        ids = {n["id"] for n in descend(original, original[uid])}
        if project.linked_app:
            # A previous signature step may have moved this body.
            labels = project.linked_app.origins.labels
            ids = {labels[k] for k in ids}
        self.effects[uid] = effects, ids

    def verify(self, project, info):
        if not self.effects:
            return
        # A denied launch, an idle app, and an identically named function in
        # another unit cannot supply evidence for this transformation.
        previous = {}
        for directory in (project.base, project.after):
            covered = {}
            for app in self.apps:
                unit = self.unit(app)
                observations = project.task_sites[directory][app]
                require(observations, f"E_COVERAGE {app}의 작업 기록이 없습니다.")
                for (quantum, limit, run_limit), sites in observations.items():
                    reached = {uid for number, uid in sites if number == unit}
                    active = {key for key, (_, ids) in self.effects.items() if not ids.isdisjoint(reached)}
                    key = app, quantum, limit, run_limit
                    if directory == project.base:
                        previous[key] = active
                    require(not self.only_launches or self.uid in reached,
                            f"E_COVERAGE {app}의 차례당 {quantum}명령 예시에서 자식 작업 시작이 접수되지 않았습니다.")
                    require(active and (self.uid not in self.effects or self.uid in active)
                            and previous.get(key) == active,
                            f"E_COVERAGE {app}의 차례당 {quantum}명령 예시에서 변경한 작업을 확인하지 못했습니다.")
                    covered.setdefault(run_limit, set()).update(active)
            require(covered and all(sites == self.effects.keys() for sites in covered.values()),
                    "E_COVERAGE 변경한 함수나 호출자의 작업 실행 예시가 더 필요합니다.")
        info["taskChecks"] = dict(apps=sorted(self.apps), functions=sorted(self.effects))


class InputChange(TaskChecks):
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
        doc, path = project.read(self.file)
        self.pair = identity(doc)
        if project.lock:
            scope(self.pair == identity(link))
        entry = function(doc, name, module or None)
        super().__init__(project, entry["id"])
        self.attrs = entry["attributes"]
        self.bundle = a.action == "bundle"
        self.helper = (a.name or self.attrs["name"]+"구현") if self.bundle else a.item
        self.record = a.item if self.bundle else None
        params = [n for n in children(index(doc), entry) if n["kind"] == "input"]
        self.args = [n["attributes"] for n in params]
        self.source = path
        self.require_virt = getattr(a, "require_virt", False)
        self.policy = (entry_policy(project, path, doc, entry, params)
                       if not self.bundle or self.require_virt else None)
        if self.direct:
            protect_entry(self.policy)
            self.original = doc
        self.fields = set(getattr(a, "fields", None) or [n["name"] for n in self.args]) if self.bundle else set()
        if not self.bundle:
            self.order = list(a.order or [n["name"] for n in self.args if n["name"] not in (a.drop or [])])
        self.forward = None
        self.apps.update(project.dependents(self.file))

    def check_order(self, edit, info):
        # Independently reconstruct exactly the allowed edge change, using
        # the immutable package and the requested names, not the edit's IDs.
        names = [a["name"] for a in self.args]
        self.layout = check_permutation(self.original, self.uid, names, self.order, edit, info)
        self.seal = sha256(serialize(self.original)).hexdigest()

    def unit(self, app):
        # finalize_lock assigns one unit per distinct sorted package ID.
        lock = self.apps[app]
        if not lock:
            return 0
        packages = sorted({r["packageId"] for r in self.locks[lock].values()})
        return 1 + packages.index(self.pair[0])

    def check_shape(self, edit, info):
        scope(edit.fn["id"] == self.uid == info["functionId"] and identity(edit.original) == self.pair)
        scope(edit.fn["attributes"] == self.attrs)
        info.update(packageId=self.pair[0], sourceRevision=self.pair[1], sourceFile=self.file)
        if self.policy:
            info["entryContract"] = self.policy
        self.bind(info)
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
        wrapper = edit.fn["children"][-1]["id"]
        self.forward = tuple(self.pair[0] + "/" + uid for uid in (wrapper, helper["id"], self.uid))
        if not self.bundle:
            info["canReorder"] = (not info["dropped"] and not edit.original["extensions"]
                                  and not self.policy["protectPosition"])

    def observe(self, project, path, uid, original):
        self.observe_effects(project, uid, original, project.effects(path, uid))

    def written(self, project, candidate):
        self.device_checks = []
        scope(project.saved == {self.file} and sha256(candidate.read_bytes()).hexdigest() == self.seal)
        if self.require_virt:
            for binding in self.policy["deviceBindings"]:
                if binding["mode"] not in ("--uart-in", "--uart-out", "--uart-io", "--file-in", "--disk-in"):
                    continue
                before = check_device(project, self.source, self.uid, self.attrs, binding, "변경 전")
                after = check_device(project, candidate, self.uid, self.attrs, binding, "변경 후")
                self.device_checks.append(dict(binding=binding, before=before, after=after, guestExecuted=False))
        for uid, (effects, _) in self.effects.items():
            require(project.effects(candidate, uid) == effects,
                    "E_EFFECT 입력 변경 후 함수의 외부 동작이 달라졌습니다.")

    def verify(self, project, info):
        if self.device_checks:
            info["deviceChecks"] = self.device_checks
        # Lock serialization can change. Only the selected revision may advance.
        if self.file.endswith(".ons"):
            scope(project.generated[self.file] == self.seal)
        if project.lock:
            package, revision = project.versions[self.file]
            scope(package == self.pair[0])
            for lock, links in self.locks.items():
                expected = {k: dict(r, revision=revision) if lock not in project.kept_locks and identity(r) == self.pair else r
                            for k, r in links.items()}
                scope(parse_links(lock, (project.after/lock).read_bytes()) == expected)
        super().verify(project, info)
