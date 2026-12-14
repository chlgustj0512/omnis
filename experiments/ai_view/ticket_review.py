"""Inspect one local artifact against a trusted recording. No guest execution or patch.
A confirmed view is an explicit choice from the caller's UI, never a model prediction.
The compiler and both expected digests must come from a trusted source."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
from task_audit import COUNT_KEYS,WAITABLE,TaskAudit,require,fields
from task_sites import key,freeze

def answer(log,*,confirmed=None):
    """Without a scope show alternatives even if two counts happen to coincide."""
    if confirmed is not None:
        return log.count(confirmed)
    v=log.review()
    return dict(status="needs-choice",choices={k:log.count(k)["count"] for k in COUNT_KEYS},
                unreadAndUnsettled=v["both"],unreadOrUnsettled=v["distinct"])

def point(row):
    require(type(row["unit"]) is int and row["unit"]>=0)
    return key(row)

def combine(log,flow):
    """The report comes directly from the checked compiler, not model-supplied JSON."""
    h=log.header
    require(flow["format"]=="omnis-task-flow/1" and flow["assumption"]=="admitted")
    require(h["artifactSha256"]==flow["artifactSha256"] and len(flow["sites"])==flow["count"])
    require((h["entryUnit"],h["entryPath"],h.get("entryId"))==point(flow["entry"]))
    table={}
    for site in flow["sites"]:
        src=site["start"];pc=src["pc"]
        require(type(pc) is int and pc>=0 and site["operation"] in WAITABLE)
        k=point(src),pc
        require(k not in table)
        table[k]=dict(site=site,admitted=0,denied={},readTickets=0,reads=0,unreadErrors=0,unsettled=0)
    for r in (*log.tickets.values(),*log.denials):
        if r["operation"] not in WAITABLE:continue
        k=point(log.sites[r["site"]]),r["pc"]
        require(k in table)
        row=table[k];site=row["site"]
        require(site["operation"]==r["operation"] and point(site["target"])==point(log.sites[r["target"]]))
        if site["status"]=="refused":require(r.get("reason")=="budget")
        if "reason" in r:
            denied=row["denied"];why=r["reason"]
            denied[why]=denied.get(why,0)+1
            continue
        row["admitted"]+=1;row["reads"]+=r["reads"];row["readTickets"]+=bool(r["reads"])
        if r["outcome"]!="done":
            row["unreadErrors"]+=not r["reads"]
            row["unsettled"]+=bool(r["owner"] and not r["settled"])
    v=log.review()
    for field,keyname in [("unreadErrors","unread"),("unsettled","unsettled")]:
        require(sum(t[field] for t in table.values())==v[keyname])
    return deepcopy(list(table.values()))

def inspect(tool,image,capture,*,stamp,artifact,entry=None):
    require(type(stamp) is str and len(stamp)==64 and type(artifact) is str and len(artifact)==64)
    with tempfile.TemporaryDirectory() as f:
        snap=freeze(Path(f),0,image)
        require(sha256(snap.read_bytes()).hexdigest()==artifact)
        with Path(capture).open("rb") as file:
            log=TaskAudit(file,artifact_sha256=artifact,expected_digest=stamp)
        cmd=[Path(tool).resolve(strict=True),"check-tasks",snap]
        if entry is not None:cmd.append(entry)
        flow=json.loads(subprocess.run(cmd,capture_output=True,check=True,timeout=180).stdout,object_pairs_hook=fields)
        rows=combine(log,flow)
    return log,rows

# This optional wire view can only be verified against its retained snapshot.
# The ordinal has no meaning in an edit command. Keep all nested provenance.
COLUMNS=("site","admitted","denied","readTickets","reads","unreadErrors","unsettled")
def as_table(rows):
    require(all(tuple(row)==COLUMNS for row in rows))
    return dict(columns=list(COLUMNS),rows=[[r[c] for c in COLUMNS] for r in rows])

def expand(table):
    require(type(table) is dict and set(table)=={"columns","rows"} and table["columns"]==list(COLUMNS))
    require(type(table["rows"]) is list and all(type(r) is list and len(r)==len(COLUMNS) for r in table["rows"]))
    return [dict(zip(COLUMNS,r,strict=True)) for r in table["rows"]]

# A task-specific index. Full evidence stays local, and order is not an ID.
def index_rows(rows):
    columns=["unit","path","pc","status",*COLUMNS[1:]]
    data=[]
    for row in rows:
        src=row["site"]["start"]
        data.append([src["unit"],src["path"],src["pc"],row["site"]["status"],*(row[c] for c in COLUMNS[1:])])
    return dict(columns=columns,rows=data)

METRICS=("admitted","reads","readTickets","unreadErrors","unsettled")
def lookup(rows,at,*,confirmed=None):
    """Resolve only inside the current artifact+capture. The UI owns 'confirmed'."""
    require(type(at) is dict and set(at)=={"unit","path","pc"})
    require(all(type(at[k]) is int and at[k]>=0 for k in ("unit","pc")) and type(at["path"]) is str)
    matches=[row for row in rows if all(row["site"]["start"][k]==v for k,v in at.items())]
    require(len(matches)==1)
    row=matches[0]
    if confirmed is None:
        return dict(at=at,status="needs-choice",choices={k:row[k] for k in METRICS})
    require(type(confirmed) is str and confirmed in METRICS)
    return dict(at=at,metric=confirmed,count=row[confirmed])

def report(log,rows,*,confirmed=None,detail=False,table=False,index=False):
    result=dict(artifactSha256=log.header["artifactSha256"],captureSha256=log.digest,
                response=answer(log,confirmed=confirmed))
    require(not index or not (table or detail))
    require(not table or detail)
    if index:result["ticketIndex"]=index_rows(rows)
    if detail:result["ticketSites"]=as_table(rows) if table else rows
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument("tool",type=Path);p.add_argument("image",type=Path);p.add_argument("capture",type=Path)
    p.add_argument("--sha256",required=True);p.add_argument("--artifact-sha256",required=True)
    p.add_argument("--entry")
    detail=p.add_mutually_exclusive_group()
    detail.add_argument("--sites",action="store_true");detail.add_argument("--table",action="store_true")
    detail.add_argument("--index",action="store_true")
    p.add_argument("--confirmed-view",choices=tuple(COUNT_KEYS),action="append")
    p.add_argument("--at",nargs=3,metavar=("UNIT","PATH","PC"),action="append")
    p.add_argument("--confirmed-metric",choices=METRICS,action="append")
    a=p.parse_args()
    if a.at and (len(a.at)!=1 or a.sites or a.table or a.index or a.confirmed_view):
        p.error("시작 위치 조회와 전체 조회 옵션을 함께 쓸 수 없습니다.")
    if a.confirmed_metric and (not a.at or len(a.confirmed_metric)!=1):
        p.error("한 시작 위치에서 집계 기준을 하나만 지정하세요.")
    if a.confirmed_view and len(a.confirmed_view)!=1:p.error("집계 기준은 하나만 지정하세요.")
    try:
        log,rows=inspect(a.tool,a.image,a.capture,stamp=a.sha256,artifact=a.artifact_sha256,entry=a.entry)
        if a.at:
            unit,path,pc=a.at[0]
            at=dict(unit=int(unit),path=path,pc=int(pc))
            response=lookup(rows,at,confirmed=a.confirmed_metric[0] if a.confirmed_metric else None)
            v=dict(artifactSha256=log.header["artifactSha256"],captureSha256=log.digest,response=response)
        else:
            v=report(log,rows,confirmed=a.confirmed_view[0] if a.confirmed_view else None,
                     detail=a.sites or a.table,table=a.table,index=a.index)
    except (OSError,ValueError,subprocess.SubprocessError,KeyError,TypeError) as error:
        p.error("실행 파일과 기록, 조회 도구를 확인하세요. "+str(error))
    print(json.dumps(v,separators=(",",":"),ensure_ascii=False))
if __name__=="__main__":main()
