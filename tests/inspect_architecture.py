"""Measure direct C calls and writes to global steps in the Windows command unit.

This is a diagnostic, not a threshold or a model of runtime control flow.
Use the pinned Clang AST rather than counting names in inactive source.
"""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from check_build_inputs import dependencies, digest


def syntax(zig, stage, meta, unit, output):
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(Path(".tools/zig-cache/global").resolve()),
               ZIG_LOCAL_CACHE_DIR=str(Path(".tools/zig-cache/local").resolve()))
    flags = ["-target", "x86_64-windows-gnu", "-O2", "-std=c11"]
    with TemporaryDirectory() as tmp:
        source = Path(tmp)/"command.i"
        dep = Path(tmp)/"inputs.d"
        with source.open("wb") as raw:
            subprocess.run([zig, "cc", *flags, "-mcpu=x86_64", "-DOMNIS_PORTABLE=1",
                            "-DOMNIS_SOURCE_COMPILER=1", f"-I{stage}",
                            *["-Isrc/" + h for h in meta["includes"]], "-E",
                            "-MMD", "-MF", dep, "-MT", "omnis", "src/" + unit],
                           env=env, stdout=raw, check=True)
        if dependencies(dep, stage) != set(meta["dependencies"][unit]):
            raise ValueError("Build inputs changed. Rebuild before inspection.")
        subprocess.run([zig, "clang", *flags, "-fsyntax-only", "-Xclang", "-ast-dump", source],
                       env=env, stdout=output, check=True)


def scan(lines):
    # Clang elides repeated file names and line numbers. Consume locations
    # even on nodes we don't index. Only the first child of a call is its
    # callee. In particular atexit(cleanup) is not a direct call to cleanup.
    loc = re.compile(r"(?:<|, | )([^ <>:,]+):(\d+):\d+")
    decl = re.compile(r" (\w+) '")
    ref = re.compile(r" Function \w+ '(\w+)'")
    write = re.compile(r" '(\+\+|--|[+*/%&|^-]?=|<<=|>>=)'")
    owners, calls, sites = {}, defaultdict(set), []
    file, line, fn, counter = "", 0, None, None
    parents = []
    for raw in lines:
        body = raw.lstrip(" |-\x60")
        level = (len(raw) - len(body)) // 2
        for name, row in loc.findall(body.partition(">")[0]):
            line = int(row)
            if name != "line":
                file = os.path.normpath(name).replace("\\", "/")
        if level == 1:
            fn = None
            if body.startswith("VarDecl ") and " steps 'unsigned long' static" in body:
                counter = body.split()[1]
            if body.startswith("FunctionDecl ") and file.startswith("src/"):
                fn = decl.search(body).group(1)
                owner = file[4:]
            parents = []
            continue
        if not fn:
            continue
        if level == 2 and body.startswith("CompoundStmt "):
            owners[fn] = owner
        del parents[level - 2:]
        kind = body.split(None, 1)[0]
        if kind == "DeclRefExpr":
            match = ref.search(body)
            if (match and len(parents) >= 2 and parents[-2][0] == "CallExpr" and
                    parents[-1][0] == "ImplicitCastExpr" and "FunctionToPointerDecay" in parents[-1][1] and
                    parents[-2][2] == 1):
                calls[fn].add(match.group(1))
            if f" Var {counter} 'steps' " in body:
                parent, op, index = parents[-1]
                if parent in ("BinaryOperator", "UnaryOperator", "CompoundAssignOperator") and not index:
                    tag = write.search(op)
                    if tag:
                        sites.append((fn, line, tag.group(1)))
        if parents:
            parents[-1][2] += 1
        parents.append([kind, body, 0])
    if not counter or "wmain" not in owners or "om_memory_cli" not in calls["wmain"] or not sites:
        raise ValueError("Unsupported AST or entry layout")
    return owners, calls, sites


def closure(edges, roots):
    seen, work = set(), list(roots)
    while work:
        node = work.pop()
        if node not in seen:
            seen.add(node)
            work.extend(edges.get(node, ()))
    return seen


def summarize(owners, calls, sites, roots):
    active = closure({k: v & owners.keys() for k, v in calls.items()}, roots)
    graph, back = defaultdict(set), defaultdict(set)
    for caller in active:
        a = owners[caller]
        for callee in calls[caller] & active:
            b = owners[callee]
            if a != b:
                graph[a].add(b)
                back[b].add(a)
    pairs = sorted((a, b) for a in graph for b in graph[a] if a < b and a in graph.get(b, ()))
    unseen, largest = {owners[f] for f in active}, []
    while unseen:
        seed = min(unseen)
        group = closure(graph, [seed]) & closure(back, [seed])
        if len(group) > len(largest):
            largest = sorted(group)
        unseen -= group
    writes = sorted((owners[f], f, n, op) for f, n, op in sites if f in active)
    return dict(functions=len(active), files=len({owners[f] for f in active}), mutual=len(pairs),
                largest=len(largest), writeFiles=len({r[0] for r in writes}),
                writers=len({r[1] for r in writes}), sites=len(writes),
                writes=writes, pairs=pairs, component=largest)


def check_parser(zig):
    # The text dump is a toolchain detail. Refuse a plausible-looking
    # count if a format change confuses callbacks or shadowed locals.
    probe = b"""#line 1 "src/main.c"
static unsigned long steps;
static void work(void);
static void take(void (*ptr)(void)) { ptr(); }
static void during_exit(void) { ++steps; }
static void shadow(void) { int steps=0; steps++; }
static void om_memory_cli(void) { steps+=1; }
#line 1 "src/call.c"
static void work(void) { om_memory_cli(); steps=1; }
#line 8 "src/main.c"
int wmain(void) { om_memory_cli(); take(during_exit); shadow(); work(); return steps==1; }
"""
    raw = subprocess.check_output([zig, "clang", "-x", "c", "-std=c11", "-fsyntax-only",
                                   "-Xclang", "-ast-dump", "-"], input=probe)
    owners, calls, sites = scan(raw.decode("utf8").splitlines())
    main = summarize(owners, calls, sites, ["wmain"])
    if (main["writes"] != [("call.c", "work", 1, "="), ("main.c", "om_memory_cli", 6, "+=")]
            or main["functions"] != 5 or len(sites) != 3 or main["mutual"] != 1 or main["largest"] != 2):
        raise ValueError("Unexpected Clang call or assignment layout")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, required=True)
    parser.add_argument("--zig", required=True)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    check_parser(args.zig)
    unit = "compiler/compiler.c"
    meta = json.loads((args.dest/"rebuild.json").read_bytes())
    files = set(meta["dependencies"][unit]) & meta["current"].keys()
    stage = (args.dest/"first").resolve(strict=True)
    for folder, group in ((Path("src"), "current"), (stage, "staged")):
        for name, expected in meta[group].items():
            if digest(folder/name).lower() != expected.lower():
                raise ValueError("Stale build input: " + name)
    with TemporaryDirectory() as folder:
        path = Path(folder)/"command.ast"
        with path.open("wb") as output:
            syntax(args.zig, stage, meta, unit, output)
        with path.open(encoding="utf8") as source:
            owners, calls, sites = scan(source)
    if not set(owners.values()) <= files:
        raise ValueError(sorted(set(owners.values()) - files))
    report = dict(inputs=len(meta["current"]), unitInputs=len(files))
    for key, roots in (("all", owners), ("fromMain", ["wmain"])):
        result = summarize(owners, calls, sites, roots)
        if not args.details:
            for field in ("writes", "pairs", "component"):
                del result[field]
        report[key] = result
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
