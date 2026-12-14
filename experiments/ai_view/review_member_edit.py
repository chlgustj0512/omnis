"""Compare and publish two revision-bound edits to an observed integer member."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unicodedata

from omnis_view import EXE
from operand_history import constant_origin, direct_value_chain, explain
from file_effects import first_change, read_observation, read_order_contract, specified_order


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def seal(value):
    return fingerprint(json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode())


def run(exe, *args, stdout=subprocess.PIPE):
    result = subprocess.run([exe, *map(str, args)], stdout=stdout, stderr=subprocess.PIPE, timeout=60)
    if result.returncode:
        message = result.stderr.decode("utf8", errors="replace").strip()
        code = re.search(r"\bE_[A-Z_]+\b", message)
        raise ValueError("실행기 검사 실패 (" + (code[0] if code else str(result.returncode)) + ")")
    return result.stdout


def result_root(exe, package, revision, options):
    reply = json.loads(run(exe, "result-tree", package, *options))
    if (reply.get("format") != "omnis-result-tree/1" or reply.get("artifactSha256") != file_hash(package)
            or reply.get("packageRevision") != revision):
        raise ValueError("실행한 패키지와 반환값의 판본이 다릅니다.")
    return reply["root"]


def observe(exe, package, revision, options, preserve_files):
    if not preserve_files:
        return result_root(exe,package,revision,options),None
    # Each candidate and baseline has a separate temporary filename. The next
    # input reuses it after both choices have been checked for the current one.
    trace=package.with_suffix(".effects.jsonl")
    with trace.open("wb") as stream:
        run(exe,"trace-files",package,"--effects",*options,stdout=stream)
    return read_observation(trace,file_hash(package),revision)


def check_file_effects(result, before, after, expected_order=None):
    if before is None:
        return
    observed = before.compare(after)
    result["fileEffects"] = observed
    if expected_order is None:
        if observed["state"]!="preserved":
            result["available"]=False
            result.setdefault("reason","입력 파일에 관측된 동작의 순서나 내용이 달라졌습니다.")
        return
    expected = expected_order.compare(after)
    matches = expected["state"]=="preserved"
    order = {"state":"matched" if matches else "mismatch","expectedSha256":expected_order.digest,
             "expectedCount":expected_order.count,"actualCount":after.count}
    if not matches:
        change = first_change(expected)
        order.update(firstIndex=change["firstIndex"],expectedAction=change["beforeAction"],
                     actualAction=change["afterAction"],changedFields=change["changedFields"])
        witness = expected["firstDifference"]
        order["firstMismatch"] = {"expected":witness["before"],"actual":witness["after"]}
        result["available"] = False
        result.setdefault("reason","후보의 파일 동작이 지정한 새 순서와 다릅니다.")
    result["fileOrder"] = order


def locate(node, members):
    path = []
    for item in members:
        while "payload" in node:
            node = node["payload"]
        if "fields" in node:
            key = unicodedata.normalize("NFC", item)
            node = node["fields"][key]
        else:
            kind = "array" if "array" in node else "list"
            if not item.isascii() or not item.isdecimal():
                raise ValueError("칸 번호가 필요합니다.")
            position = int(item) - int(kind == "list")
            if position < 0:
                raise IndexError(position)
            key = str(int(item))
            node = node[kind][position]
        path.append(key)
    return path, node


def summary(node):
    if "value" in node:
        return {"type": node["type"], "value": node["value"]}
    result = {k: node[k] for k in ("type", "tag", "opaque") if k in node}
    for kind in ("array", "list", "fields"):
        if kind in node:
            result["size"] = len(node[kind])
    result["treeSha256"] = seal(node)
    return result


def opaque_paths(node, path):
    if node.get("opaque"):
        yield path
    elif "payload" in node:
        yield from opaque_paths(node["payload"], path)
    elif "fields" in node:
        for key, child in node["fields"].items():
            yield from opaque_paths(child, (*path, key))
    else:
        for kind, first in (("array", 0), ("list", 1)):
            for pos, child in enumerate(node.get(kind, ()), first):
                yield from opaque_paths(child, (*path, str(pos)))


def differences(before, after, path=()):
    """Compare typed observable values. A changed variant is reported at its own path."""
    if before.get("opaque") or after.get("opaque"):
        yield {"path": list(path), "state": "unverified"}
        return
    if before["type"] == after["type"] and before.keys() == after.keys():
        if "fields" in before and before["fields"].keys() == after["fields"].keys():
            for name, item in before["fields"].items():
                yield from differences(item, after["fields"][name], (*path, name))
            return
        for kind, first in (("array", 0), ("list", 1)):
            if kind in before and len(before[kind]) == len(after[kind]):
                for pos, (left, right) in enumerate(zip(before[kind], after[kind]), first):
                    yield from differences(left, right, (*path, str(pos)))
                return
        if "payload" in before and before["tag"] == after["tag"]:
            yield from differences(before["payload"], after["payload"], path)
            return
        if before == after:
            return
    yield {"path": list(path), "state": "changed", "before": summary(before), "after": summary(after)}
    for unknown in sorted(set(opaque_paths(before, path)) | set(opaque_paths(after, path))):
        yield {"path": list(unknown), "state": "unverified"}


def only_substitution(old, new, expected, replacement):
    """Count just the requested AST substitution. Fail closed on any other change."""
    if old == new:
        return 0
    if old == expected and new == replacement:
        return 1
    if isinstance(old, dict) and isinstance(new, dict) and old.keys() == new.keys():
        return sum(only_substitution(old[k], new[k], expected, replacement) for k in old)
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        return sum(only_substitution(a, b, expected, replacement) for a, b in zip(old, new))
    raise ValueError("후보에 지정한 연산 외의 구조 변경이 있습니다.")


def verify_substitution(base, candidate, site, expected, replacement):
    old, updated = json.loads(base.read_bytes()), json.loads(candidate.read_bytes())
    revision = updated["revision"]
    old["revision"] = revision
    if old.keys() != updated.keys() or any(old[k] != updated[k] for k in old if k != "nodes"):
        raise ValueError("패키지의 정체성 또는 최상위 구조가 바뀌었습니다.")
    if len(old["nodes"]) != len(updated["nodes"]):
        raise ValueError("후보의 문장 수가 다릅니다.")
    edits = 0
    for a, b in zip(old["nodes"], updated["nodes"]):
        if a["id"] == site:
            edits += only_substitution(a, b, expected, replacement)
        elif a != b:
            raise ValueError("요청 범위 밖 문장이 바뀌었습니다.")
    if edits != 1:
        raise ValueError("요청한 한 곳의 구조 수정인지 확인할 수 없습니다.")
    return revision


def verify_structure(base, candidate, site, expected, new):
    replacement = ["integer", str(abs(new))]
    if new < 0:
        replacement = ["unary", "-", replacement]
    return verify_substitution(base,candidate,site,expected,replacement)


def caller_edit(packet, document, exe, base, adapter, event, call_args=()):
    """Bind the call that actually returned this integer, and keep its complete expression."""
    nodes = {n["id"]:n for n in document["nodes"]}
    def name(n):
        a = n["attributes"]
        return (a["module"]+"::" if a.get("module") else "")+a["name"]
    adapter = unicodedata.normalize("NFC", adapter)
    bindings = [n for n in nodes.values() if n["kind"]=="function" and adapter in (n["id"],name(n))]
    if len(bindings)!=1:
        raise ValueError("정규 패키지에 있는 적용 함수의 이름(모듈::이름) 또는 고정 번호를 지정하세요.")
    fn = bindings[0]
    inputs = [nodes[c["id"]] for c in fn["children"] if nodes[c["id"]]["kind"]=="input"]
    if not inputs or inputs[0]["attributes"]["type"]!="integer":
        raise ValueError("첫 입력으로 선택한 정수를 받는 함수를 지정하세요.")
    assigned = {}
    for label,source in call_args:
        label = unicodedata.normalize("NFC",label)
        param = next((p for p in inputs[1:] if label in (p["id"],p["attributes"]["name"])),None)
        if param is None or param["id"] in assigned:
            raise ValueError("추가 인자는 서로 다른 입력에 이름 또는 고정 번호로 연결하세요.")
        assigned[param["id"]] = unicodedata.normalize("NFC",source)
    if len(assigned)!=len(inputs)-1:
        missing = [p["attributes"]["name"] for p in inputs[1:] if p["id"] not in assigned]
        raise ValueError("호출 위치에서 가져올 값을 --call-arg로 지정하세요. "+", ".join(missing))
    choices = []
    for row in direct_value_chain(packet,stop_at_operation=True):
        caller = packet["callers"].get(str(row[0]))
        if caller is None or (event is not None and event!=row[0]):
            continue
        site = packet["sites"][str(caller["site"])]
        if site["unit"]!=0 or not site.get("id"):
            continue
        pc = caller["pc"]
        ref = json.loads(run(exe,"call-at-pc",base,site["id"],pc,*(["--bindings"] if assigned else [])))
        if (ref["revision"]!=document["revision"] or ref["statement"]!=site["id"] or ref["pc"]!=pc
                or ref["expression"][:2]!=["call",ref["target"]["id"]]):
            raise ValueError("호출 위치와 기준 판본이 일치하지 않습니다.")
        if ref["type"]=="integer":
            choices.append((row[0],site,ref))
    if not choices:
        raise ValueError("선택한 값의 직접 전달 경로에 해당 정수 호출이 없습니다.")
    if len(choices)>1:
        locations = ", ".join(f"e{seq} ({s['path']}, {r['target']['name']})" for seq,s,r in choices)
        raise ValueError("적용할 호출을 --call-event로 지정하세요. "+locations)
    seq, site, ref = choices[0]
    args = [site["id"],ref["pc"],ref["target"]["id"],fn["id"]]
    original = ref["expression"]
    replacement = ["call",fn["id"],[[inputs[0]["id"],original]]]
    evidence = {"event":seq,"statement":site,"pc":ref["pc"],"function":ref["target"],"adapter":name(fn),
                "adapterId":fn["id"],"callerCaptureSha256":packet["captureSha256"]}
    for param in inputs[1:]:
        source = assigned[param["id"]]
        matches = [b for b in ref["bindings"] if source in (b["id"],b["name"])]
        if len(matches)!=1:
            raise ValueError("호출 위치에서 해당 값 선언 하나를 확인할 수 없습니다. "+source)
        binding = matches[0]
        if binding["type"]!=param["attributes"]["type"]:
            raise ValueError("호출 위치의 값과 추가 입력의 자료형이 다릅니다. "+source)
        args.append(binding["id"])
        replacement[2].append([param["id"],["ref",binding["id"]]])
        evidence.setdefault("bindings",[]).append({"parameter":param["attributes"]["name"],
                                                  "parameterId":param["id"],"source":binding})
    return args, original, replacement, evidence


class InputSnapshots:
    def __init__(self, work):
        self.work = work
        self.files = {}
        self.paths = {}

    def options(self, arguments, entry, channel_bytes, chunk_bytes):
        options, bindings = [], []
        if entry is not None:
            if not isinstance(entry, str) or not entry or entry.startswith("--"):
                raise ValueError("시작 함수 이름을 확인하세요.")
            options.append(entry)
        for kind, item in arguments:
            if kind == "value" and isinstance(item, str):
                options.extend(("--arg", item))
                bindings.append({"value":item})
            elif kind == "file":
                path = Path(item).resolve()
                if path not in self.paths:
                    info = path.stat()
                    identity = info.st_dev, info.st_ino
                    if identity not in self.files:
                        slot = len(self.files)
                        dest = self.work / f"input-{slot}.bin"
                        shutil.copyfile(path, dest)
                        self.files[identity] = dest, {"slot":slot,"sha256":file_hash(dest)}
                    self.paths[path] = self.files[identity]
                dest, binding = self.paths[path]
                options.extend(("--read-file", dest))
                bindings.append(binding)
            else:
                raise ValueError("입력마다 값 또는 파일을 지정하세요.")
        for name, value in (("--channel-bytes",channel_bytes),("--chunk-bytes",chunk_bytes)):
            if value is not None:
                if type(value) is not int or value < 0:
                    raise ValueError("실행 예산은 0 이상의 정수로 지정하세요.")
                options.extend((name, str(value)))
        return options, bindings


def case_list(path, files):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("시험 조건에 중복된 필드가 있습니다.")
        return obj
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if (not isinstance(data, dict) or set(data) != {"format","cases"} or data["format"] != "omnis-review-cases/1"
            or not isinstance(data["cases"], list) or not data["cases"]):
        raise ValueError("하나 이상의 입력을 담은 omnis-review-cases/1 시험표가 필요합니다.")
    names = set()
    for case in data["cases"]:
        if (not isinstance(case, dict) or set(case) - {"name","args","expect","entry","channelBytes","chunkBytes"}
                or not {"name","args","expect"} <= case.keys()):
            raise ValueError("시험마다 이름·인자·기대 결과를 지정하세요.")
        name = case["name"]
        if isinstance(name, str):
            name = unicodedata.normalize("NFC",name)
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("각 시험에 다른 이름이 필요합니다.")
        case["name"] = name
        names.add(name)
        arguments = []
        if not isinstance(case["args"], list):
            raise ValueError("시험 인자를 선언 순서의 배열로 적으세요.")
        for arg in case["args"]:
            if isinstance(arg, dict) and set(arg)=={"value"} and isinstance(arg["value"], str):
                arguments.append(("value",arg["value"]))
            elif (isinstance(arg, dict) and set(arg)=={"file"} and type(arg["file"]) is int
                  and 0 <= arg["file"] < len(files)):
                arguments.append(("file",files[arg["file"]]))
            else:
                raise ValueError("값 또는 --case-file로 전달한 파일의 순번이 필요합니다.")
        expect = case["expect"]
        if not isinstance(expect, dict) or set(expect)!={"single","shared"}:
            expect = {"single":expect,"shared":expect}
        for rule in expect.values():
            exact = isinstance(rule,dict) and set(rule)=={"result"} and isinstance(rule["result"],dict) and "type" in rule["result"]
            if rule not in ("selected", "unchanged") and not exact:
                raise ValueError("기대 결과에는 selected, unchanged 또는 자료형을 포함한 result를 지정하세요.")
        yield case, arguments, expect


def compare_result(before, after, member, old, new, scope, rule, *, explain_failure=False):
    changes = list(differences(before, after))
    known = all(c["state"]=="changed" for c in changes)
    try:
        keys, prior = locate(before, member)
        selected = locate(after, member)[1]
        target = prior == {"type":"integer","value":old} and selected == {"type":"integer","value":str(new)}
    except (KeyError, IndexError, ValueError):
        keys, prior, target = None, None, False
    isolated = (target and len(changes)==1 and changes[0]["path"]==keys and changes[0].get("before")==prior
                and changes[0].get("after")==selected)
    if rule == "unchanged":
        ok = not changes
    elif rule == "selected":
        ok = target
    else:
        ok = seal(after) == seal(rule["result"])
    available = known and ok and (scope!="single" or not changes or isolated)
    result = {"available":available,"changedCount":sum(c["state"]=="changed" for c in changes),
              "unverifiedCount":sum(c["state"]=="unverified" for c in changes),
              "differences":changes,"resultSha256":seal(after)}
    if explain_failure and not available:
        unexpected = next((c for c in changes if c["path"]!=keys), None)
        if not known:
            result["reason"] = "반환값에 실행 사이의 동일성을 확인할 수 없는 값이 있습니다."
        elif rule=="unchanged" and changes:
            result.update(reason="보존하기로 한 반환값이 달라졌습니다.",witness=changes[0])
        elif scope=="single" and unexpected:
            result.update(reason="선택한 칸 밖에서도 반환값이 달라졌습니다.",witness=unexpected)
        elif rule=="selected" and not target:
            result["reason"] = "선택한 칸에서 지정한 옛값과 새 값을 확인할 수 없습니다."
        else:
            result["reason"] = "이 입력에서 기대한 반환값 또는 수정 범위와 다릅니다."
    return result


def review(capture, package, member, new, *, exe=EXE, entry=None, inputs=(), channel_bytes=None,
           chunk_bytes=None, digest=None, limit=8, publish=None, ticket=None, out=None,
           arguments=(), cases=None, case_files=(), call_adapter=None, call_event=None, call_args=(),
           primary_expect="selected", file_effects="auto", file_order=None):
    if file_effects not in ("auto","preserve","returns-only"):
        raise ValueError("파일 동작의 검사 방식을 확인하세요.")
    if file_order is not None and file_effects!="auto":
        raise ValueError("지정 순서와 다른 파일 검사 방식을 동시에 지정할 수 없습니다.")
    if type(new) is not int or type(limit) is not int or limit < 0 or not member:
        raise ValueError("고칠 정수, 결과 경로, 0 이상의 표시 개수를 지정하세요.")
    if call_event is not None and (not call_adapter or type(call_event) is not int or call_event<1):
        raise ValueError("호출 사건은 적용 함수와 함께 지정하세요.")
    if call_args and not call_adapter:
        raise ValueError("추가 인자에는 적용할 함수도 지정하세요.")
    if primary_expect not in ("selected","unchanged") or (primary_expect=="unchanged" and cases is None):
        raise ValueError("첫 결과를 보존할 때는 실제로 바뀌어야 하는 입력을 시험표에 넣으세요.")
    recording = Path(capture)
    source = Path(package)
    if any(v is not None for v in (publish, ticket, out)):
        if publish not in ("single", "shared") or not ticket or out is None:
            raise ValueError("후보를 저장하려면 범위·검토 지문·새 파일을 함께 지정하세요.")
        if Path(out).exists() or Path(out).resolve() in (source.resolve(), recording.resolve()):
            raise ValueError("후보를 저장할 새 경로가 필요합니다.")
    original = source.read_bytes()
    with recording.open("rb") as stream:
        packet = explain(stream, digest=digest, member_path=member)
    document = json.loads(original)
    revision = document["revision"]
    if fingerprint(original)!=packet["artifactSha256"]:
        raise ValueError("출처 기록과 정규 패키지의 지문이 다릅니다.")
    if revision!=packet.get("packageRevision"):
        raise ValueError("정규 패키지의 기준 판본이 맞지 않습니다.")
    if "root" not in packet or not all(m["state"]=="value" for m in packet.get("selectedMembers",[])):
        raise ValueError("실행 결과에서 정수가 든 칸 하나를 선택하세요.")
    try:
        origin = constant_origin(packet, original)
    except ValueError:
        if not call_adapter:
            raise
        origin = None
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        base = work / "base.ons"
        base.write_bytes(original)
        snapshots = InputSnapshots(work)
        if inputs and arguments or case_files and cases is None:
            raise ValueError("입력 인자의 순서와 추가 시험표를 확인하세요.")
        options, bindings = snapshots.options(arguments or [("file",f) for f in inputs],entry,channel_bytes,chunk_bytes)
        flags = ["--members", *(["--call-sites"] if "callers" in packet else [])]
        if fingerprint(run(exe, "trace-operands", base, *flags, *options)) != packet["captureSha256"]:
            raise ValueError("지정한 시작 함수와 입력으로 같은 실행 기록을 재현하지 못했습니다.")
        scenarios = []
        for case, args, expect in case_list(cases, case_files) if cases is not None else ():
            start = case.get("entry",entry)
            channel = case.get("channelBytes",channel_bytes)
            chunk = case.get("chunkBytes",chunk_bytes)
            opts, bound = snapshots.options(args,start,channel,chunk)
            spec = {"name":case["name"],"entry":start,"channelBytes":channel,"chunkBytes":chunk,
                    "inputs":bound,"expect":expect}
            scenarios.append((spec,opts))
        has_files=bool(snapshots.files)
        order_rules = (read_order_contract(file_order,revision,{spec["name"] for spec,_ in scenarios})
                       if file_order is not None else {})
        preserve_files=bool(order_rules) or file_effects=="preserve" or (file_effects=="auto" and has_files)
        before,primary_files=observe(exe,base,revision,options,preserve_files)
        primary_order = specified_order(primary_files,order_rules[None]) if None in order_rules else None
        keys, current = locate(before, member)
        if current.get("type")!="integer" or (origin is not None and current.get("value")!=origin["value"]):
            raise ValueError("선택한 반환값이 관찰한 정수와 다릅니다.")
        old = current["value"]
        if int(old) == new:
            raise ValueError("옛값과 새 값이 같습니다.")
        commands, expected, results, candidates = {}, {}, {}, {}
        caller = None
        if call_adapter:
            extended = packet
            if "callers" not in packet:
                capture3 = run(exe,"trace-operands",base,"--members","--call-sites",*options)
                extended = explain(io.BytesIO(capture3),member_path=member)
                if any(extended[k]!=packet[k] for k in ("artifactSha256","packageRevision","root","steps","selectedMembers")):
                    raise ValueError("호출 위치를 펼친 실행과 기존 실행의 값 전달 경로가 다릅니다.")
            args, expr, wrapped, caller = caller_edit(extended,document,exe,base,call_adapter,call_event,call_args)
            commands["single"] = ("wrap-call",args)
            expected["single"] = expr
        declaration = origin["statement"]["id"] if origin else caller["function"]["id"]
        impact = json.loads(run(exe, "impact", base, declaration))
        if impact["revision"] != revision or impact["selected"]["id"] != declaration:
            raise ValueError("정적 사용처의 기준 선언이 다릅니다.")
        if origin:
            commands["shared"] = ("patch", [declaration, "value", str(new)])
            expected["shared"] = ["integer", old]
        else:
            results["shared"] = {"available":False,"reason":"이 계산에는 직접 확인한 정수 상수 선언이 없습니다."}
        # Use the nearest source read on the selected value's copy chain.
        for row in (() if call_adapter else direct_value_chain(packet)):
            if row[1] != "read":
                continue
            site = packet["sites"][str(row[2])]
            if site["unit"] != 0 or not site.get("id"):
                continue
            try:
                ref = json.loads(run(exe, "read-at-pc", base, site["id"], row[3]))
            except ValueError:
                continue
            if (ref["revision"] == revision and ref["type"] == "integer" and
                    ref["statement"] == site["id"] and ref["pc"] == row[3]):
                uid = ref["target"]["id"]
                commands["single"] = ("replace-read-int", [site["id"], ref["index"], uid, str(new)])
                expected["single"] = ["ref", uid]
                break
        if "single" not in commands:
            results["single"] = {"available": False, "reason": "이 값에 대응하는 정수 읽기를 찾지 못했습니다."}
        for scope, (operation, args) in commands.items():
            dest = work / (scope + ".ons")
            try:
                reply = run(exe, operation, base, revision, dest, *args).decode().strip()
                checked = (verify_substitution(base,dest,args[0],expected[scope],wrapped) if operation=="wrap-call"
                           else verify_structure(base,dest,args[0],expected[scope],new))
                if reply != checked:
                    raise ValueError("구조 편집 영수증의 판본이 다릅니다.")
                candidates[scope] = (dest,checked)
                after,files = observe(exe,dest,checked,options,preserve_files)
                result = compare_result(before,after,member,old,new,scope,primary_expect,
                                        explain_failure=primary_expect=="unchanged")
                result.update(revision=checked,operation=[operation,*args])
                check_file_effects(result,primary_files,files,primary_order)
                if not result["available"]:
                    result.setdefault("reason","관찰한 반환값에서 이 변경 범위와 새 값을 확인할 수 없습니다.")
            except (ValueError, subprocess.TimeoutExpired) as error:
                result = {"available": False, "reason": str(error) if isinstance(error, ValueError) else "실행 시간 초과"}
            results[scope] = result
        # Reuse the two verified packages. Only one additional input's full
        # result trees are needed at a time, even with many fixtures.
        case_hashes = {scope:[] for scope in candidates}
        def entry_name(value):
            if value is not None:
                return unicodedata.normalize("NFC",value)
            return next((n["attributes"]["name"] for n in document["nodes"]
                         if n["kind"]=="function" and not n["attributes"].get("module")
                         and n["attributes"]["name"] in ("main","주함수")),None)
        for spec, opts in scenarios:
            try:
                root,case_files_observed = observe(exe,base,revision,opts,preserve_files)
                case_order = (specified_order(case_files_observed,order_rules[spec["name"]])
                              if spec["name"] in order_rules else None)
            except (ValueError,subprocess.TimeoutExpired) as error:
                reason = str(error) if isinstance(error,ValueError) else "실행 시간 초과"
                raise ValueError(f"{spec['name']} 시험의 기준 실행을 확인하지 못했습니다 ({reason}).") from error
            spec["resultSha256"] = seal(root)
            for scope, (dest,checked) in candidates.items():
                result = results[scope]
                try:
                    observed,files = observe(exe,dest,checked,opts,preserve_files)
                    detail = compare_result(root,observed,member,old,new,scope,spec["expect"][scope],explain_failure=True)
                    check_file_effects(detail,case_files_observed,files,case_order)
                except (ValueError,subprocess.TimeoutExpired) as error:
                    detail = {"available":False,"reason":str(error) if isinstance(error,ValueError) else "실행 시간 초과"}
                detail["name"] = spec["name"]
                if (primary_expect=="unchanged" and detail["available"] and entry_name(entry)==entry_name(spec["entry"])
                        and any(c["path"]==keys and c.get("before")==current
                                and c.get("after")=={"type":"integer","value":str(new)}
                                for c in detail["differences"])):
                    result.setdefault("appliedIn",spec["name"])
                case_hashes[scope].append(seal(detail))
                if "differences" in detail:
                    detail["differences"] = detail["differences"][:limit]
                result.setdefault("cases",[]).append(detail)
                if not detail["available"]:
                    result["available"] = False
                    result.setdefault("reason","추가 입력의 기대 결과를 충족하지 못했습니다.")
        if primary_expect=="unchanged":
            for result in results.values():
                if result["available"] and "appliedIn" not in result:
                    result.update(available=False,reason="같은 시작 함수의 추가 입력에서 선택한 칸의 옛값이 새 값으로 바뀐 사례가 필요합니다.")
        context = {"format": "omnis-member-edit-review/1", "runtime": file_hash(exe),
                   "base": revision, "artifactSha256": packet["artifactSha256"], "captureSha256": packet["captureSha256"],
                   "entry": entry, "inputs": bindings, "channelBytes": channel_bytes, "chunkBytes": chunk_bytes,
                   "path": keys, "old": old, "new": str(new), "resultSha256": seal(before),
                   "impact": impact, "choices": results}
        if caller is not None:
            context.update(format="omnis-member-edit-review/3",caller=caller)
        if scenarios:
            context.update(format="omnis-member-edit-review/3" if caller else "omnis-member-edit-review/2",
                           cases=[spec for spec,_ in scenarios])
        if primary_expect=="unchanged" or call_args:
            context["format"]="omnis-member-edit-review/4"
            context["primaryExpect"]=primary_expect
        if preserve_files or file_effects=="returns-only":
            context.update(format="omnis-member-edit-review/5",fileEffectsPolicy="preserve" if preserve_files else "returns-only")
        if order_rules:
            contract = {"format":"omnis-file-order/1","baseRevision":revision}
            if None in order_rules:
                contract["primary"] = order_rules[None]
            named = {k:v for k,v in order_rules.items() if k is not None}
            if named:
                contract["cases"] = named
            context.update(format="omnis-member-edit-review/6",fileEffectsPolicy="specified-order",fileOrder=contract)
        if scenarios:
            sealed_choices = {s:{**r,"cases":case_hashes[s]} if s in candidates else r for s,r in results.items()}
            reviewed = seal({**context,"choices":sealed_choices})
        else:
            reviewed = seal(context)
        if publish is not None:
            if reviewed != ticket or not results[publish]["available"]:
                raise ValueError("검토한 조건과 다르거나 해당 범위의 후보를 저장할 수 없습니다.")
            if file_hash(source) != packet["artifactSha256"]:
                raise ValueError("검토 중에 원본 패키지가 바뀌었습니다.")
            op, args = commands[publish]
            receipt = run(exe, op, source, revision, out, *args).decode().strip()
            if receipt != results[publish]["revision"] or file_hash(out) != file_hash(work / (publish + ".ons")):
                raise ValueError("저장된 후보와 검토한 후보가 다릅니다.")
        # Hash the complete review; the display limit only changes the reply.
        for result in results.values():
            if "differences" in result:
                result["differences"] = result["differences"][:limit]
        context["impact"] = {"selected": impact["selected"], "directUseCount": len(impact["directUses"]),
                             "directUses": impact["directUses"][:limit], "affectedRootCount": len(impact["affectedRoots"]),
                             "affectedRoots": impact["affectedRoots"][:limit]}
        context["review"] = reviewed
        if scenarios:
            context["displayLimit"] = limit
        if publish is not None:
            context["published"] = publish
        return context


def overview(report):
    """A short view backed by the same complete, replayable review."""
    if "published" in report:
        chosen = report["choices"][report["published"]]
        receipt = {"review": report["review"], "published": report["published"], "revision": chosen["revision"],
                   "changedCount": chosen["changedCount"]}
        if "cases" in report:
            receipt["additionalCasesPassed"] = len(chosen["cases"])
        if "primaryExpect" in report:
            receipt["primaryExpect"] = report["primaryExpect"]
        if "appliedIn" in chosen:
            receipt["appliedIn"] = chosen["appliedIn"]
        if "fileEffectsPolicy" in report:
            receipt["fileEffectsPolicy"]=report["fileEffectsPolicy"]
        return receipt
    answer = {"review": report["review"], "path": report["path"], "old": report["old"], "new": report["new"],
              "declaration": report["impact"]["selected"]["path"],
              "staticUseStatements": report["impact"]["directUseCount"], "choices": {}}
    if "primaryExpect" in report:
        answer["primaryExpect"] = report["primaryExpect"]
    if "fileEffectsPolicy" in report:
        answer["fileEffectsPolicy"]=report["fileEffectsPolicy"]
    for scope, choice in report["choices"].items():
        brief = {"available": choice["available"]}
        if "appliedIn" in choice:
            brief["appliedIn"] = choice["appliedIn"]
        if "differences" in choice:
            brief["changed"] = choice["changedCount"]
            brief["unverified"] = choice["unverifiedCount"]
            brief["preview"] = []
            for change in choice["differences"]:
                if change["state"] == "unverified":
                    brief["preview"].append([change["path"], {"state": "unverified"}])
                else:
                    a, b = change["before"], change["after"]
                    if a["type"] == b["type"] == "integer":
                        brief["preview"].append([change["path"], a["value"], b["value"]])
                    else:
                        brief["preview"].append([change["path"], a, b])
        if "reason" in choice:
            brief["reason"] = choice["reason"]
        if "fileEffects" in choice:
            brief["fileEffects"]={k:v for k,v in choice["fileEffects"].items() if not k.endswith("Sha256")}
        if "fileOrder" in choice:
            brief["fileOrder"]={k:v for k,v in choice["fileOrder"].items() if k not in ("expectedSha256","firstMismatch")}
        if "cases" in report:
            observed = choice.get("cases",[])
            failed = [c for c in observed if not c["available"]]
            shown = failed[:report["displayLimit"]]
            brief["cases"] = {"tested":len(observed),"required":len(report["cases"]),
                              "failedCount":len(failed),"failed":[c["name"] for c in shown]}
            if shown:
                first = shown[0]
                brief["cases"]["firstFailure"] = {key:first[key] for key in ("name","reason","witness") if key in first}
                if "fileOrder" in first:
                    if first["fileOrder"]["state"]=="mismatch":
                        brief["cases"]["firstFailure"]["fileOrderMismatch"]=first["fileOrder"]["firstMismatch"]
                elif "fileEffects" in first and first["fileEffects"]["state"]=="changed":
                    brief["cases"]["firstFailure"]["fileEffectDifference"]=first["fileEffects"]["firstDifference"]
        answer["choices"][scope] = brief
    if "caller" in report:
        c = report["caller"]
        answer["caller"] = {"event":c["event"],"statement":c["statement"]["path"],
                            "function":c["function"]["name"],"adapter":c["adapter"]}
        if "bindings" in c:
            answer["caller"]["bindings"] = {b["parameter"]:b["source"]["name"] for b in c["bindings"]}
    return answer


def case_view(report, name):
    name = unicodedata.normalize("NFC",name)
    for i, spec in enumerate(report.get("cases", ())):
        if spec["name"]==name:
            outcomes = {scope:choice["cases"][i] if "cases" in choice else
                        {"available":False,"reason":choice["reason"]} for scope,choice in report["choices"].items()}
            return {"review":report["review"],"case":spec,"choices":outcomes}
    raise ValueError("시험표에서 지정한 이름을 찾지 못했습니다.")


def file_verdict(report, scope):
    policy=report.get("fileEffectsPolicy")
    if policy not in ("preserve","specified-order"):
        raise ValueError("파일 동작 판정을 보려면 보존 또는 지정 순서를 검사하세요.")
    chosen=report["choices"][scope]
    checks=[chosen,*chosen.get("cases",[])]
    required=1+len(report.get("cases",[]))
    evidence=[(i,r["fileEffects"]) for i,r in enumerate(checks) if "fileEffects" in r]
    answer={"review":report["review"],"scope":scope,"available":chosen["available"],
            "checkedInputs":len(evidence),"requiredInputs":required}
    for i,e in evidence:
        source={"kind":"case","name":checks[i]["name"]} if i else {"kind":"primary"}
        order=checks[i].get("fileOrder")
        if order is not None:
            if order["state"]=="matched":
                continue
            answer["fileEffects"]={k:v for k,v in order.items() if k not in ("expectedSha256","firstMismatch")}
            answer["fileEffects"]["input"]=source
            break
        if e["state"]=="changed":
            answer["fileEffects"]={**first_change(e),"input":source}
            break
    else:
        success_state="matched" if policy=="specified-order" else "preserved"
        answer["fileEffects"]={"state":success_state if len(evidence)==required else "unverified"}
    if policy=="specified-order":
        answer["fileEffectsPolicy"]=policy
    if "reason" in chosen:
        answer["reason"]=chosen["reason"]
    return answer


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="선택한 칸의 사용처와 공유 선언을 각각 고쳤을 때의 반환값을 비교합니다.")
    parser.add_argument("capture", type=Path)
    parser.add_argument("package", type=Path)
    parser.add_argument("--member", action="append", required=True)
    parser.add_argument("--new", type=int, required=True)
    parser.add_argument("--sha256", dest="digest")
    parser.add_argument("--entry")
    parser.add_argument("--read-file", dest="arguments", type=lambda s:("file",Path(s)), action="append")
    parser.add_argument("--arg", dest="arguments", type=lambda s:("value",s), action="append", help="시작 함수에 넘길 옴니스 값")
    parser.add_argument("--cases",type=Path,help="추가 입력과 기대 결과를 담은 시험표")
    parser.add_argument("--file-effects",choices=("auto","preserve","returns-only"),default="auto",
                        help="auto는 입력 파일이 있는 시험표 전체에서 파일 동작과 반환값을 함께 검사합니다")
    parser.add_argument("--file-order",type=Path,help="기준 판본의 입력별 파일 사건을 지정한 순서로 재배열하는 계약")
    parser.add_argument("--primary-expect",choices=("selected","unchanged"),default="selected",
                        help="기록한 입력에서 선택한 칸을 고칠지, 결과 전체를 보존할지 지정합니다")
    parser.add_argument("--call-adapter",help="한 칸 후보에서 호출 결과에 적용할 옴니스 함수")
    parser.add_argument("--call-arg",dest="call_args",action="append",nargs=2,default=[],metavar=("입력","호출자의값"),
                        help="적용 함수의 추가 입력을 호출 위치의 값 선언에 연결합니다")
    parser.add_argument("--call-event",type=lambda s:int(s.removeprefix("e")),help="정수 호출이 여러 단계이면 선택할 반환 사건")
    parser.add_argument("--case-file",dest="case_files",type=Path,action="append",default=[],help="시험표에서 순번으로 사용할 파일")
    parser.add_argument("--channel-bytes", type=int)
    parser.add_argument("--chunk-bytes", type=int)
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--publish", choices=("single", "shared"))
    parser.add_argument("--review", dest="ticket")
    parser.add_argument("--out", type=Path)
    display = parser.add_mutually_exclusive_group()
    display.add_argument("--details", action="store_true", help="판본·실행 지문·구조 편집 주소를 펼칩니다.")
    display.add_argument("--case", help="전체를 검증한 뒤 이 시험 하나의 결과를 펼칩니다.")
    display.add_argument("--file-verdict",choices=("single","shared"),help="범위 하나의 저장 가능 여부와 최초로 달라진 파일 동작")
    options = parser.parse_args()
    details = vars(options).pop("details")
    focus = vars(options).pop("case")
    verdict = vars(options).pop("file_verdict")
    if verdict and options.publish:
        parser.error("--file-verdict는 후보를 조회할 때 사용하세요.")
    if focus is not None and (options.publish is not None or options.cases is None):
        parser.error("--case는 --cases 시험표를 조회할 때 사용하세요.")
    try:
        result = review(**vars(options))
        if verdict:
            view=file_verdict(result,verdict)
        elif focus is not None:
            view=case_view(result,focus)
        else:
            view=result if details else overview(result)
        print(json.dumps(view, ensure_ascii=False, separators=(",", ":")))
    except (KeyError, IndexError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, str(error) + "\n")
