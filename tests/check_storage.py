"""Native Omnis store tests. Only the test executable has numbered fault hooks."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
import shutil
from statistics import median
from struct import pack, unpack_from
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
PAGE = 4096
TOOL = ROOT/"src/tools/저장이체.ps1"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def command(args, env=None, rc=0):
    settings = {k:v for k,v in os.environ.items() if not k.startswith("OMNIS_STORE_")}
    settings.update(env or {})
    p = subprocess.run(list(map(str,args)),env=settings,capture_output=True,timeout=60)
    assert p.returncode==rc, (args,rc,p.returncode,p.stdout[-500:],p.stderr[-500:])
    return p


def wire(ops):
    data = bytearray(b"OMBATCH1"+pack("<I",len(ops)))
    for k,v in ops:
        key = k.encode() if isinstance(k,str) else k
        data.extend(pack("<BHI",v is None,len(key),len(v or b"")))
        data.extend(key)
        data.extend(v or b"")
    return data


class Checks:
    def __init__(self,bin_dir,home,full):
        self.bin = bin_dir
        self.prod = bin_dir/"omnis-store.exe"
        self.test = bin_dir/"omnis-store-test.exe"
        self.home = home
        self.full = full
        self.schema = home/"정의"
        self.schema.write_bytes("장부 형식 1".encode())
        self.seq = 0

    def fresh(self):
        self.seq+=1
        return self.home/f"새 파일 {self.seq}"

    def run(self,*args,error=None):
        p = command([self.prod,*args],rc=2 if error else 0)
        if error:
            assert not p.stdout and json.loads(p.stderr)["error"]==error,(args,p.stderr)
            return
        assert not p.stderr,p.stderr
        return json.loads(p.stdout)

    def read(self,path,key):
        out = self.fresh()
        result = self.run("get",path,key,out)
        if not result["found"]:
            assert not out.exists()
            return None
        data = out.read_bytes()
        assert len(data)==result["bytes"]
        out.unlink()
        return data

    def content(self,path,expected):
        dest = self.fresh()
        info = self.run("export",path,dest)
        assert info["rows"]==len(expected)
        assert dest.read_bytes()==wire(sorted(expected.items())),path
        dest.unlink()
        return info

    def basic(self):
        path = self.fresh()
        first = self.run("init",path,self.schema)
        assert first["schema"]==digest(self.schema) and first["revision"]==0
        self.run("init",path,self.schema,error="E_DESTINATION")
        # Fault options must be inert in production.
        env = {"OMNIS_STORE_FAULT":"1:stop","OMNIS_STORE_TRACE":"1"}
        a = self.fresh()
        a.write_bytes(b"")
        p = command([self.prod,"put",path,first["token"],"1","a",a],env)
        assert not p.stderr
        one = json.loads(p.stdout)
        assert not one["replayed"] and one["revision"]==1
        assert self.read(path,"a")==b"" and self.read(path,"b") is None
        self.run("get",path,"a",self.schema,error="E_DESTINATION")
        self.run("put",path,one["token"],"2","x",a,"x",a,error="E_DUPLICATE_KEY")
        self.run("delete",path,one["token"],"2","b",error="E_MISSING")
        self.run("put",path,first["token"],"2","a",a,error="E_STALE")
        self.run("put",path,first["token"],"1","a",self.schema,error="E_REUSED_ID")
        self.run("put",path,one["token"],"1","a",a,error="E_REUSED_ID")
        wrong = self.fresh()
        other = self.run("init",wrong,self.schema)
        assert other["token"]!=first["token"]
        self.run("put",wrong,first["token"],"1","a",a,error="E_STALE")
        before = digest(path)
        invalid = self.fresh()
        for blob,code in [(b"short","E_BATCH"),(wire([]),"E_BATCH"),
                          (wire([("x",b"v")])+b"x","E_BATCH"),
                          (wire([("x",b"v")])[:-1],"E_BATCH"),
                          (wire([("x",b"v"),("x",None)]),"E_DUPLICATE_KEY"),
                          (wire([("a",b"bad"),("missing",None)]),"E_MISSING"),
                          (wire([(b"x\0y",b"")]),"E_KEY"),(wire([(b"\xff",b"")]),"E_KEY")]:
            invalid.write_bytes(blob)
            self.run("batch",path,one["token"],"bad",invalid,error=code)
            assert digest(path)==before
        with subprocess.Popen([str(self.test),"check",str(path)],stdout=subprocess.PIPE,stdin=subprocess.PIPE,
                              stderr=subprocess.PIPE,env={**os.environ,"OMNIS_STORE_HOLD":"1"}) as hold:
            try:
                assert hold.stdout.readline().strip()==b"locked"
                self.run("put",path,one["token"],"2","a",self.schema,error="E_BUSY")
            finally:
                hold.communicate(input=b"\n",timeout=15)
            assert hold.returncode==0
        assert digest(path)==before
        two = self.run("delete",path,one["token"],"2","a")
        assert two["revision"]==2 and self.read(path,"a") is None
        replay = self.run("put",path,first["token"],"1","a",a)
        assert replay["transactionRevision"]==1 and replay["replayed"] and replay["token"]==two["token"]
        assert not self.run("receipt",path,"3")["found"]
        assert self.run("receipt",path,"2")["transactionRevision"]==2
        out = self.fresh()
        self.run("schema",path,out)
        assert digest(self.schema)==digest(out)
        self.content(path,{})

    def index(self):
        rng = Random(823771)
        path,script = self.fresh(),self.fresh()
        tip = self.run("init",path,self.schema)
        items = {}
        sizes = [8,240,2200] if self.full else [8,240]
        measures = []
        for total in sizes:
            ops = []
            for i in range(len(items),total):
                k = f"{i:06d}-정수-'"+("Z"*96)
                n = [0,1,768,769,4040,4041,10240,97][i%8] if i<32 else 450
                ops.append((k,rng.randbytes(n)))
            rng.shuffle(ops)
            script.write_bytes(wire(ops))
            tip = self.run("batch",path,tip["token"],"다음"+str(total),script)
            items.update(ops)
            dt = []
            keys = sorted(items)
            for i in range(7 if self.full else 3):
                k = keys[(i*59+4)%total]
                start = perf_counter_ns()
                assert self.read(path,k)==items[k]
                dt.append(perf_counter_ns()-start)
            for k in [keys[0],keys[-1],keys[total//2]]:
                assert self.read(path,k)==items[k]
            assert self.read(path,"!") is None and self.read(path,"힣") is None
            assert self.content(path,items)["token"]==tip["token"]
            measures.append(dict(rows=total,bytes=path.stat().st_size,depth=tip["depth"],pages=tip["pages"],
                                 runs=len(dt),readMedianNs=median(dt)))
        if self.full: assert tip["depth"]>=3
        assert tip["depth"]>=2
        key = keys[-1]
        script.write_bytes(b"B"*len(items[key]))
        revised = self.run("put",path,tip["token"],"update",key,script)
        assert 0<revised["changedPages"]<tip["pages"]
        items[key]=script.read_bytes()
        self.content(path,items)
        ops = [(k,None) for k in keys[5:]]
        script.write_bytes(wire(ops))
        final = self.run("batch",path,revised["token"],"shrink",script)
        assert final["depth"]==1 and final["pages"]<tip["pages"]
        self.content(path,{k:items[k] for k in keys[:5]})
        return dict(readChecks=measures,updatePages=revised["changedPages"],finalPages=final["pages"])

    def recovery(self):
        original,script = self.fresh(),self.fresh()
        init = self.run("init",original,self.schema)
        old = {"입금":b"30","출금":b"100","임시":b"x","plain":b"constant"}
        script.write_bytes(wire(old.items()))
        base = self.run("batch",original,init["token"],"1",script)
        new = {"입금":b"70","출금":b"60","알림":b"Y"*8096,"plain":b"constant"}
        script.write_bytes(wire([("입금",b"70"),("출금",b"60"),("알림",new["알림"]),("임시",None)]))
        def trial():
            return Path(shutil.copyfile(original,self.fresh()))
        def write(p):
            return ["batch",p,base["token"],"이체",script]
        def trace(args):
            result = command([self.test,*args],{"OMNIS_STORE_TRACE":"1"})
            lines = result.stderr.decode().splitlines()
            assert [x.split()[0] for x in lines]==[f"@{i+1}" for i in range(len(lines))]
            return [x.split()[1] for x in lines],json.loads(result.stdout)
        def inject(args,num,action):
            expected = 2 if action in ("space","flush") else 73
            p = command([self.test,*args],{"OMNIS_STORE_FAULT":f"{num}:{action}"},expected)
            assert not p.stdout
            if expected==2:
                error = json.loads(p.stderr)
                assert error["error"]==("E_FLUSH" if action=="flush" else "E_DISK_FULL")
                return error["commit"]
        clean = trial()
        events,after = trace(write(clean))
        assert after["revision"]==2
        self.content(clean,new)
        pivot = events.index("commit")+1
        flushed = events.index("commit-sync")+1
        assert events==(["reuse-sync"]+["redo-page"]*after["changedPages"]+["redo-sync","commit","commit-sync"]+
                        ["base-page"]*after["changedPages"]+["base-sync","base-meta","checkpoint-sync","clear","clear-sync"])
        counts = Counter()
        def check(p,committed):
            info = self.run("check",p)
            want = after if committed else base
            assert info["token"]==want["token"],(p,info,want)
            assert info["revision"]==want["revision"]
            snap = digest(p)
            assert not self.run("check",p)["recovered"]
            self.content(p,new if committed else old)
            assert digest(p)==snap
            assert self.run("receipt",p,"이체")["found"]==committed
            retried = self.run(*write(p))
            assert retried["token"]==after["token"] and retried["replayed"]==committed
            self.content(p,new)
            counts["checkedRetries"]+=1

        for i,label in enumerate(events,1):
            actions = ["stop"]
            if self.full:
                actions.extend(["flush"] if label.endswith("sync") else ["space","cut1","cut2048","cut4095"])
            elif label in ("redo-page","base-page","commit","base-meta","clear") and i==events.index(label)+1:
                actions.append("cut2048")
            elif label=="commit-sync":
                actions.append("flush")
            for action in actions:
                p = trial()
                reported = inject(write(p),i,action)
                if reported:
                    assert reported==("before" if i<pivot else "unknown" if i<=flushed else "recorded")
                # On a process kill (no power removal), a complete marker is
                # visible immediately. The engine must sync it before replay.
                committed = i>pivot or (i==pivot and action=="stop")
                if i==pivot and action=="cut4095":
                    # A zero final checksum byte can leave a complete marker.
                    block=p.read_bytes()[2*PAGE:3*PAGE]
                    committed=sha256(block[:-32]).digest()==block[-32:]
                if i<=flushed:
                    raw=p.read_bytes()
                    baseline=original.read_bytes()
                    for j in [1]+[2*k+1 for k in range(1,base["pages"]+1)]:
                        assert raw[j*PAGE:(j+1)*PAGE]==baseline[j*PAGE:(j+1)*PAGE]
                check(p,committed)
                counts[action if not action.startswith("cut") else "partial"]+=1
        # Kill recovery itself, including a torn checkpoint descriptor.
        pending = trial()
        inject(write(pending),flushed,"stop")
        clone = Path(shutil.copyfile(pending,self.fresh()))
        replay,done = trace(["check",clone])
        assert done["recovered"] and done["token"]==after["token"]
        for i,label in enumerate(replay,1):
            actions = ["stop"]
            if self.full and not label.endswith("sync"): actions.append("cut2048")
            for action in actions:
                p=Path(shutil.copyfile(pending,self.fresh()))
                inject(["check",p],i,action)
                check(p,True)
                counts["interruptedRecovery"]+=1
        # Lost, damaged and mismatched pages cannot be mistaken for a partial tail.
        for src,at,expected in [
            (pending,4*PAGE+70,"E_CORRUPT"),(original,3*PAGE+120,"E_CORRUPT"),
            (original,128,"E_CORRUPT"),(original,PAGE+100,"E_CORRUPT"),(original,9,"E_FORMAT")]:
            p = self.fresh()
            data=bytearray(src.read_bytes())
            data[at]^=1
            p.write_bytes(data)
            before=digest(p)
            self.run("check",p,error=expected)
            assert digest(p)==before
            counts["corrupt"]+=1
        p=self.fresh()
        p.write_bytes(pending.read_bytes()[:-1])
        self.run("check",p,error="E_TRUNCATED")
        other=self.fresh()
        self.run("init",other,self.schema)
        mixed=self.fresh()
        mixed.write_bytes(other.read_bytes()[:PAGE]+pending.read_bytes()[PAGE:])
        self.run("check",mixed,error="E_CORRUPT")
        # Valid outer hashes around a structurally invalid leaf must fail too.
        raw=bytearray(original.read_bytes())
        raw[3*PAGE+24:3*PAGE+26]=b"\xff\xff"
        raw[4*PAGE-32:4*PAGE]=sha256(raw[3*PAGE:4*PAGE-32]).digest()
        raw[PAGE+64:PAGE+96]=sha256(raw[3*PAGE:4*PAGE]).digest()
        raw[2*PAGE-32:2*PAGE]=sha256(raw[PAGE:2*PAGE-32]).digest()
        p=self.fresh()
        p.write_bytes(raw)
        self.run("check",p,error="E_CORRUPT")
        counts["corrupt"]+=3
        # Snapshot from an interrupted transaction recovers the source first.
        dest,restored=self.fresh(),self.fresh()
        self.run("restore",pending,dest,error="E_BACKUP_PENDING")
        assert not dest.exists()
        info=self.run("backup",pending,dest)
        assert info["recovered"]
        snap=digest(dest)
        self.run("restore",dest,original,error="E_DESTINATION")
        assert self.run("restore",dest,restored)["token"]==after["token"]
        check(restored,True)
        assert digest(dest)==snap and self.content(original,old)["token"]==base["token"]
        return dict(boundaries=events,replayBoundaries=replay,**counts)

    def ledger(self,exe):
        # Each action runs a new PowerShell, Omnis VM and native store process.
        def call(path,*args,folder=None,env=None,error=None):
            cmd=["pwsh","-NoLogo","-NoProfile","-NonInteractive","-File",TOOL,
                 "-Runner",exe,"-Bin",folder or self.bin,"-Database",path,*args]
            p=command(cmd,env,1 if error else 0)
            if error:
                assert error.encode() in p.stderr,(args,p.stderr)
                return ""
            return p.stdout.decode("utf8")
        def send(p,tx="71",amount="40",dest="2",**kw):
            return call(p,"-Id",tx,"-From","1","-To",dest,"-Amount",amount,**kw)
        def show(text,balances,keys):
            assert f"잔액들: {balances}" in text and f"알림번호들: {keys}" in text,text
        db,backup,restore=self.fresh(),self.fresh(),self.fresh()
        show(call(db,"-Init"),[100,30,0],[])
        base=self.run("check",db)
        show(send(db),[60,70,0],[71])
        original=digest(db)
        show(send(db),[60,70,0],[71])
        send(db,amount="11",error="E_REUSED_ID")
        send(db,tx="72",amount="61",error="E_CELL_RANGE")
        send(db,tx="72",amount="1",dest="1",error="E_TRANSFER")
        assert digest(db)==original
        second=self.run("backup",db,backup)
        assert second["revision"]==1
        show(send(db,tx="72",amount="20",dest="3"),[40,70,20],[71,72])
        show(send(db),[40,70,20],[71,72])
        assert self.run("check",db)["revision"]==2
        assert self.run("restore",backup,restore)["token"]==second["token"]
        show(call(restore,"-Read"),[60,70,0],[71])
        # Derive a real two-key transaction from the Omnis-generated payloads.
        state,plan=self.fresh(),self.fresh()
        self.run("get",restore,"ledger",state)
        self.run("get",restore,"request/71",plan)
        sample=self.fresh()
        initial=self.fresh()
        self.run("schema",restore,initial)
        before=self.run("init",sample,initial,"ledger",initial)
        assert before["schema"]==base["schema"]
        p=command([self.test,"put",sample,before["token"],"71","ledger",state,"request/71",plan],
                  {"OMNIS_STORE_TRACE":"1"})
        trace=[s.split()[1] for s in p.stderr.decode().splitlines()]
        assert trace.index("commit-sync")>2
        folder=self.home/"fault-only"
        folder.mkdir()
        for name in ("이체.obc","저장장부.obc"):
            shutil.copyfile(self.bin/name,folder/name)
        shutil.copyfile(self.test,folder/"omnis-store.exe")
        for label,accepted in [("redo-sync",False),("commit-sync",True)]:
            db=self.fresh()
            self.run("init",db,initial,"ledger",initial)
            send(db,folder=folder,env={"OMNIS_STORE_FAULT":f"{trace.index(label)+1}:stop"},error="E_STORAGE")
            view=call(db,"-Read")
            if accepted: show(view,[60,70,0],[71])
            else: show(view,[100,30,0],[])
            assert self.run("receipt",db,"71")["found"]==accepted
            show(send(db),[60,70,0],[71])
            assert self.run("check",db)["revision"]==1
        return dict(transferRestart=True,retainedAfterBackup=True,killBeforeAndAfterMarker=True)


def check(exe,folder,full=False):
    if not __debug__: raise ValueError("Assertions required")
    exe=Path(exe).resolve(strict=True)
    folder=Path(folder).resolve(strict=True)
    with TemporaryDirectory(prefix="옴니스 저장 시험 ") as tmp:
        tests=Checks(folder,Path(tmp),full)
        assert digest(tests.prod)!=digest(tests.test)
        inputs=[*sorted((ROOT/"src/storage").glob("*.[ch]")),TOOL,ROOT/"build-storage.ps1",
                ROOT/"examples/data/저장장부.omni",ROOT/"examples/data/이체.omni",Path(__file__)]
        info=dict(source={p.name:digest(p) for p in inputs},runner=digest(exe),
                  binaries={name:digest(folder/name) for name in
                            ("omnis-store.exe","omnis-store-test.exe","이체.obc","저장장부.obc")})
        tests.basic()
        info["index"]=tests.index()
        info["journal"]=tests.recovery()
        info["app"]=tests.ledger(exe)
        return info


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="저장판, 색인, 복구 기록과 실제 이체 예제를 대조합니다.")
    parser.add_argument("--exe",type=Path,default=ROOT/"build/first/omnis.exe")
    parser.add_argument("--bin",type=Path,default=ROOT/"build/store")
    parser.add_argument("--full",action="store_true")
    parser.add_argument("--record",type=Path)
    args=parser.parse_args()
    if args.record and not args.full: parser.error("--record requires --full")
    data=check(args.exe,args.bin,args.full)
    if args.record:
        with args.record.open("x",encoding="utf8",newline="\n") as f:
            print(json.dumps(data,ensure_ascii=False,indent=2),file=f)
    print("저장 검사 통과",data["index"],data["journal"],data["app"])
