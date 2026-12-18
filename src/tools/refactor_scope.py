"""Workspace boundaries and package discovery for the checked refactoring tool."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat

from refactor_ops import Refusal, require


def absolute(path):
    return Path(os.path.abspath(path))


def indirect(path):
    entry = path.lstat()
    return stat.S_ISLNK(entry.st_mode) or bool(getattr(entry, "st_file_attributes", 0)
                                               & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def identity(row):
    return row["packageId"], row["revision"]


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


def bind_cases(args, workspace, consumers, specialized=()):
    chosen = {}
    for spec in getattr(args, "app_case", []):
        require(len(spec) >= 2, "E_CASE 앱 경로와 실행할 함수 이름을 지정하세요.")
        name = workspace.option(spec[0], ".omni") if workspace else spec[0]
        require(name in consumers, f"E_CASE 검사 대상에 없는 앱입니다. {name}")
        require(name not in specialized, f"E_CASE {name}에 일반 예시와 파일·작업 예시를 함께 지정할 수 없습니다.")
        chosen.setdefault(name, []).append(spec[1:])
    return {app: [] if app in specialized else chosen.get(app, [["주함수"]]) for app in consumers}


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
