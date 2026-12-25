"""Read-only file examples for the checked editor. No file paths in reports."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
from typing import BinaryIO, NamedTuple
from unicodedata import normalize

from refactor_ops import Refusal, encode, require
from refactor_scope import absolute, indirect


@contextmanager
def read_only(path):
    """Keep ordinary writers and replacement out between independent runner invocations."""
    require(os.name == "nt", "E_PLATFORM 파일 비교에는 Windows의 읽기 공유가 필요합니다.")
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    try:
        # Reject UNC, devices, alternate streams and redirected names before opening.
        reserved = os.path.isreserved if hasattr(os.path, "isreserved") else lambda s: Path(s).is_reserved()
        require(len(path.drive) == 2 and kernel.GetDriveTypeW(path.anchor) in (2, 3, 6)
                and all(":" not in part and not part.endswith((" ", ".")) and not reserved(part)
                        for part in path.parts[1:])
                and not any(indirect(parent) for parent in reversed(path.parents))
                and not indirect(path) and path.is_file(),
                "E_FOLD_INPUT 연결 경로 없이 로컬 디스크의 일반 파일을 지정하세요.")
        # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT
        handle = create(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            kernel.CloseHandle(handle)
            raise
    except OSError as exc:
        raise Refusal(f"E_FOLD_INPUT 읽기 전용으로 파일을 확보하지 못했습니다. 오류 {exc.winerror}") from None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(info.st_ino and os.path.samestat(info, path.stat()) and not indirect(path),
                "E_FOLD_INPUT 열린 파일과 지정한 파일이 일치하지 않습니다.")
        yield stream


@dataclass
class Pinned:
    path: Path
    stream: BinaryIO
    size: int
    fingerprint: str
    identity: str

    @classmethod
    def open(cls, path, stack):
        stream = stack.enter_context(read_only(path))
        info = os.fstat(stream.fileno())
        key = sha256(encode([str(path), info.st_dev, info.st_ino])).hexdigest()
        return cls(path, stream, info.st_size, file_digest(stream, "sha256").hexdigest(), key)

    def check(self, *, contents=False):
        require(not any(indirect(p) for p in (self.path, *self.path.parents))
                and os.path.samestat(os.fstat(self.stream.fileno()), self.path.stat()),
                "E_STALE 비교할 입력 파일의 연결이 달라졌습니다.")
        if contents:
            self.stream.seek(0)
            require(file_digest(self.stream, "sha256").hexdigest() == self.fingerprint,
                    "E_STALE 비교할 입력 파일의 내용이 달라졌습니다.")

    def prefix(self, length):
        if length == self.size:
            return self.fingerprint
        self.stream.seek(0)
        result = sha256()
        while length:
            block = self.stream.read(min(length, 1 << 16))
            require(block, "E_STALE 비교할 입력 파일이 짧아졌습니다.")
            result.update(block)
            length -= len(block)
        return result.hexdigest()


class Table(NamedTuple):
    mode: str
    limit: int
    values: tuple[str, ...]

    def request_hash(self, entries):
        return sha256(b"".join(s.encode("utf8")+b"\0" for s in [*entries, *self.values])).hexdigest()

    def options(self):
        flags = ["--row-bytes", str(self.limit)]
        if self.mode == "tsv":
            flags.append("--tsv")
        for literal in self.values:
            flags.extend(("--arg", literal))
        return flags


class Stream(NamedTuple):
    values: tuple[str, ...]
    separator: str | None = None

    def request_hash(self, entries):
        request = "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in [*entries, *self.values])
        return sha256(request.encode()).hexdigest()

    def options(self):
        return [part for value in self.values for part in ("--arg", value)]


def specifications(args):
    for spec in args.fold_case:
        yield None, *spec, None
    for spec in args.app_fold_case:
        yield *spec, None
    for transform, local, others in ((False, args.rows_case, args.app_rows_case),
                                      (True, args.table_stream_case, args.app_table_stream_case)):
        for parts in [*((None, *spec) for spec in local), *others]:
            require(6 <= len(parts) <= 21 and parts[4] in ("csv", "tsv"),
                    "E_CASE 표 예시에 시작 처리 완료 csv|tsv 파일과 필요한 시작 인자(최대 15개)를 지정하세요.")
            app, start, step, finish, mode, filename, *values = parts
            spec = Stream(tuple(values), mode) if transform else Table(mode, args.row_bytes or 1048576, tuple(values))
            yield app, start, step, finish, filename, spec
    for parts in [*((None, *spec) for spec in args.stream_case), *args.app_stream_case]:
        require(5 <= len(parts) <= 21,
                "E_CASE 변환 예시에 시작 변환 완료 파일과 필요한 시작 인자(최대 16개)를 지정하세요.")
        app, start, step, finish, filename, *values = parts
        yield app, start, step, finish, filename, Stream(tuple(values))
    for parts in [*((None, *spec) for spec in args.multi_stream_case), *args.app_multi_stream_case]:
        require(len(parts) >= 7 and parts[4] in {str(n) for n in range(2, 15)},
                "E_CASE 다중 변환 예시에 시작 변환 완료 원본수(2~14) 파일들을 지정하세요.")
        app, start, step, finish, count, *tail = parts
        n = int(count)
        require(n <= len(tail) <= n+16, "E_CASE 다중 변환의 원본 수와 시작 인자 수를 확인하세요.")
        yield app, start, step, finish, tuple(tail[:n]), Stream(tuple(tail[n:]))


def pin_cases(args, stack):
    """One lifetime for all stages, including interactive review and final rename."""
    pins, cases, review = {}, [], []
    for number, (app, start, step, finish, filename, spec) in enumerate(specifications(args), 1):
        entries = [normalize("NFC", s) for s in (start, step, finish)]
        paths = filename if isinstance(filename, tuple) else (filename,)
        require(all(entries) and all(paths), "E_CASE 시작·누적·완료 함수와 파일을 지정하세요.")
        selected = []
        for name in paths:
            path = absolute(name)
            key = str(path)
            if key not in pins:
                try:
                    pins[key] = Pinned.open(path, stack)
                except Refusal as exc:
                    raise Refusal(f"{exc} (파일 예시 {number})") from None
            selected.append(pins[key])
        cases.append((app, entries, tuple(selected), spec))
        evidence = [[pin.identity, pin.size, pin.fingerprint] for pin in selected]
        review.append([app, entries, *evidence[0]] if len(paths) == 1 else [app, entries, evidence])
        if spec:
            review[-1].append(spec)
    args.fold_cases = cases
    args.fold_key = sha256(encode(review)).hexdigest() if review else None


def bind(args, main, resolve):
    cases = {}
    for app, entries, selected, spec in getattr(args, "fold_cases", []):
        name = main if app is None else resolve(app)
        cases.setdefault(name, []).append((entries, selected, spec))
    return cases


def check_inputs(cases):
    unique = {pin.identity: pin for rows in cases.values() for _, selected, _ in rows for pin in selected}
    for pin in unique.values():
        pin.check(contents=True)


def visible_fields(pairs):
    node = dict(pairs)
    require(len(pairs) == len(node) and node.get("opaque") is not True,
            "E_FOLD_RESULT 중복된 항목이나 내용을 확인할 수 없는 반환값이 있습니다.")
    return node


def valid_memory(test):
    require(test, "E_FOLD_RESULT 파일 실행 한도 또는 출력 포함 실행 최고치가 빠졌거나 다릅니다.")


def run_bytes(row, valid):
    limit, peak = row.get("runLimitBytes"), row.get("runPeakBytes")
    valid(type(limit) is int and type(peak) is int and 0 <= peak <= limit and 0 < limit <= 1 << 30)
    return limit, peak


def memory_sample(raw, valid):
    # Exactly one report from the runner. A warning or a second JSON
    # document on stderr must not be mistaken for a clean observation.
    try:
        row = json.loads(raw, object_pairs_hook=visible_fields)
    except ValueError:
        valid(False)
    valid(isinstance(row, dict) and row.get("format") == "omnis-memory/1" and row.get("split") is True
          and type(row.get("runsStarted")) is int and row["runsStarted"] == 1)
    return run_bytes(row, valid)


def check_result(data, size):
    root, phase = data.get("root"), data.get("phase")
    count, used = data.get("chunks"), data.get("bytesRead")
    require(data.get("format") == "omnis-fold-file/1" and isinstance(root, dict)
            and isinstance(root.get("type"), str) and root["type"].startswith("result<")
            and root.get("tag") in ("ok", "err") and isinstance(root.get("payload"), dict)
            and type(count) is int and type(used) is int and 0 <= used <= size
            and count == (used + 511) // 512
            and ((phase == "step" and root["tag"] == "err" and count and used == min(size, count * 512))
                 or (phase == "finish" and used == size)),
            "E_FOLD_RESULT 파일 실행의 단계·결과·읽은 길이를 확인할 수 없습니다.")


def fingerprint(s):
    return isinstance(s, str) and len(s) == 64 and all(c in "0123456789abcdef" for c in s)


def check_row_stream(plan, phase, status, pin, separator):
    rows, columns, used = plan["rows"], plan["columns"], plan["inputBytes"]
    require(plan["separator"] == separator and all(type(n) is int for n in (rows, columns, used))
            and 1 <= columns <= 4096 and 0 <= rows < used <= pin.size
            and ((phase == "finish" and used == pin.size)
                 or (status == "err" and ((phase == "start" and not rows and not plan["outputBytes"])
                                           or (phase == "step" and rows > 0))))
            and plan["inputSha256"] == pin.prefix(used)
            and plan["sourcePathSha256"] == sha256(str(pin.path).encode()).hexdigest(),
            "E_FOLD_RESULT 표 변환 단계·구분자·입력 범위가 다릅니다.")
    if status == "err":
        site = plan["failure"]
        require(isinstance(site, dict) and all(isinstance(site.get(k), str) and site[k] for k in ("file", "path"))
                and type(site.get("line")) is int and site["line"] >= 1
                and ("record" not in site if phase == "finish"
                     else type(site.get("record")) is int and site["record"] == rows + 1),
                "E_FOLD_RESULT 표 변환 실패 위치를 확인할 수 없습니다.")


def check_stream(data, selected, spec, entries, image_hash):
    phase, status, plan = data.get("phase"), data.get("status"), data.get("plan")
    single = len(selected) == 1
    selective = not single and isinstance(plan, dict) and plan.get("format") == "omnis-stream/3"
    source_keys = {"inputBytes", "inputSha256", "sourcePathSha256"}
    if selective:
        source_keys.add("chunks")
    keys = {"format", "imageSha256", "callSha256", "outputSha256", "outputBytes", "summary"}
    expected = "omnis-stream/3" if selective else "omnis-stream/1" if single else "omnis-stream/2"
    if spec.separator:
        expected = "omnis-rows-review/1"
        keys.update(("separator", "rows", "columns"))
        if status == "err":
            keys.add("failure")
    else:
        keys.add("chunks")
    require(set(data) == {"format", "phase", "status", "plan"} and data["format"] == "omnis-stream-review/1"
            and status in ("ok", "err") and isinstance(plan, dict)
            and set(plan) == (keys | (source_keys if single else {"inputs"}))
            and plan["format"] == expected and isinstance(plan["summary"], str),
            "E_FOLD_RESULT 변환 결과의 형식이 다르거나 확인표가 포함됐습니다.")
    output = plan["outputBytes"]
    require(type(output) is int and 0 <= output < 1 << 63 and fingerprint(plan["outputSha256"])
            and (output or plan["outputSha256"] == sha256(b"").hexdigest()),
            "E_FOLD_RESULT 변환 출력 길이·지문이 맞지 않습니다.")
    require(plan["imageSha256"] == image_hash and plan["callSha256"] == spec.request_hash(entries),
            "E_FOLD_RESULT 변환 프로그램·호출 조건이 다릅니다.")
    # Each run has to match its pinned image. Only the image itself may differ across edits.
    del plan["imageSha256"]
    if spec.separator:
        require(single, "E_FOLD_RESULT 표 변환에는 입력 하나가 필요합니다.")
        return check_row_stream(plan, phase, status, selected[0], spec.separator)
    inputs = [plan] if single else plan["inputs"]
    require(isinstance(inputs, list) and len(inputs) == len(selected)
            and all(isinstance(row, dict) and (single or set(row) == source_keys) for row in inputs),
            "E_FOLD_RESULT 입력 파일별 증거가 맞지 않습니다.")
    count = plan["chunks"]
    # Empty streams still issue one last chunk. A rejected chunk contributes no output.
    capacities = [max(1, (p.size + 511) // 512) for p in selected]
    total = sum(capacities) if selective else capacities[0]
    require(type(count) is int and count >= 0
            and ((phase == "finish" and count == total)
                 or (phase == "start" and status == "err" and count == output == 0)
                 or (phase == "step" and status == "err" and 1 <= count <= total and (count > 1 or not output))),
            "E_FOLD_RESULT 변환 단계와 조각 수가 맞지 않습니다.")
    counts = [row["chunks"] for row in inputs] if selective else [count]*len(inputs)
    require(all(type(n) is int and 0 <= n <= cap for n, cap in zip(counts, capacities))
            and (not selective or (sum(counts) == count and (not count or counts[0]))),
            "E_FOLD_RESULT 원본별 읽은 조각 수가 맞지 않습니다.")
    for pin, row, n in zip(selected, inputs, counts):
        used = min(pin.size, n * 512)
        require((selective or pin.size == selected[0].size) and type(row["inputBytes"]) is int and row["inputBytes"] == used
                and row["inputSha256"] == pin.prefix(used)
                and row["sourcePathSha256"] == sha256(str(pin.path).encode()).hexdigest(),
                "E_FOLD_RESULT 변환 입력의 순서·내용·길이가 다릅니다.")


def check_table(data, size, table, entries):
    review = data.get("review")
    root, phase = data.get("root"), data.get("phase")
    rows, columns = data.get("rows"), data.get("columns")
    used, reads = data.get("bytesConsumed"), data.get("reads")
    require(data.get("format") == "omnis-fold-rows/1" and isinstance(root, dict)
            and isinstance(root.get("type"), str) and root["type"].startswith("result<")
            and root.get("tag") in ("ok", "err") and isinstance(root.get("payload"), dict)
            and all(type(n) is int for n in (rows, columns, used, reads))
            and 1 <= columns <= 4096 and 0 <= rows < used <= size and 1 <= reads <= used
            and ((phase == "finish" and used == size)
                 or (root["tag"] == "err" and ((phase == "start" and not rows) or (phase == "step" and rows)))),
            "E_FOLD_RESULT 표 실행의 단계·행·열·결과·읽은 길이를 확인할 수 없습니다.")

    require(isinstance(review, dict) and review.get("format") == "omnis-row-review/1"
            and review.get("separator") == table.mode and review.get("requestSha256") == table.request_hash(entries)
            and type(review.get("rowBytes")) is int and review["rowBytes"] == table.limit
            and type(review.get("argumentCount")) is int and review["argumentCount"] == len(table.values)
            and type(review.get("cellUses")) is int and review["cellUses"] >= 0
            and all(fingerprint(review.get(k)) for k in ("headerSha256", "argumentsSha256",
                                                          "cellUsesSha256", "statesSha256")),
            "E_FOLD_RESULT 표의 실행 조건이나 칸·상태 비교 지문을 확인할 수 없습니다.")


def difference(old, new, path=""):
    """First differing field, without printing data supplied by the program."""
    if type(old) is not type(new):
        return path or "형식"
    if isinstance(old, dict):
        if list(old) != list(new):
            return (path + " 항목 또는 순서").strip()
        for key in old:
            found = difference(old[key], new[key], f"{path}.{key}" if path else key)
            if found:
                return found
    elif isinstance(old, list):
        if len(old) != len(new):
            return path + " 길이"
        for i, (left, right) in enumerate(zip(old, new)):
            found = difference(left, right, f"{path}[{i}]")
            if found:
                return found
    elif old != new:
        return path or "값"
    return None


def budgets(cases, run_limit):
    for entries, selected, spec in cases:
        yield entries, selected, spec, None
        if spec and run_limit is not None:
            yield entries, selected, spec, run_limit


def record_run(row, index, pins, limit, memory):
    # Keep evidence of the actual invocation separate from fields used
    # for comparison. An identical request still needs its own run.
    row["_checkedRun"] = (index, tuple(p.identity for p in pins), limit, memory[0] if memory else None)


def check_run(row, index, pins, limit, message):
    require(isinstance(row, dict), message)
    actual = row.get("runLimitBytes")
    require(("runLimitBytes" in row) == (limit is not None)
            and (limit is None or type(actual) is int)
            and row.pop("_checkedRun", None) == (index, tuple(p.identity for p in pins), limit, actual), message)


def check_coverage(cases, files, run_limit):
    """Match each completed invocation to its request. Never publish private pin identities."""
    message = "E_COVERAGE 요청한 파일 예시와 실행 기록이 다릅니다."
    requested = list(budgets(cases, run_limit))
    require(len(files) == len(requested), message)
    for index, (row, (entries, pins, spec, limit)) in enumerate(zip(files, requested)):
        check_run(row, index, pins, limit, message)
        require(row.get("entry") == entries[1] and row.get("callbacks") == entries, message)
        inputs = row.get("inputs", [row])
        require(isinstance(inputs, list) and len(inputs) == len(pins) and
                all(isinstance(r, dict) and type(r.get("inputBytes")) is int and r["inputBytes"] == p.size
                    and r.get("inputSha256") == p.fingerprint for r, p in zip(inputs, pins)), message)
        result = row.get("result")
        require(isinstance(result, dict), message)
        if isinstance(spec, Stream):
            plan = result.get("plan")
            require(isinstance(plan, dict) and plan.get("callSha256") == spec.request_hash(entries)
                    and plan.get("separator") == spec.separator, message)
            sources = plan.get("inputs", [plan])
            require(isinstance(sources, list) and len(sources) == len(pins) and
                    all(isinstance(r, dict) and r.get("sourcePathSha256") == sha256(str(p.path).encode()).hexdigest()
                        for r, p in zip(sources, pins)), message)
        elif isinstance(spec, Table):
            review = result.get("review")
            require(isinstance(review, dict) and review.get("requestSha256") == spec.request_hash(entries)
                    and review.get("separator") == spec.mode and review.get("rowBytes") == spec.limit, message)
        else:
            require(result.get("format") == "omnis-fold-file/1", message)


def execute(run, image, cases, measure, *, unbox=False, run_limit=None):
    results, samples, frequency = [], [], None
    with read_only(absolute(image)) as stream:
        image_hash = file_digest(stream, "sha256").hexdigest()
        for index, (entries, selected, spec, limit) in enumerate(budgets(cases, run_limit)):
            pin = selected[0]
            transform = isinstance(spec, Stream)
            driver = "plan-stream" if transform else "fold-rows" if spec else "fold-file"
            mode = ["--" + spec.separator] if transform and spec.separator else []
            command = [driver, image, *mode, *entries]
            for source in selected:
                command.extend(("--read-file", source.path))
            if transform:
                command.append("--review-stream")
            elif spec:
                command.extend(spec.options())
            if unbox:
                require(not spec and measure, "E_UNBOX 포장 생략 비교에는 파일 누적 측정이 필요합니다.")
                command.append("--unbox-inputs")

            memory = None

            def invoke(*options):
                nonlocal memory
                if transform:
                    options = (*options, *spec.options())
                for source in selected:
                    source.check()
                if limit is None:
                    raw = run(*command, *options)
                else:
                    raw, sample = run(*command, *options, review_limit=limit)
                    if memory is not None:
                        valid_memory(memory == sample)
                    memory = sample
                for source in selected:
                    source.check()
                reply = json.loads(raw, object_pairs_hook=visible_fields)
                require(isinstance(reply, dict), "E_FOLD_RESULT 파일 실행 결과가 없습니다.")
                return reply

            regular = invoke() if limit is not None and measure else None
            data = invoke("--usage") if measure else invoke()
            if not spec:
                check_result(data, pin.size)
            if measure:
                usage = data.pop("usage", None)
                require(isinstance(usage, dict) and (frequency is None or frequency == usage.get("ticksPerSecond")),
                        "E_USAGE 파일 실행 측정 기록을 확인할 수 없습니다.")
                frequency = usage.pop("ticksPerSecond", None)
                times = [usage.get(k) for k in ("startTicks", "readTicks", "stepTicks")]
                if data.get("phase") == "finish":
                    times.append(usage.get("finishTicks"))
                else:
                    require("finishTicks" in usage and usage["finishTicks"] is None,
                            "E_USAGE 마무리 단계까지 실행되지 않았습니다.")
                require(type(frequency) is int and frequency > 0 and all(type(t) is int and t >= 0 for t in times),
                        "E_USAGE 단계별 실행 시간이 없습니다.")
                samples.append(dict(usage, ticks=sum(times)))
                if regular is not None:
                    require(not difference(regular, data), "E_FOLD_RESULT 파일 측정 실행과 일반 실행 결과가 다릅니다.")
                    heap = usage.get("gcPeakBytes")
                    valid_memory(type(heap) is int and 0 <= heap <= memory[1])
                    samples[-1]["runPeakBytes"] = memory[1]
            if transform:
                check_stream(data, selected, spec, entries, image_hash)
            elif spec:
                traced = invoke("--review-rows")
                check_table(traced, pin.size, spec, entries)
                review = traced.pop("review")
                require(not difference(data, traced), "E_FOLD_RESULT 표 추적 실행과 일반 실행 결과가 다릅니다.")
                data["review"] = review
            # Include the full result tree (also for application errors), never timings.
            case = dict(entry=entries[1], callbacks=list(entries), result=data)
            if len(selected) == 1:
                case.update(inputBytes=pin.size, inputSha256=pin.fingerprint)
            else:
                case["inputs"] = [dict(inputBytes=p.size, inputSha256=p.fingerprint) for p in selected]
            if limit is None:
                unlimited = case.copy()
            else:
                field = difference(unlimited, case)
                require(not field, f"E_FOLD_RESULT 파일 기본 실행과 한도 {limit} 실행이 다릅니다 ({field}).")
                case["runLimitBytes"] = memory[0]
            record_run(case, index, selected, limit, memory)
            results.append(case)
        stream.seek(0)
        require(file_digest(stream, "sha256").hexdigest() == image_hash,
                "E_STALE 검사 도중 실행 파일이 바뀌었습니다.")
    return results, dict(ticksPerSecond=frequency, samples=samples,
                         imageSha256=image_hash, imageBytes=image.stat().st_size)
