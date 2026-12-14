"""Review and edit a whole task-start statement inside a pinned local package.
The client never runs guest code. A model can suggest a row, not approve it."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import io,json,subprocess,tempfile
from task_audit import TaskAudit,fields
from ticket_review import combine

BUCKETS=("전부","일부","없음")
def check(test):
    if not test:raise ValueError("판본과 작업 위치, 변경 범위 및 확인한 입력값을 확인하세요.")
def digest(buf):return sha256(buf).hexdigest()
def run(tool,*args):
    r=subprocess.run([tool,*map(str,args)],capture_output=True,timeout=120)
    if r.returncode or r.stderr:raise ValueError(r.stderr.decode(errors="replace"))
    return r.stdout
def parse(raw):return json.loads(raw,object_pairs_hook=fields)

def parameter(doc,target,name):
    functions=[node for node in doc["nodes"] if node["kind"]=="function" and node["attributes"]["name"]==target]
    check(len(functions)==1)
    f=functions[0];children={x["id"] for x in f["children"]}
    params=[x for x in doc["nodes"] if x["id"] in children and x["kind"]=="input" and
            x["attributes"]["name"]==name and x["attributes"]["type"]=="integer"]
    check(len(params)==1)
    return f["id"],params[0]["id"]

def atom(doc,stmt,target,formal,operation):
    # Deliberately accept one complete direct call under propagation only.
    # Nested calls and expressions inside the requested value do not qualify.
    node=next((n for n in doc["nodes"] if n["id"]==stmt),None)
    check(node is not None and node["kind"] in ("var","const","set"))
    value=node["attributes"]["value"]
    check(len(value)==2 and value[0]=="propagate" and value[1][0]==operation)
    call=value[1][1]
    check(call[:2]==["call",target])
    matches=[arg for key,arg in call[2] if key==formal]
    check(len(matches)==1 and len(matches[0])==2 and matches[0][0]=="integer")
    return matches[0]

@dataclass(frozen=True)
class Choice:
    statement:str
    pc:int
    operation:str
    issued:int
    seen:int
    @property
    def read(self):return self.seen
    @property
    def label(self):
        return "없음" if not self.seen else "전부" if self.issued==self.seen else "일부"

@dataclass(frozen=True)
class Review:
    tool:Path
    origin:Path
    package:bytes
    snapshot:str
    capture:str
    image:str
    target:str
    formal:str
    old:int
    rows:tuple
    paths:tuple=()

    def menu(self):
        return [[j,r.issued,r.seen] for j,r in enumerate(self.rows,1)]

    def select(self,label):
        check(type(label) is str and label in BUCKETS)
        found=[r for r in self.rows if r.label==label]
        check(len(found)==1)
        return found[0]

    def candidate(self,*,snapshot,confirmed_id,confirmed_label,whole_statement,new):
        """The independent UI must bind these fields, not the suggestion channel."""
        check(whole_statement is True and snapshot==self.snapshot and type(new) is int and new>=0 and new!=self.old)
        row=self.select(confirmed_label)
        check(row.statement==confirmed_id)
        return self._replace(row,new)

    def candidate_at(self,*,snapshot,statement,command,path,label,read,issued,old,new,whole_statement):
        """Explicit placement is a separate authorization, never a label tie-break."""
        check(whole_statement is True and type(snapshot) is str and snapshot==self.snapshot)
        check(type(statement) is str and type(path) is str and type(label) is str)
        check(all(type(x) is int for x in (old,new,command,read,issued)))
        check(old==self.old and new>=0 and new!=old and len(self.rows)==len(self.paths))
        hits=[(r,p) for r,p in zip(self.rows,self.paths) if r.statement==statement]
        check(len(hits)==1)
        row,original_path=hits[0]
        check(path==original_path and row.pc==command and row.label==label)
        check((row.seen,row.issued)==(read,issued))
        return self._replace(row,new)

    def _replace(self,row,new):
        return checked_literal(self,row,new,lambda doc:atom(doc,row.statement,self.target,self.formal,row.operation))

def checked_literal(self,row,new,find_value):
    """Compare the complete candidate against the intended change, including its rebuilt site."""
    check(self.origin.read_bytes()==self.package)
    doc=parse(self.package)
    with tempfile.TemporaryDirectory() as folder:
        w=Path(folder);p=w/"base.ons";b=w/"after.obc";q=w/"candidate.ons"
        p.write_bytes(self.package)
        rev=run(self.tool,"replace-task-int",p,doc["revision"],q,row.statement,row.pc,
                self.target,self.formal,self.old,new).decode().strip()
        raw=q.read_bytes();after=parse(raw)
        value=find_value(doc)
        check(value==["integer",str(self.old)] and rev!=doc["revision"])
        value[1]=str(new);doc["revision"]=rev
        check(after==doc and p.read_bytes()==self.package)
        result=parse(run(self.tool,"build",q,b,"--review-tasks"))["taskFlow"]
        check(result["scanComplete"] and result["artifactSha256"]==digest(b.read_bytes()))
        check(any(r["start"].get("id")==row.statement and r["start"]["pc"]==row.pc
                  and r["target"].get("id")==self.target
                  and r["operation"]==row.operation for r in result["sites"]))
        check(self.origin.read_bytes()==self.package)
        return raw

def pinned_review(tool,package,capture,*,revision,stamp,image,target,formal,old):
    check(type(old) is int and old>=0 and type(capture) is bytes)
    origin=Path(package).resolve(strict=True)
    check(origin.suffix.lower()==".ons")
    package=origin.read_bytes()
    exe=Path(tool).resolve(strict=True)
    doc=parse(package)
    check(doc["revision"]==revision and doc["formatVersion"]==1 and digest(capture)==stamp)
    func,param=parameter(doc,target,formal)
    log=TaskAudit(io.BytesIO(capture),artifact_sha256=image,expected_digest=stamp)
    with tempfile.TemporaryDirectory() as folder:
        w=Path(folder);p=w/origin.name;p.write_bytes(package);b=w/"program.obc"
        flow=parse(run(exe,"build",p,b,"--review-tasks"))["taskFlow"]
        check(flow["scanComplete"] and digest(b.read_bytes())==image)
        observations=combine(log,flow)
    return exe,origin,package,doc,func,param,observations

def review(tool,package,capture,*,revision,stamp,image,target,formal,old):
    exe,origin,package,doc,func,param,observations=pinned_review(tool,package,capture,
            revision=revision,stamp=stamp,image=image,target=target,formal=formal,old=old)
    rows=[];paths=[]
    for r in observations:
        site=r["site"];src=site["start"]
        if site["target"].get("id")!=func:continue
        check(src["unit"]==site["target"]["unit"]==0 and src.get("id"))
        # Do not silently hide an unsupported sibling before claiming uniqueness.
        check(not r["denied"] and r["admitted"]>0 and site["status"]!="review")
        val=atom(doc,src["id"],func,param,site["operation"])
        if val==["integer",str(old)]:
            rows.append(Choice(src["id"],src["pc"],site["operation"],r["admitted"],r["readTickets"]))
            paths.append(src["path"])
    check(rows and len({r.statement for r in rows})==len(rows))
    key=json.dumps([revision,stamp,image,func,param,old,[r.__dict__ for r in rows]],sort_keys=True,separators=(",",":"))
    return Review(exe,origin,package,digest(key.encode()),stamp,image,func,param,old,tuple(rows),tuple(paths))
