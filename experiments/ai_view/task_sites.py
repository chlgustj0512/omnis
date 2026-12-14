"""Bind possible wait statements to one recorded execution, never rerun it.
All compiler calls see the same frozen bytes, even if an editor saves a new
version during inspection. Do not treat an unobserved branch as dead code."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
from task_audit import TaskAudit,require

CONTEXT={"task.start":"child","task.scope":"scope","task.cleanup":"cleanup"}

def freeze(work,index,path):
    path=Path(path).resolve(strict=True)
    sub=work/str(index);sub.mkdir()
    target=sub/path.name
    target.write_bytes(path.read_bytes())
    return target

def key(site):
    # Consumer paths can be unpinned. Unit+path must still agree, including
    # a stable ID whenever one is present. Library IDs are compulsory.
    require(not site["unit"] or site.get("id"))
    return site["unit"],site["path"],site.get("id")

def combine(log,source,context):
    require(source["analysis"]=="possible" and source["view"]=="sites")
    require(source["filter"]==dict(operation="task.wait",context=context))
    header=log.header
    require(key(source["selected"])==(header["entryUnit"],header["entryPath"],header.get("entryId")))
    by_id={};rows=[]
    for item in source["sites"]:
        site=item["statement"];identifier=key(site)
        require(identifier not in by_id)
        if site["unit"]:
            require(source["units"][site["unit"]]["packageId"]==item["packageId"])
        row=dict(unit=site["unit"],path=site["path"],occurrences=item["occurrences"],parks=0,reads=0)
        if "id" in site:row["id"]=site["id"]
        by_id[identifier]=row;rows.append(row)
    for ticket in log.tickets.values():
        for event in ticket["activity"]:
            if event["event"] not in ("park","read"):continue
            actor=event["actor"]
            actual=CONTEXT[log.tickets[actor]["operation"]] if actor else "current"
            if actual!=context:continue
            identifier=key(log.sites[event["site"]])
            require(identifier in by_id)
            row=by_id[identifier];row["parks" if event["event"]=="park" else "reads"]+=1
    result=dict(captureSha256=log.digest,artifactSha256=header["artifactSha256"],context=context,
                possible=len(rows),observed=sum(bool(r["parks"] or r["reads"]) for r in rows),sites=rows)
    for k in ("units","lockSha256","sourceTextSha256","revision","packageId"):
        if k in source:result[k]=source[k]
    return deepcopy(result)

def wait_sites(tool,source,capture,*,stamp,contexts,lock=None,libraries=()):
    """A single rebuild checks the capture's image for every requested view."""
    contexts=tuple(contexts)
    require(contexts and len(contexts)==len(set(contexts)) and set(contexts)<={"current","child","scope","cleanup"})
    require(bool(lock)==bool(libraries) and bool(stamp))
    exe=Path(tool).resolve(strict=True)
    def run(*args):
        return subprocess.run([exe,*args],capture_output=True,timeout=180,check=True).stdout
    with tempfile.TemporaryDirectory() as folder:
        w=Path(folder)
        src=freeze(w,"source",source)
        flags=[]
        if lock:
            frozen=freeze(w,"lock",lock)
            libs=[freeze(w,i,path) for i,path in enumerate(libraries)]
            flags=["--lock",frozen]
            for lib in libs:flags.extend(["--library",lib])
        image=w/"review.obc"
        run("build",src,image,*flags)
        with Path(capture).open("rb") as lines:
            log=TaskAudit(lines,artifact_sha256=sha256(image.read_bytes()).hexdigest(),expected_digest=stamp)
        require(log.header["entryUnit"]==0)
        selector=log.header.get("entryId",log.header["entryPath"])
        query=["effects-linked",selector,frozen,src,*libs] if lock else ["effects",src,selector]
        return [combine(log,json.loads(run(*query,"--sites","task.wait",ctx)),ctx) for ctx in contexts]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("tool",type=Path);p.add_argument("source",type=Path);p.add_argument("capture",type=Path)
    p.add_argument("--sha256",required=True);p.add_argument("--lock",type=Path)
    p.add_argument("--library",action="append",default=[],type=Path)
    p.add_argument("--context",action="append")
    a=p.parse_args()
    print(json.dumps(wait_sites(a.tool,a.source,a.capture,stamp=a.sha256,contexts=a.context or ["current"],
                               lock=a.lock,libraries=a.library),separators=(",",":"),ensure_ascii=False))
if __name__=="__main__":main()
