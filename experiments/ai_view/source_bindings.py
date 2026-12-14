"""Resolve the written references in one source statement using the Omnis bootstrap binder."""
import argparse
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile

from source_statement import EXE, ROOT, parse_address
from source_tokens import unbox


BRIDGE = ROOT/"build/omnis-source-syntax.exe"
BINDER = ROOT/"src/bootstrap/bind/이름연결.omni"
EMPTY = {"state":"skip","node":0}


@dataclass(frozen=True)
class Node:
    number: int
    file: int
    path: str
    kind: str
    name: str | None
    identity: str | None
    module: str | None
    visibility: int
    parent: int
    type_key: int


@dataclass(frozen=True)
class Use:
    statement: int
    number: int
    begin: int
    label_end: int
    end: int
    role: str
    name: str
    identity: str | None
    qualifier: str | None
    builtin: int
    owner: int

    @property
    def key(self):
        return self.statement,self.number


def native(args):
    p = subprocess.run(args,capture_output=True,timeout=120)
    if p.returncode:
        raise ValueError(p.stderr.decode("utf8","replace").strip() or f"실행기 종료값 {p.returncode}")
    return p.stdout


def facts(paths, *, oracle=False):
    if not BRIDGE.is_file():
        raise ValueError("프로젝트 루트에서 .\\build.ps1 -SourceSyntax 로 원문 분석기를 만드세요.")
    raw = native([BRIDGE,"--oracle" if oracle else "--syntax",*paths])
    return [json.loads(line) for line in raw.splitlines()]


def literal(x):
    return json.dumps(x,ensure_ascii=False,separators=(",",":"))


def record(name, fields):
    return "이름연결::"+name+"("+",".join(k+":"+v for k,v in fields.items())+")"


def answer(value):
    return record("연결답",{"state":literal(value["state"]), "node":str(value["node"])})


class SourceIndex:
    def __init__(self, rows, paths=()):
        self.paths = paths
        self.nodes = {}
        self.uses = defaultdict(list)
        self.words = {}
        self.by_id = {}
        self.by_name = defaultdict(list)
        self.tree_names = defaultdict(list)
        self.path = {}
        self.origins = {}
        self.types = {}
        self.layouts = {}
        self.patterns = {}
        self.field_updates = defaultdict(set)
        self.field_access_version = 0
        self.classified_statements = set()
        self.derived = {}
        self.sites = {}
        for tag,*data in rows:
            if tag=="field-access-version":
                self.field_access_version,=data
                continue
            if tag=="field-update":
                stmt,begin=data
                self.field_updates[stmt].add(begin)
                continue
            if tag == "use":
                u = Use(*data)
                self.uses[u.statement].append(u)
                self.sites[u.key] = u
                continue
            if tag == "origin":
                node,statement,number,steps = data
                self.origins[node] = (statement,number),steps
                continue
            if tag == "derive":
                statement,number,child = data
                self.derived[statement,number] = statement,child
                continue
            if tag == "type":
                key,family,left,right,nominal = data
                self.types[key] = (family,(left,right),nominal)
                continue
            if tag == "layout":
                key,spelling,size = data
                self.layouts[key] = spelling,size
                continue
            if tag == "pattern":
                node,steps = data
                self.patterns[node] = steps
                continue
            n = Node(*data)
            self.nodes[n.number] = n
            self.path[n.file,n.path] = n
            if n.identity:
                if n.identity in self.by_id:
                    raise ValueError(f"E_ID 중복 고정 주소 {n.identity}")
                self.by_id[n.identity] = n
            if n.name is not None:
                self.by_name[n.name].append(n)
                self.tree_names[n.file,n.path.partition("-")[0],n.name].append(n)
        self.spellings = {k:self.declaration(n) for k,n in self.nodes.items() if n.name is not None}

    def is_replacement(self, use):
        if use.role!="field":
            return False
        if not self.field_access_version and use.statement not in self.classified_statements:
            from source_expression import inspect as inspect_tree, replacement_labels
            n=self.nodes[use.statement]
            tree,code=inspect_tree(self.paths[n.file],n.path)
            if code:
                raise ValueError("칸 읽기와 변경을 구별할 수 없습니다. .\\build.ps1 -SourceSyntax 로 판독기를 갱신하세요.")
            self.field_updates[n.number]=replacement_labels(tree)
            self.classified_statements.add(n.number)
        return use.begin in self.field_updates[use.statement]

    def symbol(self, s):
        return 0 if s is None else self.words.setdefault(s,len(self.words)+1)

    def declaration(self, n):
        return record("선언",{"node":str(n.number),"file":str(n.file),"path":literal(parse_address(n.path)),
                      "kind":literal(n.kind),"word":str(self.symbol(n.name)),"identity":str(self.symbol(n.identity)),
                      "spaceId":str(self.symbol(n.module)),"visible":literal(n.visibility>0),"parentNode":str(n.parent)})

    def name_candidates(self,u):
        if u.role in ("read","write"):
            stmt = self.nodes[u.statement]
            return self.tree_names.get((stmt.file,stmt.path.partition("-")[0],u.name),[])
        return self.by_name.get(u.name,[])

    def questions(self,u,owner,evidence):
        receiver_type,families,operations = evidence
        s = self.nodes[u.statement]
        root = self.path[s.file,s.path.split("-")[0]]
        receiver = self.nodes.get(owner["node"]) if owner["state"]=="found" else None
        use = record("사용",{"file":str(s.file),"path":literal(parse_address(s.path)),"role":literal(u.role),
                     "word":str(self.symbol(u.name)),"identity":str(self.symbol(u.identity)),
                     "spaceId":str(self.symbol(root.module)),"qualifier":str(self.symbol(u.qualifier)),
                     "builtin":literal(bool(u.builtin)),"receiverType":str(receiver_type),
                     "recordCall":literal(bool(receiver and receiver.kind=="record"))})
        if u.identity:
            target = self.by_id.get(u.identity)
            candidates = [target] if target and target.name is not None else []
        else:
            candidates = self.name_candidates(u)
        # Local spellings are bucketed per source root. Within the bucket Omnis
        # still checks the full path, declaration order, ownership and ambiguity.
        for start in range(0,max(1,len(candidates)),16):
            items = ",".join(self.spellings[n.number] for n in candidates[start:start+16])
            finish = start+16>=len(candidates)
            yield {"use":use,"candidates":"["+items+"]","owner":answer(owner),"finish":literal(finish),
                   "families":literal(families),"steps":literal(operations)},finish

    def nominal(self,key,resolved):
        seen = set()
        chain = []
        while key not in seen:
            seen.add(key)
            if key[1]<0:
                key = self.derived[key]
                chain.append([("ok",0)])
                continue
            if key not in resolved:
                return (0,[],[]),key
            result = resolved[key]
            # A user function may be named "propagate". Its declared return
            # type wins; unwrap a result only when Omnis chose the built-in.
            if result["state"]=="builtin" and key in self.derived:
                key = self.derived[key]
                chain.append([("ok",0)])
                continue
            if result["state"]!="found":
                break
            node = self.nodes[result["node"]]
            if node.type_key:
                key = node.type_key
                families,operations = [],[]
                for steps in reversed(chain):
                    for operation,side in steps:
                        entry = self.types.get(key)
                        if entry is None:
                            return (0,[],[]),None
                        family,children,_ = entry
                        families.append(family)
                        operations.append(operation)
                        key = children[side]
                entry = self.types.get(key)
                terminal = (entry[2] or -1) if entry else 0
                return (terminal,families,operations),None
            origin = self.origins.get(node.number)
            if origin is None:
                break
            key,steps = origin
            chain.append(steps)
        return (0,[],[]),None

    def resolve(self, statements, exe=EXE, binder=BINDER, *, infer=True):
        pending = {u.key:u for statement in statements for u in self.uses[statement]}
        resolved = {}
        while pending:
            ready,need = [],set()
            for u in pending.values():
                owner_key = u.statement,u.owner
                if u.owner>0 and owner_key not in resolved:
                    need.add(owner_key)
                    continue
                owner = resolved.get(owner_key,EMPTY)
                evidence = (0,[],[])
                if u.role=="field" and u.owner:
                    evidence,dependency = self.nominal(owner_key,resolved)
                    if dependency is not None:
                        need.add(dependency)
                        continue
                ready.append((u,owner,evidence))
            added = need.difference(pending)
            if not ready and not added:
                raise ValueError("E_STRUCTURE 수신자 또는 초기값 참조가 순환합니다.")
            pending.update((k,self.sites[k]) for k in added)
            batch, length = [],0

            def flush():
                if batch:
                    rows = run_questions(exe,binder,[q for _,q in batch])
                    for (key,_),row in zip(batch,rows,strict=True):
                        resolved[key] = row
                    batch.clear()

            for u,owner,evidence in ready:
                prior = EMPTY
                for fields,finish in self.questions(u,owner,evidence):
                    q = record("질문",{**fields,"prior":answer(prior)})
                    if not finish:
                        prior = run_questions(exe,binder,[q])[0]
                    else:
                        if length+len(q)>7000:
                            flush()
                            length=0
                        batch.append((u.key,q))
                        length += len(q)+1
            flush()
            for u,_,_ in ready:
                del pending[u.key]
        if infer and self.paths:
            missing = [self.sites[k] for k,r in resolved.items() if r["state"]=="requires-type"]
            if missing:
                from source_inference import recover_fields
                recover_fields(self, missing, resolved, exe, binder)
        return resolved

    def resolve_one(self, use, owner, receiver, exe, binder):
        prior = EMPTY
        for fields,_ in self.questions(use,owner,(receiver,[],[])):
            query = record("질문",{**fields,"prior":answer(prior)})
            prior, = run_questions(exe,binder,[query])
        return prior


def run_questions(exe,binder,qs):
    data = "["+",".join(qs)+"]"
    reply = json.loads(native([exe,"result-tree",binder,"이름연결::조회","--arg",data]))
    return unbox(reply["root"])


@contextmanager
def source_snapshot(paths, expected=None):
    if not paths:
        raise ValueError("조회할 원문 파일을 지정하세요.")
    if expected is not None and not re.fullmatch("[a-f0-9]{64}",expected):
        raise ValueError("기준 지문에는 소문자 16진수 64자리가 필요합니다.")
    if len({p.resolve() for p in paths}) != len(paths):
        raise ValueError("같은 원문 파일을 두 번 지정했습니다.")
    with tempfile.TemporaryDirectory() as directory:
        copies, hashes = [],[]
        for i,p in enumerate(paths):
            copy = Path(directory)/f"{i}.omni"
            digest = sha256()
            with p.open("rb") as source, copy.open("xb") as dest:
                while block := source.read(65536):
                    digest.update(block)
                    dest.write(block)
            copies.append(copy)
            hashes.append(digest.hexdigest())
        revision = hashes[0] if len(hashes)==1 else sha256(literal(hashes).encode()).hexdigest()
        receipt = {"review":revision,"sources":[{"file":str(p),"sha256":h} for p,h in zip(paths,hashes,strict=True)]}
        try:
            yield copies,receipt
        except ValueError as exc:
            message = str(exc)
            for temporary,original in zip(copies,paths,strict=True):
                message = message.replace(str(temporary),str(original))
            raise ValueError(message) from exc


def inspect(paths, selector, byte=None, expected=None, *, expression_reader=False):
    parse_address(selector)
    if byte is not None and byte<0:
        raise ValueError("바이트 위치는 0 이상이어야 합니다.")
    with source_snapshot(paths,expected) as (copies,receipt):
        receipt = {**receipt,"statement":selector}
        if expected is not None and expected!=receipt["review"]:
            return {**receipt,"status":"stale"},1
        rows = facts(copies)
        if expression_reader:
            from source_expression import inspect as inspect_tree, reference_facts, replacement_labels
            stmt = next((r[1] for r in rows if r[0]=="node" and r[2]==0 and r[3]==selector),None)
            if stmt is not None:
                tree, code = inspect_tree(copies[0], selector)
                if code:
                    return {**receipt, **{k:v for k,v in tree.items() if k in
                            ("status","code","byteOffset","line","stage")}}, code
                # An assignment target belongs to its statement, outside the value expression.
                writes = [r for r in rows if r[0]=="use" and r[1]==stmt and r[6]=="write"]
                rows = [r for r in rows if not (r[0] in ("use","derive","field-update") and r[1]==stmt)]
                rows.extend(writes)
                rows.extend(reference_facts(tree,stmt,first_site=len(writes)))
                rows.extend(["field-update",stmt,offset] for offset in replacement_labels(tree))
        idx = SourceIndex(rows,copies)
        stmt = idx.path.get((0,selector))
        if stmt is None:
            return {**receipt,"status":"missing"},1
        uses = idx.uses[stmt.number]
        targets = idx.resolve([stmt.number])
        rows = []
        with copies[0].open("rb") as body:
            for u in sorted(uses,key=lambda v:v.begin):
                if byte is not None and not u.begin<=byte<u.end:
                    continue
                result = targets[u.key]
                body.seek(u.begin)
                row = {"role":u.role,"range":[u.begin,u.end],"labelEnd":u.label_end,
                       "raw":body.read(u.end-u.begin).decode(),"state":result["state"]}
                if idx.is_replacement(u):
                    row["access"]="replacement"
                if result["node"]:
                    n = idx.nodes[result["node"]]
                    target = {"source":n.file,"path":n.path,"kind":n.kind,"name":n.name}
                    if n.identity is not None:
                        target["id"] = n.identity
                    row["declaration" if result["state"]=="found" else "candidate"] = target
                rows.append(row)
        if byte is not None and not rows:
            return {**receipt,"status":"no-expression-site","byte":byte},1
        states = {r["state"] for r in rows}
        result = {**receipt,"status":"inspected","bindings":rows}
        if any(s.startswith("E_") or s=="unresolved-owner" for s in states):
            return {**result,"status":"unresolved"},2
        if "requires-type" in states:
            return {**result,"status":"incomplete"},1
        return result,0


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("statement")
    p.add_argument("--with",dest="others",type=Path,action="append",default=[])
    selection = p.add_mutually_exclusive_group()
    selection.add_argument("--at",type=int,help="원문 파일 시작부터 센 UTF-8 바이트 위치")
    selection.add_argument("--field-occurrence", type=int, help="문장에서 N번째로 읽은 칸의 선언과 같은 칸을 읽은 횟수")
    p.add_argument("--expect-sha256")
    p.add_argument("--expression-reader",action="store_true",help="선택한 문장의 참조를 옴니스 표현식 트리에서 가져오기")
    p.add_argument("--target-table", action="store_true", help="이 응답 안에서만 쓰는 번호로 중복 선언을 한 번씩 표시")
    args = p.parse_args()
    if args.field_occurrence is not None and (args.target_table or args.field_occurrence < 1):
        p.error("--field-occurrence에는 1 이상의 순번을 주고 전체 선언표 옵션은 따로 사용하세요.")
    try:
        obj,code = inspect([args.source,*args.others],args.statement,args.at,args.expect_sha256,
                           expression_reader=args.expression_reader)
        if args.target_table:
            from binding_table import target_table
            obj = target_table(obj)
        elif args.field_occurrence is not None:
            from binding_table import field_usage
            obj = field_usage(obj, args.field_occurrence)
            if obj.get("selection") == "missing":
                code = max(code, 1)
    except (OSError,ValueError,RuntimeError) as exc:
        p.exit(2,str(exc)+"\n")
    print(literal(obj))
    raise SystemExit(code)
