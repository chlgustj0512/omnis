"""Read task events once and retain the exact canonical order of each independent history."""
from collections import OrderedDict
from contextlib import contextmanager
from hashlib import sha256
from itertools import zip_longest
import json
from struct import Struct
import subprocess
from tempfile import TemporaryFile
from threading import Timer

from refactor_ops import encode, require

try:
    import zlib
except ImportError:
    zlib = None  # Compression changes only private scratch storage.


@contextmanager
def capture(cmd, timeout=90):
    """The subprocess must exit cleanly even after emitting a complete result."""
    with TemporaryFile() as errors, subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors) as proc:
        expired = False

        def expire():
            nonlocal expired
            if proc.poll() is None:
                expired = True
                proc.kill()

        deadline = Timer(timeout, expire)
        deadline.start()
        try:
            yield proc.stdout
            status = proc.wait()
            require(not expired,
                    "E_TASK_RESULT 작업 기록 실행 시간을 넘었습니다.")
            errors.seek(0)
            error = errors.read(8192)
            require(not status and not error,
                    "E_CHECK 작업 기록 실행 중단\n" + error.decode("utf8", errors="replace").strip())
        finally:
            deadline.cancel()
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            deadline.join()


# Store only normalized observations. Paths, input data and the printed return
# value do not belong in this file. Negative length marks a compressed page.
PAGE = Struct("<qi")


def intact(test):
    require(test, "E_TASK_RESULT 작업 기록의 임시 저장 내용을 다시 확인할 수 없습니다.")


class Journal:
    """One shared cache and at most one temporary file per reviewed execution.
    Forward links keep the page index out of memory, even for a long-lived reader.
    """
    def __init__(self, stack, limit=1024 * 1024, page=64 * 1024):
        self.stack = stack
        self.limit = limit
        self.page = page
        self.buffers = OrderedDict()
        self.size = 0
        self.file = None
        self.largest = 0
        self.compressed = zlib is not None

    def append(self, group, row):
        buf = self.buffers.get(group)
        if buf is None:
            buf = self.buffers[group] = bytearray()
        else:
            self.buffers.move_to_end(group)
        buf.extend(row)
        self.size += len(row)
        if len(buf) >= self.page:
            self.flush(group)
        while self.size > self.limit:
            self.flush(next(iter(self.buffers)))

    def flush(self, group):
        data = self.buffers.pop(group)
        self.size -= len(data)
        if self.file is None:
            self.file = self.stack.enter_context(TemporaryFile())
        self.largest = max(self.largest, len(data))
        length = len(data)
        if self.compressed and length >= 4096:
            packed = zlib.compress(data, 1)
            if len(packed) < length:
                data, length = packed, -len(packed)
        f = self.file
        offset = f.seek(0, 2)
        if group.last is None:
            group.first = offset
        else:
            f.seek(group.last)
            intact(f.write(PAGE.pack(offset, group.last_size)) == PAGE.size)
            f.seek(offset)
        intact(f.write(PAGE.pack(-1, length)) == PAGE.size)
        intact(f.write(data) == len(data))
        group.last, group.last_size = offset, length

    def pages(self, group):
        offset = group.first
        while offset is not None:
            self.file.seek(offset)
            header = self.file.read(PAGE.size)
            intact(len(header) == PAGE.size)
            link, length = PAGE.unpack(header)
            size = abs(length)
            intact(0 < size <= self.largest)
            intact((link == -1 and offset == group.last) or offset + PAGE.size + size <= link <= group.last)
            block = self.file.read(size)
            intact(len(block) == size)
            if length < 0:
                intact(self.compressed)
                reader = zlib.decompressobj()
                try:
                    block = reader.decompress(block, self.largest + 1)
                except zlib.error:
                    intact(False)
                intact(reader.eof and not reader.unused_data and len(block) <= self.largest)
            yield block
            offset = None if link == -1 else link
        if group in self.buffers:
            yield self.buffers[group]


class Group:
    def __init__(self, journal):
        self.journal = journal
        self.first = self.last = None
        self.check = sha256()

    def append(self, value):
        # A literal newline is escaped inside a JSON string.
        row = encode(value) + b"\n"
        self.check.update(row)
        self.journal.append(self, row)

    def pages(self):
        checked = sha256()
        for data in self.journal.pages(self):
            intact(data.endswith(b"\n"))
            checked.update(data)
            yield data
        intact(checked.digest() == self.check.digest())

    def lines(self):
        for block in self.pages():
            yield from block.splitlines()


def differences(left, right):
    """Both journals were verified in full. Decode only the first different pair."""
    if left and right and left.check.digest() == right.check.digest():
        return
    a = left.lines() if left else ()
    b = right.lines() if right else ()
    for i, (x, y) in enumerate(zip_longest(a, b), 1):
        if x != y:
            yield i, json.loads(x) if x else None, json.loads(y) if y else None
            return


class Groups(dict):
    def __init__(self, journal):
        super().__init__()
        self.journal = journal

    def __missing__(self, key):
        self[key] = group = Group(self.journal)
        return group

    def digest(self, project=None):
        """SHA-256 of encode(sorted(groups.items())), including its exact delimiters."""
        result = sha256(b"[")
        for i, key in enumerate(sorted(self)):
            result.update((b",[" if i else b"[") + encode(key) + b",[")
            pages = self[key].pages() if project is None else project(self[key])
            for j, data in enumerate(pages):
                if j:
                    result.update(b",")
                result.update(data[:-1].replace(b"\n", b","))
            result.update(b"]]")
        result.update(b"]")
        return result.hexdigest()
