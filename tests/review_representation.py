"""Offline representation experiment. Both dictionaries use one reversible projection.

Run with the benchmark-only packages in .tools/representation-check and the
three tokenizer data files in .tools/tokenizer-data. No model API is called.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
from source_fixture import fixed_id, pin

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "build/omnis.exe"
BENCH = ROOT / "build/omnis-bench.exe"
DATA = ROOT / ".tools/tokenizer-data"
sys.path.insert(0, str(ROOT / ".tools/representation-check"))
os.environ["TIKTOKEN_CACHE_DIR"] = str(DATA)
import tiktoken
import tokenizers

# Labels apply only to syntax slots. Quoted text and expression identifiers
# never pass through a global keyword replacement.
FORMS = {
    "function": ("함수", "fn", "name"), "input": ("입력", "in", "name type"),
    "output": ("출력", "out", "type"), "return": ("반환", "ret", "value"),
    "if": ("조건", "if", "value"), "then": ("참일때", "then", ""), "else": ("거짓일때", "else", ""),
    "unknown": ("모름일때", "unk", ""), "const": ("상수", "let", "name type? value"),
    "var": ("변수", "var", "name type value"), "set": ("바꾸기", "set", "target value"),
    "match": ("대조", "match", "value"), "case": ("경우", "case", "pattern"),
    "call": ("호출", "call", "value"), "record": ("묶음", "rec", "name"),
    "field": ("칸", "fld", "name type"), "each": ("각각", "each", "name items"),
    "times": ("정해진횟수", "times", "count"), "while": ("동안", "while", "test"),
    "forever": ("계속", "forever", ""), "break": ("중단", "brk", "target?"),
    "continue": ("건너뜀", "cont", "target?"),
}
LOOPS = {"each", "times", "while", "forever"}
QUOTED = r'"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`'
ATTR = re.compile(QUOTED + r'|(?<!\S)(name|type|value|target|pattern|mode|items|count|test):|[()\[\]]')
SLOT = re.compile(QUOTED + r'|\|')
TYPES = {"integer": ("정수","int"), "rational": ("분수","rat"), "boolean": ("판정","bool"),
         "text": ("글자","str"), "logic": ("논리","logic"), "list": ("목록","list"),
         "option": ("선택","opt"), "observation": ("관측","obs"), "result": ("결과","res")}


def run(*args):
    p = subprocess.run([str(a) for a in args], capture_output=True, timeout=40)
    if p.returncode:
        raise RuntimeError(f"{args[0]} {args[1]}: {p.stderr.decode('utf-8',errors='replace')}")
    return p.stdout.decode("utf-8").replace("\r\n", "\n")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def translated_type(value, style, backwards=False):
    names = {key: label[style] for key, label in TYPES.items()}
    aliases = set(names.values())
    if backwards:
        names = {v: k for k,v in names.items()}
    def token(m):
        if not backwards and m[0] in aliases and m[0] not in names:
            return chr(96) + m[0] + chr(96)
        return names.get(m[0],m[0])
    return re.sub(QUOTED + r'|[^<>,\s]+', token, value)


def fields(body):
    depth, starts = 0, []
    for m in ATTR.finditer(body):
        if m[0] in ("(", "["):
            depth += 1
        elif m[0] in (")", "]"):
            depth -= 1
        elif depth == 0 and m[1]:
            starts.append((m[1], m.start(), m.end()))
    return {k: body[end:(starts[i+1][1] if i+1 < len(starts) else len(body))].strip()
            for i,(k,_,end) in enumerate(starts)}


def project(explicit, style):
    lines = []
    for line in explicit.splitlines():
        path, kind, body = re.fullmatch(r'([0-9-]+) (\w+)(?: (.*))?', line).groups()
        attrs = fields(body or "")
        if kind == "loop":
            kind = attrs.pop("mode")
        korean, short, roles = FORMS[kind]
        slots = []
        for role in roles.split():
            key = role.rstrip("?")
            if key not in attrs and role.endswith("?"):
                continue
            val = attrs.pop(key)
            slots.append(translated_type(val,style) if key == "type" else val)
        if attrs:
            raise ValueError(f"unrepresented slots: {attrs.keys()}")
        separator = " | " if style == 0 else "|"
        lines.append("  "*path.count("-") + (korean,short)[style] + (" "+separator.join(slots) if slots else ""))
    return "\n".join(lines)+"\n"


def expand(view, style, identity):
    # The retained binding contains only node IDs and positions. All kinds,
    # attributes, expressions and block depths come from the visible text.
    lookup = {form[style]: (kind,form[2].split()) for kind,form in FORMS.items()}
    lines, stack = [], []
    for index, line in enumerate(view.splitlines()):
        raw = line.lstrip(" ")
        depth, odd = divmod(len(line)-len(raw), 2)
        if odd or depth > len(stack):
            raise ValueError("invalid block depth")
        op, _, rest = raw.partition(" ")
        kind, roles = lookup[op]
        cuts=[m.start() for m in SLOT.finditer(rest) if m[0]=="|"]
        slots=[rest[a+1:b].strip() for a,b in zip([-1]+cuts,cuts+[len(rest)])] if rest else []
        if len(roles)!=len(slots):
            roles=[r for r in roles if not r.endswith("?")]
        if len(roles)!=len(slots):
            raise ValueError("wrong number of slots")
        pos, node_id = identity[index]
        stack = stack[:depth]+[pos]
        attrs = [(r.rstrip("?"),s) for r,s in zip(roles,slots)]
        if kind in LOOPS:
            attrs.append(("mode",kind))
            kind="loop"
        restored = [f"{'-'.join(stack)} {kind}", f'@id:"{node_id}"']
        restored += [k+":"+(translated_type(v,style,True) if k=="type" else v) for k,v in attrs]
        lines.append(" ".join(restored))
    if len(lines)!=len(identity):
        raise ValueError("incomplete document")
    return "\n".join(lines)+"\n"





def corpus():
    def example(path):
        return (ROOT/"examples"/path).read_bytes()
    nested = ("1 function name:main\n1-1 output type:integer\n1-2 if value:true\n"
              "1-2-1 then\n1-2-1-1 if value:false\n1-2-1-1-1 then\n"
              "1-2-1-1-1-1 return value:13%0\n1-2-1-1-2 else\n1-2-1-1-2-1 return value:7\n"
              "1-2-2 else\n1-2-2-1 return value:8\n").encode()
    large = ("1 함수 이름:주함수\n1-1 출력 종류:정수\n1-2 변수 이름:점수들 종류:목록<정수> 값:[]\n"
             "1-3 반복 방식:정해진횟수 횟수:10000\n1-3-1 바꾸기 대상:점수들 값:목록.추가(점수들,42)\n"
             "1-4 반환 값:목록.길이(점수들)\n").encode()
    library = "".join(f"{i} function name:f{i}\n{i}-1 input name:x type:integer\n{i}-2 output type:integer\n"
                      f"{i}-3 return value:x+{i}\n" for i in range(1,97)).encode()
    driver = ("1 함수 이름:주함수\n1-1 출력 종류:정수\n1-2 변수 이름:합 종류:정수 값:0\n"
              "1-3 반복 방식:정해진횟수 횟수:200\n1-3-1 바꾸기 대상:합 값:f96(f1(합))\n1-4 반환 값:합\n").encode()
    return [
        ("add",[example("01-혼용-더하기.omni")],"주함수","5"),
        ("nested-if",[nested],"main","7"),
        ("scores",[example("collections/점수판.omni")],"주함수","60"),
        ("contacts",[example("values/연락처.omni")],"미확인예제","전화번호 확인 권한이 없음"),
        ("records",[example("records/선수.omni")],"득점전후","[30, 35]"),
        ("two-files",[example("package/시작.omni"),example("package/점수.omni")],"주함수","5"),
        ("large-list",[large],"주함수","10000"),
        ("integer-loop",[("1 function name:main\n1-1 output type:integer\n1-2 var name:x type:integer value:0\n"
                          "1-3 loop mode:times count:10000\n1-3-1 set target:x value:x+7\n1-4 return value:x\n").encode()],"main","70000"),
        ("97-functions",[driver,library],"주함수","19400"),
        ("fractions",[example("02-정확한-계산.omni")],"주함수","참"),
        ("alias-collision",[('1 묶음(record) 이름:int\n1-1 칸 이름:ret 종류:글자\n'
                             '2 함수(function) name:main\n2-1 출력 type:글자\n'
                             '2-2 상수 이름:fn 종류:int 값:int(ret:"ret | int 반환")\n'
                             '2-3 반환(return) 값:fn.ret\n').encode()],"main","ret | int 반환"),
    ]


def summarize(values):
    return {"median":statistics.median(values),"min":min(values),"max":max(values)}


def measure_saved(source, package, entry, expected, repeats):
    """Full CLI elapsed time includes startup, file I/O and rendering."""
    image = source.with_suffix(".obc")
    packed_image = package.with_suffix(".obc")
    run(EXE, "build", source, image)
    run(EXE, "build", package, packed_image)
    assert run(EXE, "run", packed_image, entry).strip() == expected
    data = image.read_bytes()
    timings = {"build_ms": [], "source_run_ms": [], "image_run_ms": []}
    for i in range(repeats):
        copy = source.parent / f"copy{i}.obc"
        ops = [("build_ms", ["build", source, copy]),
               ("source_run_ms", ["run", source, entry]),
               ("image_run_ms", ["run", image, entry])]
        shift = i % len(ops)
        for name, args in ops[shift:] + ops[:shift]:
            start = time.perf_counter_ns()
            output = run(EXE, *args)
            timings[name].append((time.perf_counter_ns() - start) / 1e6)
            if name == "build_ms":
                assert copy.read_bytes() == data
            else:
                assert output.strip() == expected
    return {"source_bytes": source.stat().st_size, "bytes": len(data), "sha256": digest(data),
            "from_package_bytes": packed_image.stat().st_size, "elapsed_samples": timings,
            "elapsed": {k: summarize(v) for k, v in timings.items()}}


def measure_views(package, entry, expected, size, benchmark, repeats):
    """Repack pinned exports and compare readable projections at one filename."""
    original = package.read_bytes()
    results = {}
    paths = {}
    reference_image = None
    for lang in ("en", "ko", "both"):
        for labels in ("explicit", "compact"):
            key = lang + "-" + labels
            folder = package.parent / key
            folder.mkdir()
            flags = ["--lang", lang, "--" + labels]
            pinned = folder / "pinned.omni"
            again = folder / "roundtrip.ons"
            run(EXE, "unpack", package, pinned, *flags)
            run(EXE, "pack", again, pinned)
            assert again.read_bytes() == original, key
            text = run(EXE, "show", package, *flags)
            source = folder / "view.omni"
            image = folder / "saved.obc"
            source.write_bytes(text.encode())
            run(EXE, "build", source, image)
            if reference_image is None:
                reference_image = image.read_bytes()
            assert image.read_bytes() == reference_image, key
            assert run(EXE, "run", source, entry).strip() == expected, key
            assert run(EXE, "run", image, entry).strip() == expected, key
            results[key] = size(text)
            paths[key] = source
    report = {"sizes": results, "image_sha256": digest(reference_image),
              "image_bytes": len(reference_image), "roundtrip_package_sha256": digest(original)}
    if benchmark:
        keys = list(paths)
        samples = {key: [] for key in keys}
        for i in range(repeats):
            shift = i % len(keys)
            for key in keys[shift:] + keys[:shift]:
                sample = json.loads(run(benchmark, paths[key], entry, "--ir"))
                assert sample["value"] == expected
                sample["front_ms"] = sample["tree_ms"] + sample["fields_and_check_ms"]
                samples[key].append(sample)
        report["samples"] = samples
    return report


def measure_modules(work, size, benchmark, repeats):
    """Separate the legacy projection simulations from actual modular syntax."""
    game=work/"game"
    game.mkdir()
    pkg=game/"a.ons"
    pkg.write_bytes((ROOT/"examples/modules/점수.ons").read_bytes())
    cases={"game":measure_views(pkg,"주함수","[12, 30]",size,benchmark,repeats)}
    wide=work/"wide"
    wide.mkdir()
    package=wide/"a.ons"
    source=wide/"wide.omni"
    parts=["1 function main\n1-1 output integer\n1-2 var total type:integer value:0\n"]
    parts.extend(f"1-{i+3} set target:total value:(total + M{i}::compute())\n" for i in range(64))
    parts.append("1-67 return total\n")
    for i in range(64):
        k=2+2*i
        parts.append(f"{k} function compute module:M{i} visibility:package\n"
                     f"{k}-1 output integer\n{k}-2 return bonus()\n"
                     f"{k+1} function bonus module:M{i}\n{k+1}-1 output integer\n{k+1}-2 return {i}\n")
    source.write_bytes(pin("".join(parts),"wide",0,True).encode())
    run(EXE,"pack",package,source)
    result=measure_views(package,"main",str(sum(range(64))),size,benchmark,repeats)
    code=run(EXE,"show",package,fixed_id("wide/0/64"),"--deps","--lang","ko","--compact")
    focused=wide/"focused.omni"
    focused.write_bytes(code.encode())
    assert run(EXE,"run",focused,"M31::compute").strip()=="31"
    assert len(code.splitlines())==6
    result["ko_compact_one_export"]=size(code)
    result["nodes"]=len(json.loads(package.read_bytes())["nodes"])
    cases["64-modules"]=result
    return cases


def measure_imports(work,size,benchmark,full,repeats):
    """Run both static link policies with exactly the same checked libraries."""
    cases={}
    for key in ("game","none-dropped","96-dropped"):
        folder=work/key
        folder.mkdir()
        source,lib,lock=[folder/name for name in ("main.omni","rule.ons","rule.lock")]
        if key=="game":
            source.write_bytes((ROOT/"examples/imports/시작.omni").read_bytes())
            lib.write_bytes((ROOT/"examples/modules/점수.ons").read_bytes())
            lock.write_bytes((ROOT/"examples/imports/점수.lock").read_bytes())
            entry,expected="주함수","12"
        else:
            lines=["1 function sum module:M visibility:public\n1-1 output integer\n"
                   "1-2 var total type:integer value:0\n1-3 loop mode:times count:100\n"
                   "1-3-1 set target:total value:total+bonus()\n1-4 return total\n"
                   "2 function bonus module:M\n2-1 output integer\n2-2 return 7\n"]
            if key=="96-dropped":
                for i in range(3,99):
                    lines.append(f"{i} function extra{i} module:M\n{i}-1 output integer\n{i}-2 return {i}\n")
            provider=folder/"rule.omni"
            provider.write_bytes(pin("".join(lines),"imports",0,True).encode())
            run(EXE,"pack",lib,provider)
            run(EXE,"lock",lock,lib,"M","Score")
            source.write_bytes(b"1 function main\n1-1 output integer\n1-2 return Score::sum()\n")
            entry,expected="main","700"
        paths={"full":full,"compact":EXE}
        sample={name:[] for name in paths}
        images={}
        for i in range(repeats):
            for name in list(paths)[::1 if i%2==0 else -1]:
                out=folder/(name+".obc")
                start=time.perf_counter_ns()
                run(paths[name],"link",out,lock,source,lib)
                linked=(time.perf_counter_ns()-start)/1e6
                blob=out.read_bytes()
                assert images.setdefault(name,blob)==blob
                assert run(EXE,"imports",out).strip()==lock.read_text(encoding="utf8")
                stats=json.loads(run(benchmark,out,entry,"--obc"))
                assert stats["value"]==expected
                stats["link_cli_ms"]=linked
                sample[name].append(stats)
                out.unlink()
        if key=="none-dropped": assert images["compact"]==images["full"]
        else: assert len(images["compact"])<len(images["full"])
        cases[key]=dict(samples=sample,image_bytes={k:len(v) for k,v in images.items()},
                       image_sha256={k:digest(v) for k,v in images.items()},
                       lock_sha256=digest(lock.read_bytes()),package_sha256=digest(lib.read_bytes()),
                       source_sha256=digest(source.read_bytes()),source=size(source.read_text(encoding="utf8")),
                       full_library_ko_compact=size(run(EXE,"show",lib,"--lang","ko","--compact")),
                       public_contract=size(run(EXE,"exports",lib)))
    return {"baseline_sha256":digest(full.read_bytes()),"cases":cases,
            "protocol":"Fresh processes, alternating paired order. CLI link includes startup, validation, I/O. One driver loads both images. Public contracts omit bodies and do not answer implementation questions."}


def revision_benchmark(executable, sources, base, entry, repeats):
    driver, library = [s.decode() for s in sources]
    driver = re.sub(r"^1(?=[ -])", "97", driver, flags=re.MULTILINE)
    original = library + driver
    edited = original.replace("value:x+96\n", "value:x+97\n")
    unrelated = edited.replace("value:x+48\n", "value:x+47\n")
    assert len({original,edited,unrelated}) == 3
    paths=[]
    for i,source in enumerate((original,edited,unrelated)):
        path=base/f"revision-{i}.omni"
        path.write_bytes(source.encode()); paths.append(path)
    paths *= 3
    expected=["19400","19600","19600"]*3
    samples={"cold":[],"cache":[]}
    for n in range(repeats):
        for group in (("cold","cache") if n%2==0 else ("cache","cold")):
            start=time.perf_counter_ns()
            output=run(executable,"--series-"+group,entry,*paths)
            milliseconds=(time.perf_counter_ns()-start)/1e6
            rows=[json.loads(line) for line in output.splitlines()]
            assert [row["value"] for row in rows]==expected
            reused=[row["reused"] for row in rows]
            assert reused==([0,2,3,2,2,3,2,2,3] if group=="cache" else [0]*9), reused
            assert all(row["reused"]+row["lowered"]==3 for row in rows)
            samples[group].append(milliseconds)
    return {"revisions_per_process":len(paths),"values":expected,"elapsed_ms":samples,
            "median_ms":{group:statistics.median(times) for group,times in samples.items()},
            "scope":"One process per series; includes startup, file I/O, full checks, IR preparation, execution and output."}


def dependency_view(doc, entry, pkg):
    """Resolve references only in defined ONS1 reference slots. A UUID in
    a text literal, a node identifier or an extension is not a dependency."""
    nodes={n["id"]:n for n in doc["nodes"]}
    parents={child["id"]:n["id"] for n in doc["nodes"] for child in n["children"]}
    def type_refs(t):
        if isinstance(t,list):
            if t[0]=="record":
                yield t[1]
            else:
                for child in t[1:]:
                    yield from type_refs(child)
    def expr(e):
        op=e[0]
        if op in ("integer","rational","text","logic","boolean"):
            return
        if op=="ref":
            yield e[1]
        elif op in ("call","record","copy"):
            if op=="copy":
                yield from expr(e[1])
            else:
                yield e[1]
            for field,val in e[2]:
                yield field
                yield from expr(val)
        elif op=="field":
            yield from expr(e[1])
            yield e[2]
        elif op=="list":
            yield from type_refs(e[1])
            for val in e[2]:
                yield from expr(val)
        elif op=="variant":
            yield from type_refs(e[1])
            if len(e)>3:
                yield from expr(e[3])
        else:
            if op not in ("unary","binary","structural_equal","propagate","length","append","at"):
                raise ValueError(f"unknown expression {op}")
            for val in e[2:] if op in ("unary","binary") else e[1:]:
                yield from expr(val)
    wanted,visited={entry},set()
    todo=[entry]
    while todo:
        curr=todo.pop()
        if curr in visited:
            continue
        visited.add(curr)
        node=nodes[curr]
        todo.extend(c["id"] for c in node["children"])
        attrs=node["attributes"]
        refs=set(type_refs(attrs.get("type")))
        for key in ("value","test","items","count"):
            if key in attrs:
                refs.update(expr(attrs[key]))
        if "target" in attrs:
            refs.add(attrs["target"])
        for ref in refs:
            while ref in parents:
                ref=parents[ref]
            if ref not in wanted:
                wanted.add(ref)
                todo.append(ref)
    return "".join(run(EXE,"show",pkg,r) for r in doc["roots"] if r in wanted),len(wanted)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--repeats",type=int,default=9)
    parser.add_argument("--baseline",type=Path)
    parser.add_argument("--full-link",type=Path,help="Compare against a build with OMNIS_FULL_LINK")
    parser.add_argument("--core-bench",type=Path,help="Compare the tree and IR paths of the same instrumented build")
    parser.add_argument("--measure-obc", action="store_true", help="Also compare OBC1 size, time and memory")
    parser.add_argument("--verify-views", action="store_true", help="Repack and execute all six native views")
    parser.add_argument("--verify-deps", action="store_true",
                        help="Compare the native dependency view with the independent ONS1 traversal")
    parser.add_argument("--output", type=Path, default=ROOT/"build/representation-measurements.json",
                        help="Path for this run's measurements")
    args=parser.parse_args()
    if args.measure_obc and not args.core_bench:
        parser.error("--measure-obc requires --core-bench")
    qwen=tokenizers.Tokenizer.from_file(str(DATA/"qwen-coder.json"))
    encodings={m:tiktoken.encoding_for_model(m) for m in ("gpt-4o","gpt-4")}
    def size(text):
        return {"bytes":len(text.encode()), **{m:len(enc.encode_ordinary(text)) for m,enc in encodings.items()},
                "qwen2.5-coder":len(qwen.encode(text,add_special_tokens=False).ids)}
    results=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        for case, sources, entry, expected in corpus():
            base=Path(folder)/case
            base.mkdir()
            pkg=base/"a.ons"
            docs=[data.decode("utf-8-sig") for data in sources]
            with_header=not any(text.startswith("@package ") for text in docs)
            paths=[]
            for i,source in enumerate(docs):
                path=base/f"{i}.omni"
                path.write_bytes(pin(source,case,i,with_header and i==0).encode())
                paths.append(path)
            run(EXE,"pack",pkg,*paths)
            stored=pkg.read_bytes()
            loaded=json.loads(stored)
            explicit=run(EXE,"show",pkg)
            full=base/"pinned.omni"
            run(EXE,"unpack",pkg,full)
            header,*rows=full.read_text(encoding="utf-8").splitlines()
            identity=[(line.split()[0].split("-")[-1],re.search(r' @id:"([^"]+)"',line)[1]) for line in rows]
            by_id={n["id"]:n for n in loaded["nodes"]}
            root=next(ref for ref in loaded["roots"] if by_id[ref]["attributes"].get("name")==entry)
            focus=run(EXE,"show",pkg,root)
            modes={"explicit":explicit,"compact":project(explicit,0),"minimal":project(explicit,1),"focus":focus}
            modes["dependency_focus"],dependency_roots=dependency_view(loaded,root,pkg)
            if args.verify_deps:
                native = run(EXE,"show",pkg,root,"--deps")
                if native != modes["dependency_focus"]:
                    raise AssertionError(f"dependency views differ: {case}")
                modes["dependency_focus"] = native
            island=base/"dependency-slice.omni"
            island.write_bytes(modes["dependency_focus"].encode())
            if run(EXE,"run",island,entry).strip()!=expected:
                raise AssertionError(f"incomplete dependency slice: {case}")
            comparison=[]
            for style,key in enumerate(("compact","minimal")):
                restored=base/(key+".omni")
                restored.write_bytes((header+"\n"+expand(modes[key],style,identity)).encode())
                again=base/(key+".ons")
                run(EXE,"pack",again,restored)
                if again.read_bytes()!=stored or run(EXE,"run",restored,entry).strip()!=expected:
                    raise AssertionError(f"equivalence failed: {case} {key}")
                comparison.append(key)
            if run(EXE,"run",pkg,entry).strip()!=expected:
                raise AssertionError(case)
            # Time the canonical explicit source with readable names. Check
            # that removing the pinned metadata didn't change this entry.
            viewed=base/"readable.omni"
            viewed.write_bytes(explicit.encode())
            samples,baseline,core,eager=[],[],[],[]
            benchmark=args.core_bench.resolve() if args.core_bench else BENCH
            drivers=[(benchmark,samples,[])]
            if args.core_bench:
                drivers.append((benchmark,core,["--ir"]))
                drivers.append((benchmark,eager,["--all-ir"]))
                for path in (pkg,viewed,island):
                    if run(EXE,"run-ir",path,entry).strip()!=expected:
                        raise AssertionError(f"IR execution changed value: {case}, {path}")
            if args.baseline:
                drivers.append((args.baseline.resolve(),baseline,[]))
            saved=[]
            if args.measure_obc:
                bytecode=measure_saved(viewed,pkg,entry,expected,args.repeats)
                drivers.append((benchmark,saved,["--obc"]))
            for repetition in range(args.repeats):
                shift=repetition%len(drivers)
                order=drivers[shift:]+drivers[:shift]
                for binary,group,flags in order:
                    path = viewed.with_suffix(".obc") if group is saved else viewed
                    group.append(json.loads(run(binary,path,entry,*flags)))
            if any(s["value"]!=expected for s in samples+baseline+core+eager+saved):
                raise AssertionError(f"benchmark changed value: {case}")
            for sample in samples+core+eager+saved:
                sample["front_ms"]=sample["tree_ms"]+sample["fields_and_check_ms"]
                sample["parse_through_execution_ms"]=sample["front_ms"]+sample.get("core_ms",0)+sample["eval_ms"]
            ids=set()
            def count_subtree(ref):
                ids.add(ref)
                for child in by_id[ref]["children"]:
                    count_subtree(child["id"])
            count_subtree(root)
            compression,expansion=[],[]
            for _ in range(args.repeats):
                start=time.perf_counter_ns()
                zipped=gzip.compress(stored,compresslevel=6,mtime=0)
                middle=time.perf_counter_ns()
                raw=gzip.decompress(zipped)
                end=time.perf_counter_ns()
                if raw!=stored:
                    raise AssertionError("gzip round trip changed ONS")
                compression.append((middle-start)/1e6)
                expansion.append((end-middle)/1e6)
            result={"case":case,"entry":entry,"value":expected,"nodes":len(by_id),"focus_nodes":len(ids),"dependency_roots":dependency_roots,
                    "source_file_bytes":sum(map(len,sources)), "ons_bytes":len(stored),"gzip_ons_bytes":len(zipped),
                    "gzip6_encode_ms":summarize(compression),"gzip6_decode_ms":summarize(expansion),
                    "ons_sha256":digest(stored),"equivalent_projections":comparison,
                    "sizes":{k:size(t) for k,t in modes.items()},"source_tokens":{m:sum(size(t)[m] for t in docs) for m in (*encodings,"qwen2.5-coder")},
                    "bench":{k:summarize([s[k] for s in samples]) for k in samples[0] if k!="value"}}
            if case=="add":
                result["sample_projections"]=modes
            if baseline:
                result["baseline"]={k:summarize([s[k] for s in baseline]) for k in baseline[0] if k!="value"}
            if core:
                result["core"]={k:summarize([s[k] for s in core]) for k in core[0] if k!="value"}
                result["full_core"]={k:summarize([s[k] for s in eager]) for k in eager[0] if k!="value"}
                result["timing_samples"]={"tree":samples,"core":core,"full_core":eager}
                if case=="97-functions":
                    result["revision_series"]=revision_benchmark(benchmark,sources,base,entry,args.repeats)
            if saved:
                result["bytecode"]=bytecode
                result["saved"]={k:summarize([s[k] for s in saved]) for k in saved[0] if k!="value"}
                result["timing_samples"]["saved"]=saved
            if args.verify_views:
                result["native_views"]=measure_views(pkg,entry,expected,size,args.core_bench,args.repeats)
            results.append(result)
            print(case,result["sizes"]["minimal"],flush=True)
    report={"platform":platform.platform(),"python":platform.python_version(),"repeats":args.repeats,
            "tiktoken":tiktoken.__version__,"tokenizers":tokenizers.__version__,"model_encoding":{m:e.name for m,e in encodings.items()},
            "tokenizer_data_sha256":{p.name:digest(p.read_bytes()) for p in DATA.iterdir() if p.is_file()},
            "release_exe_bytes":EXE.stat().st_size,"release_sha256":digest(EXE.read_bytes()),
            "bench_sha256":digest((args.core_bench or BENCH).read_bytes()),"cases":results}
    if args.core_bench:
        report["core_protocol"]="Rotating order, fresh process per sample, identical checked source. Full IR lowers all functions; selected IR lowers the call closure. CPU is process CPU; peak is process working set before formatting."
    if args.measure_obc:
        report["obc_protocol"]="Build all functions from readable.omni. CLI elapsed includes process, file I/O and output. The saved driver starts with bytes in memory. front_ms includes hashing, decoding and verification. from_package_bytes includes node UUIDs."
    if args.baseline:
        report["baseline_bench_sha256"]=digest(args.baseline.read_bytes())
    if args.verify_deps:
        report["checked_native_dependency_views"] = len(results)
    if args.verify_views:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            report["module_views"]=measure_modules(Path(folder),size,args.core_bench,args.repeats)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            package=Path(folder)/"한칸.ons"
            pinned=package.with_suffix(".omni")
            pinned.write_bytes(pin((ROOT/"examples/numbers/한칸.omni").read_text(encoding="utf8"),"fixed-width",0,True).encode())
            run(EXE,"pack",package,pinned)
            report["machine_views"]=measure_views(package,"주함수",'실패("E_RANGE")',size,args.core_bench,args.repeats)
        report["bit_views"]={}
        for name,want in (("불빛","성공(0b0110)"),("한자리덧셈","0b10"),("여덟자리덧셈","성공(510)")):
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
                base=Path(folder)
                pinned=base/(name+".omni")
                text=(ROOT/"examples/circuits"/pinned.name).read_text(encoding="utf8")
                pinned.write_bytes(pin(text,"bits-"+name,0,True).encode())
                package=pinned.with_suffix(".ons")
                run(EXE,"pack",package,pinned)
                report["bit_views"][name]=measure_views(package,"주함수",want,size,args.core_bench,args.repeats)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            name="점수기록"
            pinned=Path(folder)/(name+".omni")
            text=(ROOT/"examples/circuits"/pinned.name).read_text(encoding="utf8")
            pinned.write_bytes(pin(text,"clock-"+name,0,True).encode())
            package=pinned.with_suffix(".ons"); run(EXE,"pack",package,pinned)
            report["clock_views"]=measure_views(package,"주함수","점수판(점수: 2, 직전점수: 1)",size,args.core_bench,args.repeats)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            name="저녁준비"
            pinned=Path(folder)/(name+".omni")
            text=(ROOT/"examples/tasks"/pinned.name).read_text(encoding="utf8")
            pinned.write_bytes(pin(text,"tasks-"+name,0,True).encode())
            package=pinned.with_suffix(".ons"); run(EXE,"pack",package,pinned)
            report["task_views"]=measure_views(package,"주함수","성공(성공(13))",size,args.core_bench,args.repeats)
            name="화면닫기"
            scope_dir=Path(folder)/"scope"; scope_dir.mkdir()
            pinned=scope_dir/(name+".omni")
            text=(ROOT/"examples/tasks"/pinned.name).read_text(encoding="utf8")
            pinned.write_bytes(pin(text,"scope-"+name,0,True).encode())
            package=pinned.with_suffix(".ons"); run(EXE,"pack",package,pinned)
            report["scope_views"]=measure_views(package,"주함수",'성공(실패(실행실패("화면 닫힘")))',size,args.core_bench,args.repeats)
        report["native_view_protocol"]="For each ONS package: six pinned exports repack byte for byte, six readable exports at an identical basename build identical OBC1 bytes. Token counts refer to readable exports without IDs. The older compact/minimal sizes are separate simulations."
    if args.full_link:
        assert args.core_bench and args.full_link.is_file()
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            report["offline_links"]=measure_imports(Path(folder),size,args.core_bench,args.full_link,args.repeats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")


if __name__=="__main__":
    main()
