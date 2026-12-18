"""Cross the old capture limit without dropping data, changing IDs or accepting a partial run."""
import argparse
from collections import defaultdict
from contextlib import ExitStack
from errno import ENOSPC
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_chunk_refactor import BUDGET, EXAMPLE, SINGLE, Pinned, Suite, counting_stream, digest, forms, inputs
from check_fold_refactor import reject
from check_refactor import Refusal, refactor, run
from refactor_ops import encode
import refactor_tasks
from refactor_trace import Groups, Journal, capture, differences


def refused(action, code="E_TASK_RESULT"):
    try:
        action()
    except Refusal as error:
        assert code in str(error), error
    else:
        raise AssertionError("incomplete or changed trace accepted")


def pages():
    with ExitStack() as stack:
        journal = Journal(stack, limit=400, page=100)
        groups = Groups(journal)
        other = Groups(journal)
        expected = defaultdict(list)
        assert groups.digest() == sha256(b"[]").hexdigest()
        for i in range(2000):
            name = f"node-{i % 17}"
            record = [i, {"n": None, "text": '줄\n"끝"\\', "empty": [], "b": i % 2 == 0}]
            expected[name].append(record)
            groups[name].append(record)
            other[name].append(record)
            assert journal.size <= journal.limit
        assert journal.file
        ordered = sha256(encode(sorted(expected.items()))).hexdigest()
        assert groups.digest() == other.digest() == ordered
        assert not list(differences(groups[name], other[name]))
        other[name].append(["extra"])
        assert list(differences(groups[name], other[name])) == [(len(expected[name]) + 1, None, ["extra"])]
        assert groups.digest() == ordered
        # A damaged page must not silently become another legal history.
        journal.file.truncate(21)
        refused(groups.digest)
    assert journal.file.closed

    # The optional codec must not affect the digest or be needed to read
    # a plain page. Both representations reject damaged payloads.
    large = {"nested": ["반복"] * 4096}
    for compressed in (False, True):
        with ExitStack() as stack:
            journal = Journal(stack, page=1024)
            journal.compressed = compressed and journal.compressed
            groups = Groups(journal)
            groups["a"].append(large)
            assert groups.digest() == sha256(encode([["a", [large]]])).hexdigest()
            f = journal.file
            if journal.compressed:
                assert f.seek(0, 2) < len(encode(large))
            f.seek(-3, 2)
            byte = f.read(1)[0]
            f.seek(-3, 2)
            f.write(bytes([byte ^ 1]))
            refused(groups.digest)


def wire(suite):
    exe, home = suite.exe, suite.home
    source = counting_stream(EXAMPLE.read_text("utf8"))
    _, _, image = forms(exe, home, "wire", source)
    data = home / "raw"
    data.write_bytes(inputs(8193))
    cmd = [exe, "audit-tasks", image, "--review-files"]
    tail = ["주함수", "--read-file", data, "--chunk-bytes", SINGLE]
    before = run(*cmd, *tail).encode()
    stream = run(*cmd, "--stream", *tail).encode()
    events = list(map(json.loads, stream.splitlines()))
    assert [r["sequence"] for r in events] == list(range(len(events)))
    assert [dict((k, v) for k, v in r.items() if k != "sequence") for r in events] == list(
        map(json.loads, before.splitlines()))
    run(*cmd, "--stream", "--stream", *tail, error="E_ARGUMENT")
    run(exe, "audit-tasks", image, "--usage-files", "--stream", *tail, error="E_ARGUMENT")
    with ExitStack() as stack:
        pinned = Pinned.open(data, stack)

        def verify(raw):
            return refactor_tasks.review(raw, digest(image), "주함수", ["file:src"], 32, BUDGET,
                                         False, pins={1: pinned}, chunk_bytes=SINGLE)

        assert verify(before) == verify(stream) == verify(capture([*cmd, "--stream", *map(str, tail)]))
        i, j = [n for n, r in enumerate(events) if r["event"] == "file-read" and r["state"] == "data"][:2]
        for corrupt in (events[:i] + events[i+1:], events[:i] + events[i:i+1] + events[i:],
                        events[:j] + [events[i]] + events[j+1:], events[:-1], events + [events[-1]],
                        [dict(events[0], sequence=False)] + events[1:],
                        events[:i] + [dict(events[i], reader=9001)] + events[i+1:],
                        events[:i] + [dict(events[i], offset=4000)] + events[i+1:]):
            refused(lambda: verify(b"\n".join(map(encode, corrupt))))
        # Output alone cannot authorize publication. Exercise a failed exit
        # and diagnostics written after the last otherwise valid record.
        saved = home / "events"
        saved.write_bytes(stream + b"\n")
        emit = "import sys;sys.stdout.buffer.write(open(sys.argv[1],'rb').read());"
        for suffix in ("sys.exit(2)", "sys.stderr.write('error')"):
            refused(lambda: verify(capture([sys.executable, "-c", emit + suffix, saved])), "E_CHECK")
        refused(lambda: verify(capture([sys.executable, "-c", "import time;time.sleep(10)"], timeout=0.1)))


def late_change(suite):
    # Two variants read exactly the same data. The last request is one
    # byte farther beyond EOF and must be attributed to that same site.
    home, exe = suite.home, suite.exe
    size = 65536
    content = home / "late.bin"
    content.write_bytes(bytes(range(256)) * 256)
    source = counting_stream(EXAMPLE.read_text("utf8"))
    at = "2-6-1-2-1-2-1-2-2"
    branch = (f"{at} 조건 값:(위치 = {size})\n{at}-1 참일때\n"
              f"{at}-1-1 바꾸기 대상:위치 값:위치 + 0\n{at}-2 거짓일때\n"
              f"{at}-2-1 바꾸기 대상:위치 값:위치\n")
    src, _, _ = forms(exe, home, "late", source.replace("2-7 반환", branch + "2-7 반환"))
    raw = src.read_bytes()
    wrong = raw.replace("위치 + 0".encode(), "위치 + 1".encode())
    assert wrong != raw
    other = home / "later.omni"
    other.write_bytes(wrong)
    for path in (src, other):
        assert run(exe, "run", path, "주함수", "--read-file", content, "--chunk-bytes", 112) == f"성공(성공({size}))"

    class MovedEnd(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after:
                (directory / app).write_bytes(wrong)
            super().build(directory, image, app, lock)

    args = [src, "extract", "보내기작업", "위치", "처음위치", "--task-case", "주함수", "file:in",
            "--task-file", "in", content, "--chunk-bytes", 112]
    reject(suite, MovedEnd, args, "E_TASK_CHANGE", "1026번째", "읽기 위치")

    class Damaged(Journal):
        def flush(self, group):
            super().flush(group)
            self.file.seek(group.last)
            self.file.write(b"\x00" * 12)

    with patch.object(refactor_tasks, "Journal", Damaged):
        reject(suite, refactor.Project, args, "E_TASK_RESULT", "임시 저장")
    with patch.object(Journal, "flush", side_effect=OSError(ENOSPC, "full")):
        reject(suite, refactor.Project, args, "E_TASK_IO")
    assert src.read_bytes() == raw


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    pages()
    with TemporaryDirectory() as tmp:
        suite = Suite(Path(tmp), args.exe.resolve(strict=True))
        wire(suite)
        late_change(suite)
    print("작업 기록 순차 검사 · 기존 지문, 누락·중복·다른 읽기표, 출력 뒤 실패·시간 초과, 뒤늦은 위치 차이와 임시 기록 손상 거절")
