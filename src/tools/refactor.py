"""One checked refactoring, one new directory. No writes to the project."""
import argparse
from copy import copy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unicodedata import normalize

from refactor_ops import (Edit, Refusal, descend, encode, function, has_effect_primitive,
                          index, invariant, label, move_module, require, serialize)

ROOT = Path(__file__).resolve().parents[2]


def digest(data):
    return sha256(data).hexdigest()


def cli():
    p = argparse.ArgumentParser(description="원본과 사본을 함께 실행하고 구조 변경을 검토합니다.",
                                allow_abbrev=False)
    p.add_argument("source", type=Path, help="단독 원문·패키지 또는 연결 앱")
    p.add_argument("action", choices=["extract", "bundle", "move"])
    p.add_argument("target", help="함수, 소속::함수 또는 옮길 모듈의 별명")
    p.add_argument("item", help="분리할 값 이름 또는 반환, 새 묶음 이름, 이동 목적지 별명")
    p.add_argument("name", nargs="?", help="분리할 새 함수 이름 또는 묶음 입력을 받을 내부 함수 이름")
    p.add_argument("--lock", type=Path, help="앱의 잠금 파일")
    p.add_argument("--siblings", action="store_true", help="잠금 폴더에서 같은 판본을 쓰는 다른 앱까지 함께 검증")
    p.add_argument("--library", type=Path, action="append", default=[], help="연결 패키지마다 반복")
    p.add_argument("--case", dest="cases", action="append", nargs="+", metavar="함수와인자",
                   help="유지할 실행 예시마다 반복. 기본은 주함수")
    p.add_argument("--then", action="append", nargs="+", default=[], metavar="추가변경",
                   help="같은 검사를 거쳐 다음 변경까지 한 사본으로 묶습니다.")
    p.add_argument("--expect", help="앞서 확인한 원본·요청 지문")
    p.add_argument("--out", type=Path, help="검사 후 만들 새 폴더. 생략하면 미리보기")
    p.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    p.add_argument("--show", action="store_true", help="바뀐 선언을 한글 간결형으로 보기")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.siblings and not a.lock:
        a.lock = a.source.with_suffix(".lock")
        if not a.lock.is_file() or a.lock.is_symlink():
            p.error("같은 이름의 잠금 파일이 없습니다. --lock으로 지정하세요.")
    for step in [[a.action, a.target, a.item] + ([a.name] if a.name else []), *a.then]:
        if len(step) not in {"extract": (4,), "bundle": (3, 4), "move": (3,) if a.lock else ()}.get(step[0], ()):
            p.error("extract 함수 값 새함수 | bundle 함수 묶음 [내부함수] | move 출발별명 도착별명 --lock 잠금")
    if a.library and not a.lock:
        p.error("--library에는 --lock이 필요합니다.")
    a.cases = a.cases or [["주함수"]]
    a.target, a.item = normalize("NFC", a.target), normalize("NFC", a.item)
    if a.name:
        a.name = normalize("NFC", a.name)
    a.then = [[normalize("NFC", arg) for arg in step] for step in a.then]
    return a


class Project:
    def __init__(self, a, work, prior=None):
        self.a = a
        self.exe = a.exe.absolute()
        self.work = work
        self.base = work/"before"
        self.after = work/"candidate"
        self.base.mkdir()
        self.after.mkdir()
        self.app = a.source.name
        self.snapshots = {}
        self.libs = {}
        self.imports = {}
        self.lock = None
        self.consumers = {}
        self.inventory_bytes = None
        self.skipped = {}
        self.saved = set()
        self.views = {}
        self.commands = 0
        self.snapshot(a.source)
        require(a.source.suffix in (".omni", ".ons"), "E_INPUT 원문 또는 패키지를 지정하세요.")
        if a.lock:
            require(a.source.suffix == ".omni", "E_APP 연결 앱은 원문이어야 합니다.")
            self.lock = a.lock.name
            self.snapshot(a.lock)
            # Use only explicit paths, or exact ID + revision matches in the lock directory.
            # A lock never supplies a path.
            lock = json.loads((self.base/self.lock).read_bytes())
            self.imports = {r["alias"]: r for r in lock["imports"]}
            wanted = {(r["packageId"], r["revision"]) for r in lock["imports"]}
            if prior:
                for app, (name, _) in prior.consumers.items():
                    self.snapshot(prior.after/app)
                    self.snapshot(prior.after/name)
                    links = json.loads((self.base/name).read_bytes())["imports"]
                    self.consumers[app] = (name, {r["alias"]: r for r in links})
                    wanted.update((r["packageId"], r["revision"]) for r in links)
            elif getattr(a, "siblings", False):
                self.find_consumers(wanted)
            for path in a.library or sorted(a.lock.parent.glob("*.ons")):
                if not a.library and (not path.is_file() or path.is_symlink() or path.stat().st_size > 8*1024**2):
                    continue
                require(path.suffix == ".ons", "E_LIBRARY 연결 패키지는 .ons 파일이어야 합니다.")
                raw = path.read_bytes()
                try:
                    doc = json.loads(raw)
                    pair = doc["packageId"], doc["revision"]
                    if not a.library and pair not in wanted:
                        continue
                except (ValueError, TypeError, KeyError, RecursionError):
                    if not a.library:
                        continue
                    raise Refusal("E_PACKAGE 패키지 내용을 확인하세요.") from None
                require(pair[0] not in self.libs, "E_LIBRARY 중복된 패키지입니다. --library로 구별하세요.")
                self.snapshot(path, raw)
                self.libs[pair[0]] = path.name
            # A move can leave the first package unused in the next step.
            expected = prior.libs.keys() if prior else {k for k, _ in wanted}
            require(self.libs and expected == self.libs.keys(),
                    "E_LIBRARY 잠금과 일치하는 .ons 파일을 --library로 지정하세요.")
        self.checked = {p.name: digest(b) for p, b in self.snapshots.items()}
        tools = (self.exe, Path(__file__), Path(__file__).with_name("refactor_ops.py"))
        self.tools = {p: digest(p.read_bytes()) for p in tools}
        scan = {k: digest(v) for k, v in self.inventory_bytes.items()} if self.inventory_bytes is not None else None
        self.basis = digest(encode([self.app, self.lock, self.checked, list(self.tools.values()), scan,
                                    a.action, a.target, a.item, a.name, a.then, a.cases]))
        require(a.expect is None or a.expect == self.basis, "E_STALE 원본·요청·도구가 달라졌습니다. 다시 검토하세요.")

    def inventory(self):
        # Read only immediate, non-link neighbours. Never open a path supplied by JSON.
        folder = self.a.lock.parent
        result = {}
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() != ".lock" or path.absolute() == self.a.lock.absolute():
                continue
            require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 1024**2,
                    f"E_SCAN {path.name} 잠금 파일을 확인할 수 없습니다.")
            result[path.name] = path.read_bytes()
        return result

    def find_consumers(self, wanted):
        # Fix the cohort once, before any movement or revision change.
        self.inventory_bytes = self.inventory()
        primary = dict(wanted)
        for name, raw in self.inventory_bytes.items():
            path = self.a.lock.parent/name
            try:
                doc = json.loads(raw)
                rows = doc["imports"]
                require(doc["formatVersion"] == 1 and isinstance(rows, list) and rows,
                        "E_LOCK")
                for r in rows:
                    require(set(r) == {"alias", "module", "packageId", "revision"} and
                            all(isinstance(v, str) and v for v in r.values()) and
                            len(r["revision"]) == 64 and all(ch in "0123456789abcdef" for ch in r["revision"]),
                            "E_LOCK")
                links = {r["alias"]: r for r in rows}
                pairs = {(r["packageId"], r["revision"]) for r in rows}
                require(len(links) == len(rows) and len(dict(pairs)) == len(pairs), "E_LOCK")
            except (KeyError, ValueError, TypeError, RecursionError):
                raise Refusal(f"E_SCAN {name} 잠금 파일의 형식을 확인하세요.") from None
            common = {(k, v) for k, v in pairs if k in primary}
            if not common:
                self.skipped[name] = "unrelated"
                continue
            if common.isdisjoint(primary.items()):
                self.skipped[name] = "differentRevision"
                continue
            combined = wanted | pairs
            require(len(dict(combined)) == len(combined),
                    f"E_MIXED {name} 파일이 같은 패키지의 다른 판본도 요구합니다.")
            app = path.with_suffix(".omni")
            require(not app.is_symlink() and app.is_file(),
                    f"E_CONSUMER {name}에 대응하는 {app.name} 원문이 필요합니다.")
            self.snapshot(path, raw)
            self.snapshot(app)
            self.consumers[app.name] = (name, links)
            wanted.update(pairs)

    def check_consumers(self, directory, phase):
        results = {}
        for i, (app, (lock, _)) in enumerate(self.consumers.items()):
            try:
                results[app] = self.run_cases(directory, self.work/f"{phase}-{i}.obc", app, lock, [["주함수"]])
            except Refusal as exc:
                raise Refusal(f"E_CONSUMER {app} 검사 중단 · {exc}") from None
        return results

    def relock(self, name, links):
        args = []
        for alias, link in links.items():
            args.extend([self.after/self.libs[link["packageId"]], link["module"], alias])
        self.run("lock", self.after/name, *args)
        actual = json.loads((self.after/name).read_bytes())["imports"]
        invariant({r["alias"]: (r["module"], r["packageId"]) for r in actual} ==
                  {a: (r["module"], r["packageId"]) for a, r in links.items()})

    def snapshot(self, path, raw=None):
        path = path.absolute()
        require(not (self.base/path.name).exists(), "E_PATH 같은 파일 이름을 두 번 사용할 수 없습니다.")
        data = raw if raw is not None else path.read_bytes()
        self.snapshots[path] = data
        (self.base/path.name).write_bytes(data)

    def run(self, *args):
        self.commands += 1
        cmd = [str(self.exe), *map(str, args)]
        proc = subprocess.run(cmd, capture_output=True, timeout=90)
        if proc.returncode or proc.stderr:
            error = proc.stderr.decode("utf8", errors="replace").strip()
            if "E_BATCH_EFFECT" in error:
                raise Refusal("E_EFFECT 파일·동시 작업이 포함된 프로그램은 일괄 비교할 수 없습니다.")
            raise Refusal(f"E_CHECK {args[0]} 검사 중단\n{error}")
        return proc.stdout

    def execute(self, directory, image):
        return self.run_cases(directory, image, self.app, self.lock, self.a.cases)

    def run_cases(self, directory, image, app, lock, cases):
        args = []
        if lock:
            args += ["--lock", directory/lock]
            links = json.loads((directory/lock).read_bytes())["imports"]
            for uid in dict.fromkeys(r["packageId"] for r in links):
                args += ["--library", directory/self.libs[uid]]
        self.run("build", directory/app, image, *args)
        args = []
        for name, *values in cases:
            args += ["--case", name]
            for val in values:
                args += ["--arg", val]
        data = json.loads(self.run("run-many", image, "--expect", digest(image.read_bytes()), *args))
        invariant([[r["entry"], *r["args"]] for r in data["results"]] == cases)
        return data["results"]

    def alias(self, name):
        require(name in self.imports, f"E_ALIAS 잠금에 {name} 별명이 없습니다.")
        return self.imports[name]

    def read(self, file):
        path = self.base/file
        if path.suffix == ".omni":
            path = self.work/"base.ons"
            self.run("pack", path, self.base/file)
        raw = path.read_bytes()
        doc = json.loads(raw)
        # Confirm byte-for-byte compatibility with this compiler's canonical serializer.
        require(serialize(doc) == raw, "E_FORMAT 이 도구가 손실 없이 보존할 수 없는 형식입니다.")
        return doc, path

    def write(self, file, doc):
        path = self.after/file
        raw = serialize(doc)
        package = self.work/"new.ons" if path.suffix == ".omni" else path
        package.write_bytes(raw)
        # The native reader must accept and reproduce the complete new tree, including IDs.
        source = path if package != path else self.work/f"check-{len(self.saved)}.omni"
        self.run("unpack", package, source, "--lang", "ko", "--compact")
        again = self.work/f"round-{len(self.saved)}.ons"
        self.run("pack", again, source)
        require(again.read_bytes() == raw, "E_ROUNDTRIP 새 패키지가 다시 저장할 때 달라집니다.")
        if self.a.show:
            old_path = self.base/file if file.endswith(".ons") else self.work/"base.ons"
            old = json.loads(old_path.read_bytes())
            self.views[file] = self.changed_view(old, doc, package)
        self.saved.add(file)
        return package

    def changed_view(self, old, doc, package):
        # Root positions are only for rendering. Compare declarations by persistent ID.
        prior, nodes = index(old), index(doc)
        removed = [prior[k]["attributes"]["name"] for k in old["roots"] if k not in nodes]
        positions = {str(i) for i, k in enumerate(doc["roots"], 1)
                     if any(prior.get(n["id"]) != n for n in descend(nodes, nodes[k]))}
        output = self.run("show", package, "--lang", "ko", "--compact").decode("utf8")
        lines = [line for line in output.splitlines()
                 if line.partition(" ")[0].partition("-")[0] in positions]
        return dict(removed=removed, source="\n".join(lines))

    def pure(self, path, uid):
        result = json.loads(self.run("effects", path, uid, "--summary"))
        require(result["selected"]["id"] == uid and result["effects"] == [],
                "E_EFFECT 파일·동시 작업의 실행 순서가 관련된 함수는 처리하지 않습니다.")

    def edit_function(self):
        a = self.a
        module, _, name = a.target.rpartition("::")
        file = self.app
        if self.lock:
            link = self.alias(module)
            file, module = self.libs[link["packageId"]], link["module"]
        doc, path = self.read(file)
        fn = function(doc, name, module or None)
        self.pure(path, fn["id"])
        edit = Edit(doc, fn)
        if a.action == "extract":
            rows = json.loads(self.run("locate", path, "--expr-types"))["statements"]
            info = edit.extract(a.item, a.name, {r["id"]: r["expression"] for r in rows})
        else:
            info = edit.bundle(a.item, a.name or fn["attributes"]["name"] + "구현")
            # Includes calls nested in arguments and calls in branches never run by a case.
            nodes, sites = index(edit.original), set(info["sites"])
            callers = [nodes[k] for k in edit.original["roots"]
                       if any(n["id"] in sites for n in descend(nodes, nodes[k]))]
            info["callers"] = [label(n) for n in callers]
            # ONS packages are closed. In the absence of *any* effect primitive in
            # this package there is no need to launch effects once per caller.
            # When in doubt fall back to the compiler's transitive effect graph.
            if has_effect_primitive(edit.original):
                for caller in callers:
                    if caller["id"] != fn["id"]:
                        self.pure(path, caller["id"])
        candidate = self.write(file, doc)
        self.pure(candidate, fn["id"])
        info.update(addedIds=len(edit.new), preservedIds=len(edit.original["nodes"]))
        return info

    def move(self):
        src, dst = self.alias(self.a.target), self.alias(self.a.item)
        x, y = self.libs[src["packageId"]], self.libs[dst["packageId"]]
        require(x != y, "E_SAME 같은 패키지 안의 두 모듈입니다.")
        first, _ = self.read(x)
        second, _ = self.read(y)
        info = move_module(first, second, src["module"])
        self.write(x, first)
        self.write(y, second)
        for _, links in self.consumers.values():
            for link in links.values():
                if (link["packageId"], link["module"]) == (src["packageId"], src["module"]):
                    link["packageId"] = dst["packageId"]
        src["packageId"] = dst["packageId"]
        return info

    def verify(self, previous=None):
        if previous is None:
            before = self.execute(self.base, self.work/"before.obc")
            baseline = self.check_consumers(self.base, "before")
        else:
            invariant(previous["after"] == self.checked)
            before = previous["results"]
            baseline = previous["consumers"]
        info = self.move() if self.a.action == "move" else self.edit_function()
        invariant(len(self.saved) == (2 if self.a.action == "move" else 1))
        locks = {self.lock, *(n for n, _ in self.consumers.values())}
        for path, data in self.snapshots.items():
            if path.name not in self.saved and path.name not in locks:
                (self.after/path.name).write_bytes(data)
        if self.lock:
            self.relock(self.lock, self.imports)
            for name, links in self.consumers.values():
                self.relock(name, links)
        consumers = self.check_consumers(self.after, "after")
        require(baseline == consumers, "E_BEHAVIOR 함께 사용하는 앱의 결과나 상태가 달라졌습니다.")
        after = self.execute(self.after, self.work/"after.obc")
        require(before == after, "E_BEHAVIOR 실행 결과나 상태가 달라져 사본을 남기지 않습니다.")
        files = {p.name: digest(p.read_bytes()) for p in self.after.iterdir()}
        invariant(files.keys() == self.checked.keys())
        return dict(operation=self.a.action, basis=self.basis, change=info, consumers=consumers, results=after, views=self.views,
                    compilerCalls=self.commands, target=self.a.target, item=self.a.item,
                    before=self.checked, after=files, changed=sorted(k for k in files if files[k] != self.checked[k]))

    def freshness(self):
        if self.inventory_bytes is not None:
            require(self.inventory() == self.inventory_bytes, "E_STALE 다른 앱의 잠금 목록이나 판본이 바뀌었습니다.")
        require(all(p.read_bytes() == b for p, b in self.snapshots.items()) and
                all(digest(p.read_bytes()) == h for p, h in self.tools.items()),
                "E_STALE 검사 도중 원본이나 도구가 달라졌습니다.")

    def publish(self, report):
        dest = self.a.out
        self.freshness()
        if dest:
            require(os.name == "nt", "E_PLATFORM 사본 폴더 확정은 Windows에서 지원합니다.")
            invariant({p.name: digest(p.read_bytes()) for p in self.after.iterdir()} == report["after"])
            # Windows rename fails for an existing target, including an empty directory.
            self.after.rename(dest)


def report_step(report):
    info = report["change"]
    if report["operation"] == "move":
        print(f'{report["target"]} 모듈의 선언 {len(info["declarations"])}개를 {report["item"]} 쪽으로 이동')
    elif report["operation"] == "extract":
        print(f'{info["function"]} → {info["helper"]}  입력 {", ".join(info["captured"]) or "없음"}')
    else:
        print(f'{info["function"]} → {info["helper"]}  {report["item"]}({", ".join(info["fields"])})')
        print(f'함수 {len(info["callers"])}개 안의 호출 {info["calls"]}곳을 바꾸고 기존 함수의 입구를 유지했습니다.')
    for file, view in report["views"].items():
        print(f"\n[{file}]")
        if view["removed"]:
            print("다른 패키지로 이동  " + ", ".join(view["removed"]))
        if view["source"]:
            print(view["source"])
        print()


def main(a):
    if a.out:
        require(not a.out.exists(), "E_DESTINATION 이미 있는 경로입니다. 새 폴더 이름을 지정하세요.")
    with TemporaryDirectory(prefix="om-refactor-", dir=a.out.parent if a.out else None) as tmp:
        original = project = Project(a, Path(tmp))
        steps = [project.verify()]
        for i, step in enumerate(a.then, 2):
            # Use exactly the validated intermediate project, including refreshed locks.
            work = Path(tmp)/str(i)
            work.mkdir()
            nxt = copy(a)
            nxt.action, nxt.target, nxt.item = step[:3]
            nxt.name = step[3] if len(step) == 4 else None
            nxt.source, nxt.expect, nxt.then = project.after/project.app, None, []
            if project.lock:
                nxt.lock = project.after/project.lock
                nxt.library = [project.after/n for n in project.libs.values()]
            project = Project(nxt, work, project)
            invariant(project.tools == original.tools)
            steps.append(project.verify(steps[-1]))
        if a.then:
            original.freshness()
        project.publish(steps[-1])
        report = steps[0]
        if a.then:
            final = steps[-1]["after"]
            report = dict(operation="sequence", basis=original.basis, steps=steps,
                          consumers=steps[-1]["consumers"], results=steps[-1]["results"], before=original.checked, after=final,
                          compilerCalls=sum(step["compilerCalls"] for step in steps),
                          changed=sorted(k for k in final if final[k] != original.checked[k]))
    report["excludedLocks"] = original.skipped
    report["unchecked"] = ["externalConsumers", "stringReferences", "generatedFiles", "otherInputs"]
    if a.json:
        print(json.dumps(report, ensure_ascii=False))
        return
    if not a.out:
        print("미리보기")
    for i, step in enumerate(steps, 1):
        if a.then:
            print(f"[{i}/{len(steps)}]")
        report_step(step)
    print("변경 파일  " + ", ".join(report["changed"]))
    print(f'실행 결과와 상태 {len(report["results"])}건 일치')
    for app in report["consumers"]:
        print(f"함께 검사한 앱  {app} · 주함수 결과와 상태 일치")
    for name, reason in report["excludedLocks"].items():
        if reason == "differentRevision":
            print(f"다른 판본 유지  {name} · 사본에 포함하지 않음")
    print("확인 범위 밖  나머지 앱, 문자열 참조, 생성 파일, 시험하지 않은 입력")
    print("원본·요청 지문  " + report["basis"])
    print(f"새 사본  {a.out}" if a.out else "저장하려면 --out 뒤에 새 폴더 이름을 지정하세요.")


if __name__ == "__main__":
    try:
        main(cli())
    except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"중단  {exc}")
