"""Exercise independent processes through the actual pipe and packet interfaces."""
from contextlib import ExitStack
import json
import os
from queue import Empty, Queue
import socket
from subprocess import PIPE, Popen
from threading import Thread
from time import monotonic, sleep

from check_storage import command


class Child:
    def __init__(self, args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("OMNIS_STORE_")}
        self.proc = Popen(args, env=env, stdin=PIPE, stdout=PIPE, stderr=PIPE)
        self.lines = Queue()
        self.reader = Thread(target=self.pump, daemon=True)
        self.reader.start()

    def pump(self):
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def answer(self):
        try:
            line = self.lines.get(timeout=15)
        except Empty:
            raise AssertionError("replica timeout") from None
        if line is None:
            raise AssertionError(self.proc.stderr.read())
        return json.loads(line)

    def send(self, text):
        self.proc.stdin.write(text.encode() + b"\n")
        self.proc.stdin.flush()

    def stop(self, crash):
        p = self.proc
        try:
            if not crash and p.poll() is None:
                self.send("quit")
                assert p.wait(8) == 0, p.stderr.read()
        finally:
            if p.poll() is None:
                p.kill()
            p.wait(8)
            self.reader.join(8)
            for stream in (p.stdin, p.stdout, p.stderr):
                stream.close()


class Cluster(ExitStack):
    def __init__(self, directory, home, n=3, manual=False):
        super().__init__()
        self.exe = directory/("omnis-replica-test.exe" if manual else "omnis-replica.exe")
        self.mode = "manual" if manual else "serve"
        home.mkdir()
        self.config = home/"비공개.omcluster"
        self.children = {}
        self.db = {i: home/f"{i}.odb" for i in range(1, n+1)}
        with ExitStack() as handles:
            addresses = []
            for _ in self.db:
                sock = handles.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                sock.bind(("127.0.0.1", 0))
                addresses.append(f"127.0.0.1:{sock.getsockname()[1]}")
            command([self.exe, "config", self.config, *addresses])
            for i, path in self.db.items():
                command([self.exe, "init", path, self.config, i])
        try:
            for i in self.db:
                self.start(i)
        except BaseException:
            self.close()
            raise

    def args(self, i):
        return [self.exe, self.mode, self.db[i], self.config]

    def start(self, i):
        assert i not in self.children
        p = self.children[i] = Child(self.args(i))
        self.callback(self.close_child, i, p)
        if self.mode == "serve":
            assert p.answer()["node"] == i

    def close_child(self, i, p):
        if self.children.get(i) is p:
            self.children.pop(i).stop(False)

    def crash(self, i):
        self.children.pop(i).stop(True)

    def restart(self, i):
        self.crash(i)
        self.start(i)

    def call(self, i, text):
        child = self.children[i]
        child.send(text)
        if self.mode == "serve":
            return child.answer()
        batch = []
        while True:
            msg = child.answer()
            if "done" in msg:
                return batch
            batch.append(msg)

    def elect_live(self):
        until = monotonic()+20
        while monotonic() < until:
            states = [self.call(i, "status") for i in self.children]
            leaders = [s for s in states if s["role"] == "leader" and s["committed"]]
            if len(leaders) == 1:
                i = leaders[0]["node"]
                if all(s["leader"] == i and s["term"] == leaders[0]["term"] for s in states):
                    if self.call(i, "read _probe")["ok"]:
                        return i
            sleep(.05)
        raise AssertionError(states)

    def live(self, text):
        # No blind resubmission on timeout. Test retries are explicit.
        result = self.call(self.leader, text)
        assert result["ok"], (text, result)
        return result

    def restored(self, key, index):
        until = monotonic()+15
        while monotonic() < until:
            states = [self.call(i, "stale "+key) for i in self.children]
            if all(s["index"] == index for s in states):
                assert len({s["hex"] for s in states}) == 1
                return
            sleep(.04)
        raise AssertionError(states)


class Lab(Cluster):
    """No clock or socket in manual mode. Relay only messages the nodes issued."""
    def __init__(self, directory, home, n=3):
        super().__init__(directory, home, n, True)

    def one(self, i, text="status"):
        result, = self.call(i, text)
        return result

    def deliver(self, packet):
        return self.call(packet["to"], "deliver "+packet["packet"])

    def drain(self, messages, group=None):
        pending = list(messages)
        replies = []
        for _ in range(2000):
            if not pending:
                return replies
            envelope = pending.pop(0)
            if "packet" not in envelope:
                replies.append(envelope)
            elif group is None or envelope["to"] in group:
                pending.extend(self.deliver(envelope))
        raise AssertionError("unexpected traffic loop")

    def begin(self, i, group=None):
        assert not self.drain(self.call(i, "elect"), group)
        state = self.one(i)
        assert state["role"] == "leader" and state["committed"] == state["last"]
        return state["last"]

    def finish(self, i, text, group=None):
        result, = self.drain(self.call(i, text), group)
        return result

    def prefix(self, expected):
        logs = [self.one(i, "log")["log"] for i in self.db]
        assert all(log == logs[0] for log in logs)
        assert [int(item[1]) for item in logs[0]] == expected
        assert all(self.one(i)["committed"] == len(expected) for i in self.db)


def select(messages, to):
    packet, = (m for m in messages if m.get("to") == to)
    return packet
