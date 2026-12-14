"""Exercise schema changes on disk, through both the store and the Omnis VM."""
import argparse
import csv
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from check_storage import Checks, ROOT, command, digest

DATA = ROOT/"examples/data/migration"
OLD, NEW, SAMPLE = (DATA/n for n in ("기존.tsv", "변경.tsv", "회원.tsv"))
NEW_DATA = "2\t정민\t17\t정상\n10\t은별\t23\t정상\n109\t봄\t35\t정상\n".encode()
START = 1800000000
EXPIRE = START+86400


class Migration:
    def __init__(self, folder, exe, home):
        self.folder = folder
        self.vm = exe
        self.prod = folder/"omnis-migrate.exe"
        self.test = folder/"omnis-migrate-test.exe"
        self.raw = Checks(folder, home, False)
        self.denials = set()

    def file(self, data):
        dest = self.raw.fresh()
        dest.write_bytes(data.encode() if isinstance(data, str) else data)
        return dest

    def call(self, *args, error=None, now=None):
        env = {} if now is None else {"OMNIS_MIGRATE_TIME":str(now)}
        p = command([self.prod if now is None else self.test, *args], env, 2 if error else 0)
        if error:
            assert not p.stdout, (args, p.stdout)
            reply = json.loads(p.stderr)
            assert reply["error"] == error, (args, error, reply)
            self.denials.add(error)
            return reply
        assert not p.stderr, p.stderr
        return json.loads(p.stdout)

    def create(self, schema=OLD, data=SAMPLE):
        path = self.raw.fresh()
        meta = self.call("init", path, schema)
        assert meta == self.call("info", path) and not meta["rows"]
        if data:
            meta = self.call("write", path, schema, meta["token"], "처음", data)
            assert not meta["replayed"]
        return path

    def export(self, db, schema, view=False):
        dest = self.raw.fresh()
        self.call("view" if view else "export", db, schema, dest)
        return dest.read_bytes()

    def begin(self, db, schema=NEW, policy="archive"):
        original = digest(db)
        plan = self.call("plan", db, schema, policy, 1)
        assert digest(db) == original
        state = self.call("begin", db, schema, policy, 1, plan["job"])
        assert state["job"] == plan["job"]
        return state["job"]

    def sample(self):
        db = self.create()
        original = SAMPLE.read_bytes()
        initial = self.call("info", db)
        assert self.export(db, OLD) == original
        self.call("plan", db, NEW, "strict", 1, error="E_DROP_POLICY")
        self.call("plan", db, NEW, "archive", 0, error="E_NUMBER")
        plan = self.call("plan", db, NEW, "archive", 1)
        assert plan["dropIds"] == [3] and plan["convertedIds"] == [2]
        assert (plan["renamed"], plan["added"], plan["copyRows"]) == (1, 1, 3)
        self.call("begin", db, NEW, "archive", 2, plan["job"], error="E_PLAN_CHANGED")
        self.call("begin", db, self.file(NEW.read_bytes()+b"5\ttext\tnew\tx\n"),
                  "archive", 1, plan["job"], error="E_PLAN_CHANGED")
        job = self.begin(db)
        self.call("verify", db, job, error="E_PHASE")
        self.call("step", db, "0"*64, 0, 2, error="E_JOB")
        self.call("plan", db, NEW, "archive", 1, error="E_PENDING")
        step = self.call("step", db, job, 0, 2)
        assert (step["cursor"], step["processed"], step["state"]) == (10, 2, "copy")
        self.call("step", db, job, 0, 2, error="E_CURSOR")
        self.call("step", db, job, 10, 0, error="E_NUMBER")
        assert self.export(db, OLD) == original
        backup, restored = self.raw.fresh(), self.raw.fresh()
        self.raw.run("backup", db, backup)
        self.raw.run("restore", backup, restored)
        assert self.call("info", restored) == step
        step = self.call("step", restored, job, step["cursor"], 3)
        assert (step["cursor"], step["processed"], step["state"]) == (109, 3, "ready")
        self.call("switch", restored, job, error="E_PHASE")
        self.call("verify", restored, job)
        assert self.export(restored, OLD) == original
        live = self.call("switch", restored, job, now=START)
        assert live["retainUntil"] == EXPIRE and live["rollbackAllowed"] and live["highId"] == 4
        self.call("export", restored, OLD, self.raw.fresh(), error="E_CLIENT_SCHEMA")
        self.call("write", restored, OLD, live["token"], "old", SAMPLE, error="E_CLIENT_SCHEMA")
        self.call("retire", restored, job, now=EXPIRE-1, error="E_RETAINED")
        self.call("abort", restored, job, error="E_PHASE")
        assert self.export(restored, NEW) == NEW_DATA
        view = self.file(self.export(restored, NEW, view=True))
        p = command([self.vm, "fold-rows", self.folder/"명단.obc", "명단시작", "명단추가", "명단완료",
                     "--read-file", view, "--tsv", "--require-ok"])
        result = json.loads(p.stdout)
        assert result["phase"] == "finish" and result["bytesConsumed"] == view.stat().st_size
        fields = result["root"]["payload"]["fields"]
        totals = {k:int(v["value"]) for k, v in fields.items()}
        assert totals == {"인원":3, "합계":75}
        rolled = self.call("rollback", restored, job)
        assert rolled["schema"] == initial["schema"] and rolled["token"] != initial["token"]
        assert self.export(restored, OLD) == original
        assert self.raw.run("receipt", restored, "app/처음")["transactionRevision"] == 1
        assert self.raw.read(restored, "B00000002") is None
        self.call("rollback", restored, job, error="E_JOB")
        self.call("plan", restored, NEW, "archive", 1, error="E_RETIRED_ID")
        assert self.call("info", db)["cursor"] == 10
        self.call("abort", db, job)
        assert self.export(db, OLD) == original
        return dict(vm=totals, resumedAt=10, rollbackBytes=len(original), dropIds=plan["dropIds"])

    def coexist(self):
        db = self.create()
        prior = self.call("plan", db, NEW, "archive", 1)
        change = self.file("2\t정민\t18\t수정함\n")
        old = self.call("write", db, OLD, prior["token"], "a", change)
        self.call("begin", db, NEW, "archive", 1, prior["job"], error="E_PLAN_CHANGED")
        job = self.begin(db)
        self.call("step", db, job, 0, 1)
        self.call("write", db, OLD, old["token"], "b", change, error="E_STALE")
        updated = self.file("10\t은별\t26\t옛 앱\n")
        meta = self.call("info", db)
        write = self.call("write", db, OLD, meta["token"], "b", updated)
        assert write["stale"]
        self.call("step", db, job, 2, 100, error="E_SOURCE_CHANGED")
        self.call("abort", db, job)
        assert updated.read_bytes() in self.export(db, OLD)
        job = self.begin(db)
        self.call("step", db, job, 0, 9)
        valid = self.call("verify", db, job)
        self.call("write", db, OLD, valid["token"], "c", change)
        self.call("switch", db, job, error="E_SOURCE_CHANGED")
        self.call("abort", db, job)
        job = self.begin(db)
        self.call("step", db, job, 0, 9)
        self.call("verify", db, job)
        live = self.call("switch", db, job, now=START)
        data = self.file("2\t민정\t18\t수정\n")
        post = self.call("write", db, NEW, live["token"], "d", data)
        assert not post["rollbackAllowed"]
        self.call("rollback", db, job, error="E_WRITTEN_AFTER_SWITCH")
        self.call("retire", db, job, now=EXPIRE)
        assert self.raw.read(db, "A00000002") is None
        assert self.raw.read(db, "B00000002") is not None
        assert data.read_bytes() in self.export(db, NEW)
        self.call("write", db, NEW, live["token"], "d", self.file(NEW_DATA), error="E_REUSED_ID")
        # Uniqueness has changed since request d. A replay cannot undo later data.
        current = self.call("info", db)
        newer = self.file("2\t민지\t22\t최신\n10\t민정\t32\t최신\n")
        after = self.call("write", db, NEW, current["token"], "e", newer)
        replay = self.call("write", db, NEW, live["token"], "d", data)
        assert replay["replayed"] and replay["token"] == after["token"]
        assert self.export(db, NEW).startswith(newer.read_bytes())
        # Do it again in the opposite bank. An ID retired with the memo stays retired.
        bad = self.file("1\ttext\t성명\n2\tu8\t나이\n3\ttext\t새항목\t값\n4\ttext\t상태\n")
        self.call("plan", db, bad, "strict", 1, error="E_RETIRED_ID")
        wide = self.file(NEW.read_bytes().replace(b"u8", b"i64"))
        job = self.begin(db, wide, "strict")
        self.call("step", db, job, 0, 3)
        self.call("verify", db, job)
        self.call("switch", db, job, now=START)
        self.call("retire", db, job, now=EXPIRE)
        assert self.raw.read(db, "B00000002") is None
        assert self.export(db, wide).startswith(newer.read_bytes())

    def boundaries(self):
        schema = self.file("1\ttext\t이름\n2\ttext\t나이\n")
        target = self.file("1\ttext\t성명\n2\tu8\t나이\n")
        renamed = self.file("1\ttext\t성명\n2\ttext\t나이\n")
        cases = ["-1", "0", "007", "나이", "", "255", "256", "2.0", "+2", " 3", "4 ", "-0"]
        data = self.file("".join(f'{i}\t"이름{i}"\t{v}\n' for i,v in enumerate(cases, 1)))
        db = self.create(schema, data)
        raw = self.raw.read(db, "A00000003")
        assert list(csv.reader(io.StringIO(self.export(db, schema, True).decode()), delimiter="\t"))[3] == [
            "3", '"이름3"', "007"]
        rename = self.call("plan", db, renamed, "strict", 1)
        assert rename["copyRows"] == 0 and rename["renamed"] == 1
        job = self.begin(db, renamed, "strict")
        assert self.call("info", db)["state"] == "ready"
        self.call("verify", db, job)
        self.call("switch", db, job, now=START)
        assert self.raw.read(db, "A00000003") == raw and self.raw.read(db, "B00000003") is None
        assert self.export(db, renamed) == data.read_bytes()
        self.call("retire", db, job, now=EXPIRE)
        job = self.begin(db, target, "strict")
        self.call("step", db, job, 0, 4)
        assert self.call("info", db)["failed"] == 3
        self.call("step", db, job, 4, 256)
        errors = self.call("errors", db, job)["errors"]
        assert [(v["row"], v["field"], v["problem"]) for v in errors] == [
            (i, 2, "range" if i in (1,7) else "decimal") for i in range(1,13) if i not in (2,6)]
        self.call("verify", db, job, error="E_ROW_ERRORS")
        self.call("switch", db, job, error="E_PHASE")
        assert self.export(db, renamed) == data.read_bytes()
        self.call("abort", db, job)
        assert self.raw.read(db, "E00000001") is None
        assert self.export(db, renamed) == data.read_bytes()
        for raw, code in [("1\ttext\ta\n1\tu8\tb","E_FIELD_ORDER"), ("1\ttext\ta\n2\tu8\ta","E_NAME"),
                          ("1\ti16\ta","E_TYPE"), ("1\tu8\ta\t999","E_FILL"),
                          ("1\ttext\ta\n2\tu8\tb\n3\ttext\t추가","E_FILL_REQUIRED"),
                          (b"1\ttext\t\xff","E_NAME")]:
            self.call("plan", db, self.file(raw), "strict", 1, error=code)
        unique = self.file("1\ttext!\t별명\n2\tu8!\t나이\n")
        dup = self.create(schema, self.file("3\t감\t20\n99\t밤\t20\n"))
        job = self.begin(dup, unique, "strict")
        self.call("step", dup, job, 0, 2)
        detail = self.call("verify", dup, job, error="E_UNIQUE")
        assert (detail["field"],detail["row"],detail["other"]) == (2,99,3)
        self.call("switch", dup, job, error="E_PHASE")
        self.call("abort", dup, job)
        nums = self.create(unique, self.file("1\t감\t0\n2\t밤\t255\n"))
        token = self.call("info", nums)["token"]
        for row, code in [("3\t밤\t2", "E_UNIQUE"), ("2\t밤\t0", "E_UNIQUE"), ("0\t꽃\t3", "E_NUMBER"),
                          ("3\t꽃\t12\n3\t꽃\t23", "E_ROW_ORDER"), ("3\t꽃", "E_TSV"),
                          ("3\t꽃\t256", "E_CELL"), (b"3\t\xff\t3", "E_TEXT")]:
            self.call("write", nums, unique, token, "불가", self.file(row), error=code)
        assert self.call("info", nums)["token"] == token
        for kind, low, high in [("u8",0,255), ("i32",-2**31,2**31-1), ("i64",-2**63,2**63-1)]:
            typ = self.file(f"1\t{kind}!\t수\n")
            plain = self.file("1\ttext!\t수\n")
            values = self.file(f"1\t{low}\n2\t{high}\n4294967295\t42\n")
            numbers = self.create(typ, values)
            assert self.export(numbers, typ) == values.read_bytes()
            for value in (low-1, high+1):
                token = self.call("info", numbers)["token"]
                problem = self.call("write", numbers, typ, token, "범위", self.file(f"9\t{value}"), error="E_CELL")
                assert problem["problem"] == "range"
            job = self.begin(numbers, plain, "strict")
            assert self.call("step", numbers, job, 0, 100)["cursor"] == 2**32-1
            self.call("verify", numbers, job)
            self.call("switch", numbers, job)
            assert self.export(numbers, plain) == values.read_bytes()
        empty = self.create(data=None)
        job = self.begin(empty)
        assert self.call("info", empty)["state"] == "ready"
        self.call("verify", empty, job)
        self.call("switch", empty, job)
        assert self.export(empty, NEW) == b""
        fill = self.file("1\ttext\t이름\n2\ttext\t나이\n3\ttext\t별명\t\n")
        blank = self.create(schema, self.file("1\t울림\t0\n"))
        job = self.begin(blank, fill, "strict")
        self.call("step", blank, job, 0, 1)
        self.call("verify", blank, job)
        self.call("switch", blank, job)
        assert self.export(blank, fill) == "1\t울림\t0\t\n".encode()
        return len(errors)

    def scale(self):
        n = 4096
        data = self.file("".join(f"{2*i}\t이름{i}\t{i%101}\t메모{i}\n" for i in range(1, n+1)))
        db = self.create(OLD, data)
        job = self.begin(db)
        done, count = 0, 0
        while done<n:
            count += 1
            result = self.call("step", db, job, 2*done, 251)
            done = min(n, done+251)
            assert result["processed"] == done and result["cursor"] == 2*done and not result["failed"]
        self.call("verify", db, job)
        self.call("switch", db, job)
        assert self.export(db, NEW) == "".join(
            f"{2*i}\t이름{i}\t{i%101}\t정상\n" for i in range(1, n+1)).encode()
        self.call("rollback", db, job)
        assert self.export(db, OLD) == data.read_bytes()
        return dict(rows=n, chunks=count, stepLimit=251)


    def interruptions(self):
        """Clone each exact predecessor and stop at every write/sync in a transition."""
        db = self.create()
        job = self.call("plan", db, NEW, "archive", 1)["job"]
        counts = dict(stops=0, partial=0, diskFull=0, flush=0, resumed=0)
        phases = {}

        def transition(path, action, *args):
            now = EXPIRE if action == "retire" else START
            env = {"OMNIS_MIGRATE_TIME":str(now)}
            before = self.call("info", path)
            base = self.raw.fresh()
            shutil.copyfile(path, base)
            p = command([self.test, action, path, *args], {**env, "OMNIS_STORE_TRACE":"1"})
            events = [line.split()[1] for line in p.stderr.decode().splitlines()]
            assert json.loads(p.stdout)["revision"] == before["revision"]+1
            after = self.call("info", path)
            phases.setdefault(action, []).append(len(events))
            marker = events.index("commit")+1
            for i, label in enumerate(events, 1):
                trials = [("stop", "stops", 73)]
                if label in ("redo-page", "commit", "base-page", "base-meta", "clear"):
                    trials += [("cut2048", "partial", 73), ("space", "diskFull", 2)]
                if label.endswith("sync"):
                    trials += [("flush", "flush", 2)]
                for fault, kind, rc in trials:
                    trial = self.raw.fresh()
                    shutil.copyfile(base, trial)
                    p = command([self.test, action, trial, *args],
                                {**env, "OMNIS_STORE_FAULT":f"{i}:{fault}"}, rc)
                    assert not p.stdout, (label, fault)
                    if rc == 2:
                        error = json.loads(p.stderr)
                        assert error["error"] == ("E_DISK_FULL" if fault=="space" else "E_FLUSH")
                    counts[kind] += 1
                    observed = self.call("info", trial)
                    committed = i>marker or (i==marker and fault=="stop")
                    assert observed == (after if committed else before), (action, label, fault, observed)
                    if not committed:
                        self.call(action, trial, *args, now=now)
                        counts["resumed"] += 1
                    assert self.call("info", trial) == after
                    # The token hashes every stored page, not just the cursor.
                    assert self.raw.run("check", trial)["token"] == after["token"]
                    trial.unlink()
            if action in ("abort","rollback","retire"):
                status = self.call("status", path, job)
                assert status["outcome"] == action and status["lastJobRevision"] == after["revision"]
            else:
                assert self.call("status", path, job)["outcome"] == after["state"]

        transition(db, "begin", NEW, "archive", 1, job)
        transition(db, "step", job, 0, 1)
        cancel = self.raw.fresh()
        shutil.copyfile(db, cancel)
        transition(cancel, "abort", job)
        assert self.export(cancel, OLD) == SAMPLE.read_bytes()
        transition(db, "step", job, 2, 2)
        transition(db, "verify", job)
        transition(db, "switch", job)
        reverse = self.raw.fresh()
        shutil.copyfile(db, reverse)
        transition(reverse, "rollback", job)
        assert self.export(reverse, OLD) == SAMPLE.read_bytes()
        transition(db, "retire", job)
        assert self.export(db, NEW) == NEW_DATA
        future = self.file(NEW.read_bytes().replace(b"u8", b"i32"))
        self.begin(db, future, "strict")
        assert self.call("status", db, job)["outcome"] == "retire"
        assert self.call("status", db, "0"*64)["outcome"] == "unknown"
        self.call("status", db, "short", error="E_JOB")
        # A multi-page write that includes a failed row must also keep the
        # diagnostic and the continuation point in the same transaction.
        db = self.create(OLD, self.file("1\t질문\t?\t메모\n2\t"+"가"*2000+"\t8\t보존\n"))
        job = self.begin(db)
        transition(db, "step", job, 0, 2)
        assert self.call("errors", db, job)["errors"] == [dict(row=1,field=2,problem="decimal")]
        assert phases["step"][-1] > phases["step"][0]
        assert counts["stops"] == sum(sum(v) for v in phases.values())
        return dict(events=phases, **counts)

    def manager(self):
        def invoke(path,*args,error=None):
            p = command(["pwsh", "-NoProfile", "-NonInteractive", "-File", ROOT/"src/tools/구조이전.ps1",
                         "-Database", path, "-Bin", self.folder, *args], rc=1 if error else 0)
            if error:
                assert error.encode() in p.stderr, p.stderr
            else:
                assert not p.stderr and p.stdout

        db = self.create()
        options = ["-새구조", NEW, "-보존일", 1, "-삭제보존"]
        plan = self.call("plan", db, NEW, "archive", 1)
        invoke(db, "-동작", "계획", *options)
        args = ["-작업번호", plan["job"]]
        invoke(db, "-동작", "준비", *options, *args, "-묶음크기", 1)
        assert self.call("info", db)["state"] == "verified"
        assert self.export(db, OLD) == SAMPLE.read_bytes()
        invoke(db, "-동작", "전환", *args)
        assert self.export(db, NEW) == NEW_DATA
        invoke(db, "-동작", "되돌림", *args)
        assert self.export(db, OLD) == SAMPLE.read_bytes()
        db = self.create()
        job = self.begin(db)
        self.call("step", db, job, 0, 1)
        invoke(db, "-동작", "재개", "-작업번호", "0"*64, error="E_JOB")
        assert self.call("info", db)["cursor"] == 2
        invoke(db, "-동작", "재개", "-작업번호", job, "-묶음크기", 1)
        last = self.call("info", db)
        assert last["state"] == "verified" and last["processed"] == 3
        invoke(db, "-동작", "취소", "-작업번호", job)
        assert self.export(db, OLD) == SAMPLE.read_bytes()
        db = self.create(OLD, self.file("7\t이름\t?\t메모\n"))
        job = self.begin(db)
        invoke(db, "-동작", "재개", "-작업번호", job, error="E_ROW_ERRORS")
        assert self.call("errors", db, job)["errors"] == [dict(row=7, field=2, problem="decimal")]

    def isolation(self):
        db = self.create()
        env = {"OMNIS_MIGRATE_TIME":"1", "OMNIS_STORE_TRACE":"1", "OMNIS_STORE_FAULT":"1:stop"}
        job = self.begin(db)
        p = command([self.prod, "step", db, job, 0, 3], env)
        assert not p.stderr and json.loads(p.stdout)["state"] == "ready"
        self.call("verify", db, job)
        p = command([self.prod, "switch", db, job], env)
        assert not p.stderr and json.loads(p.stdout)["retainUntil"] > 86401
        self.call("retire", db, job, error="E_RETAINED")
        # A raw store client can write any key. A change outside this job must
        # block automatic rollback even when every table row looks unchanged.
        raw = self.raw.run("check",db)
        self.raw.run("put", db, raw["token"], "다른요청", "B00000002", self.file(
            self.raw.read(db,"B00000002")))
        self.call("rollback", db, job, error="E_WRITTEN_AFTER_SWITCH")
        wrong = self.raw.fresh()
        self.raw.run("init", wrong, OLD)
        self.call("info", wrong, error="E_TABLE")


def run(args):
    if not __debug__:
        raise ValueError("Assertions required")
    with TemporaryDirectory(prefix="옴니스 이전 검사 ") as tmp:
        test = Migration(args.bin, args.exe, Path(tmp))
        sample = test.sample()
        test.coexist()
        failures = test.boundaries()
        scale = test.scale()
        test.isolation()
        test.manager()
        interrupted = test.interruptions()
        sources = [ROOT/name for name in ("build-storage.ps1", "src/tools/구조이전.ps1", "src/tools/수읽기.omni",
                                           "examples/data/이전확인.omni", "tests/check_migration.py", "tests/check_storage.py")]
        sources.extend(ROOT/"src/storage"/name for name in
                       ("base.h", "file.h", "tree.h", "journal.h", "change.h", "columns.h", "migrate.c"))
        sources.extend([OLD, NEW, SAMPLE])
        return dict(source={p.relative_to(ROOT).as_posix():digest(p) for p in sources}, runner=digest(args.exe),
                    binaries={p.name:digest(p) for p in [test.prod,test.test,args.bin/"명단.obc"]},
                    sample=sample, rejectedRows=failures, scale=scale,
                    blocked=sorted(test.denials), interruptions=interrupted)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    parser.add_argument("--bin", type=Path, default=ROOT/"build/store")
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    report = run(args)
    if args.record:
        with args.record.open("x", encoding="utf8", newline="\n") as f:
            print(json.dumps(report, ensure_ascii=False, indent=2), file=f)
    else:
        assert report == json.loads((ROOT/"docs/implementation/MIGRATIONS-CHECK.json").read_bytes()), report
    print("구조 이전 검사 통과", report["sample"], report["scale"], report["interruptions"])
