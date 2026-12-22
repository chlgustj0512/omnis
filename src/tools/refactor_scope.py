"""Workspace boundaries and package discovery for the checked refactoring tool."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat

from refactor_ops import Refusal, index, require


def absolute(path):
    return Path(os.path.abspath(path))


def indirect(path):
    entry = path.lstat()
    return stat.S_ISLNK(entry.st_mode) or bool(getattr(entry, "st_file_attributes", 0)
                                               & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def identity(row):
    return row["packageId"], row["revision"]


def package_order(links):
    # finalize_lock numbers distinct packages from 1, with the app at 0.
    return sorted({identity(row) for row in links})


def library_exports(project):
    """Resolve public callees against the original checked lock, by declaration ID."""
    modules = {}
    for alias, link in project.imports.items():
        modules.setdefault(identity(link), {})[link["module"]] = alias
    for unit, pair in enumerate(package_order(project.imports.values()), 1):
        nodes = index(json.loads((project.base/project.libs[pair]).read_bytes()))
        for uid, node in nodes.items():
            a = node["attributes"]
            alias = modules[pair].get(a.get("module"))
            if alias and node["kind"] == "function" and a["visibility"] == "public":
                yield uid, unit, nodes, alias + "::" + a["name"]


def parse_links(name, raw):
    try:
        doc = json.loads(raw)
        rows = doc["imports"]
        require(doc["formatVersion"] == 1 and isinstance(rows, list) and rows, "E_LOCK")
        for r in rows:
            require(set(r) == {"alias", "module", "packageId", "revision"} and
                    all(isinstance(v, str) and v for v in r.values()) and
                    len(r["revision"]) == 64 and all(ch in "0123456789abcdef" for ch in r["revision"]),
                    "E_LOCK")
        links = {r["alias"]: r for r in rows}
        pairs = {identity(r) for r in rows}
        require(len(links) == len(rows) and len(dict(pairs)) == len(pairs), "E_LOCK")
        return links
    except (KeyError, ValueError, TypeError, RecursionError):
        raise Refusal(f"E_SCAN {name} 잠금 파일의 형식을 확인하세요.") from None


def affected(links, args):
    # Follow logical ownership through every planned move. A read-only library
    # shared with the primary app does not make an unrelated app a consumer.
    owners = {alias: identity(r) for alias, r in links.items()}
    touched = set()
    for step in [[args.action, args.target, args.item], *args.then]:
        op, target = step[:2]
        name = target if op == "move" else target.rpartition("::")[0]
        require(name in owners, f"E_ALIAS 잠금에 {name} 별명이 없습니다.")
        touched.add(owners[name])
        if op == "move":
            item = step[2]
            require(item in owners, f"E_ALIAS 잠금에 {item} 별명이 없습니다.")
            owners[name] = owners[item]
            touched.add(owners[item])
    return touched


def kept_apps(args, workspace):
    paths = getattr(args, "keep_app", [])
    names = {workspace.app_key(path) for path in paths}
    require(len(names) == len(paths), "E_KEEP 같은 앱을 두 번 지정했습니다.")
    return names


def kept_locks(apps, consumers, primary):
    missing = apps - consumers.keys()
    require(not missing, "E_KEEP 유지할 추가 앱을 연결 대상에서 찾지 못했습니다. " + ", ".join(sorted(missing)))
    locks = {consumers[app][0] for app in apps}
    require(primary not in locks, "E_KEEP 기준 앱과 잠금을 공유합니다. 먼저 잠금을 분리하세요.")
    for app, (name, _) in consumers.items():
        require(name not in locks or app in apps,
                f"E_KEEP {name}을 함께 쓰는 {app}도 유지하거나 먼저 잠금을 분리하세요.")
    return locks


def app_bindings(project, directory):
    """Report actual lock bindings, including packages present in more than one revision."""
    catalog = project.libs if directory == project.base else project.updated
    locks = {project.app: project.lock, **project.case_locks}
    result = {}
    for app, lock in locks.items():
        if lock is None:
            package, revision = identity(json.loads((directory / app).read_bytes()))
            result[app] = dict(standalone=True, packageId=package, revision=revision)
            continue
        links = parse_links(lock, (directory / lock).read_bytes())
        result[app] = dict(lock=lock, keep=app in project.kept,
                           imports=[dict(row, file=catalog[identity(row)]) for row in links.values()])
        if app in project.linked_apps:
            result[app]["sources"] = project.linked_apps[app].files
    return result


def preserve_versions(project):
    """Retain one byte-exact copy for all kept locks that still need the old revision."""
    serial = 0
    for lock in sorted(project.kept_locks):
        raw = (project.base / lock).read_bytes()
        (project.after / lock).write_bytes(raw)
        for row in parse_links(lock, raw).values():
            pair = identity(row)
            if pair in project.updated:
                continue
            origin = project.libs[pair]
            data = (project.base / origin).read_bytes()
            # A prior retained copy may itself be the next edit target. Names
            # are only paths; a package is selected by ID and revision.
            while True:
                serial += 1
                name = f"omnis-kept-{serial}.ons"
                dest = project.after / name
                if not dest.exists() and not (project.scope.root / name).exists():
                    break
            with dest.open("xb") as handle:
                handle.write(data)
            project.generated[name] = project.checked[origin]
            project.versions[name] = pair
            project.updated[pair] = name


def verify_kept(project, files):
    """Check the request independently of lock generation, even when both versions agree."""
    apps = kept_apps(project.a, project.scope)
    require(apps == project.kept and kept_locks(apps, project.consumers, project.lock) == project.kept_locks,
            "E_SCOPE 유지할 앱이나 잠금 선택이 달라졌습니다.")
    for key in apps | project.kept_locks:
        require(files.get(key) == project.checked[key], f"E_SCOPE 유지할 파일이 달라졌습니다. {key}")
    for lock in sorted(project.kept_locks):
        for row in parse_links(lock, (project.base / lock).read_bytes()).values():
            pair = identity(row)
            require(files.get(project.updated[pair]) == project.checked[project.libs[pair]],
                    f"E_SCOPE 유지할 패키지가 달라졌습니다. {lock} · {row['alias']}")
    for app in sorted(apps):
        require(project.kept_images[project.base][app] == project.kept_images[project.after][app],
                f"E_SCOPE 유지할 앱의 실행 파일이 달라졌습니다. {app}")
        if project.virt[project.base]:
            require(project.virt[project.base][app] == project.virt[project.after][app],
                    f"E_SCOPE 유지할 앱의 가상 기기 파일이 달라졌습니다. {app}")


class Workspace:
    def __init__(self, folder, temporary):
        self.root = absolute(folder)
        self.temporary = absolute(temporary)
        require(self.root.is_dir() and not indirect(self.root), "E_ROOT 실제 작업 폴더를 지정하세요.")

    def key(self, path):
        path = absolute(path)
        require(path.is_relative_to(self.root) and path != self.root,
                f"E_ROOT 작업 폴더 밖의 파일입니다. {path.name}")
        rel = path.relative_to(self.root)
        here = self.root
        for part in rel.parts:
            here /= part
            require(part not in (".", "..") and ":" not in part and part.lower() != ".git"
                    and not part.endswith((" ", ".")) and not indirect(here),
                    f"E_LINK 작업 폴더의 직접 경로만 사용하세요. {rel}")
        require(path.is_file() and not path.is_relative_to(self.temporary),
                f"E_PATH 일반 파일을 지정하세요. {rel}")
        return rel.as_posix()

    def option(self, text, suffix):
        path = Path(text)
        require(not path.anchor and ".." not in path.parts and path.suffix == suffix and
                all(":" not in part for part in path.parts),
                f"E_PATH 작업 폴더 기준 {suffix} 상대 경로를 지정하세요. {text}")
        return path.as_posix()

    def app_key(self, text):
        # A group is named by its lock. Different apps may share their first
        # source or even the entire ordered set of source files.
        return self.option(text, ".lock" if Path(text).suffix == ".lock" else ".omni")

    def source_groups(self, specs):
        groups = {}
        for spec in specs:
            require(len(spec) >= 3, "E_PAIR --app-sources에는 잠금과 원문 두 개 이상이 필요합니다. 한 파일은 --pair를 쓰세요.")
            name = self.option(spec[0], ".lock")
            files = [self.option(f, ".omni") for f in spec[1:]]
            require(name not in groups, f"E_PAIR 추가 앱의 잠금이 중복됐습니다. {name}")
            require(len({Path(f) for f in files}) == len(files), f"E_PAIR 한 앱에 같은 원문이 두 번 있습니다. {name}")
            groups[name] = files
        return groups

    def inventory(self):
        # Never recurse through directory links and never take paths from a lock.
        # Include package bytes in the review fingerprint, even for duplicates.
        locks, packages = {}, {}
        todo = [self.root]
        while todo:
            folder = todo.pop()
            for p in sorted(folder.iterdir()):
                if p.name.lower() == ".git" or p == self.temporary:
                    continue
                require(not indirect(p), f"E_LINK 연결 경로는 조사할 수 없습니다. {p.relative_to(self.root)}")
                if p.is_dir():
                    todo.append(p)
                    continue
                ext = p.suffix.lower()
                if ext not in (".lock", ".ons"):
                    continue
                name = self.key(p)
                require(p.stat().st_size <= (1024**2 if ext == ".lock" else 8*1024**2),
                        f"E_SCAN {name} 크기가 지원 범위를 넘습니다.")
                raw = p.read_bytes()
                if ext == ".lock":
                    locks[name] = raw
                else:
                    packages[name] = sha256(raw).hexdigest()
        return locks, packages


def bind_cases(args, resolve, main, consumers, specialized):
    """Every linked consumer, plus only the explicitly selected package runs."""
    chosen = {}
    for spec in getattr(args, "app_case", []):
        require(len(spec) >= 2, "E_CASE 앱 경로와 실행할 함수 이름을 지정하세요.")
        name = resolve(spec[0])
        require(name not in specialized, f"E_CASE {name}에 일반 예시와 파일·작업 예시를 함께 지정할 수 없습니다.")
        chosen.setdefault(name, []).append(spec[1:])
    probes = {app: [["주함수"]] for app in consumers}
    probes.update(chosen)
    probes.update((app, []) for app in specialized if app != main)
    return probes


def manifest(folder):
    result = {}
    todo = [folder]
    while todo:
        for p in todo.pop().iterdir():
            require(not indirect(p), "E_LINK 사본 안에 연결 경로가 있습니다.")
            if p.is_dir():
                todo.append(p)
            else:
                result[p.relative_to(folder).as_posix()] = sha256(p.read_bytes()).hexdigest()
    return result
