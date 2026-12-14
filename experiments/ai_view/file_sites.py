"""Find observed file reads by symptom and input grant, without a known file ticket."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from wait_view import add_site, capture_header, integer


STATES = ("end", "error", "park", "data")
ERRORS = ("expired", "offset_range", "read_failed", "chunk_budget")


def check_read(row, sites):
    if integer(row, "site") not in sites:
        raise ValueError("unknown source statement")
    integer(row, "pc")
    integer(row, "actor")
    op, state, code = row.get("operation"), row.get("state"), row.get("code")
    if op not in ("byte","chunk") or state not in STATES:
        raise ValueError("unknown file observation")
    if (state=="error" and code not in ERRORS) or (state!="error" and "code" in row):
        raise ValueError("inconsistent read error")
    if code=="expired":
        if "ticket" in row or "grant" in row:
            raise ValueError("expired reader attributed to a live file")
    else:
        integer(row,"ticket",1)
        integer(row,"grant",1)
    if "offset" in row:
        if integer(row,"offset")>=2**63 or code=="offset_range":
            raise ValueError("invalid file offset")
    elif code not in ("offset_range","expired"):
        raise ValueError("missing file offset")
    if state=="data":
        size=integer(row,"bytes",1)
        if size>(4096 if op=="chunk" else 1):
            raise ValueError("invalid read size")
    elif "bytes" in row:
        raise ValueError("unexpected delivered bytes")
    if code=="read_failed":
        if integer(row,"osCode",1)>=2**32:
            raise ValueError("invalid OS error")
    elif "osCode" in row:
        raise ValueError("unexpected OS error")
    if (state=="park" or code=="chunk_budget") and op!="chunk":
        raise ValueError("only a chunk read can require chunk space")


def select_reads(lines, state, *, grant=None, code=None, expected_digest=None, include_result=False):
    if state not in (*STATES,"all") or (grant is not None and (type(grant) is not int or grant<1)):
        raise ValueError("choose a read state and a positive input number")
    if code is not None and (state!="error" or code not in ERRORS):
        raise ValueError("choose an error code only for the error state")
    digest=hashlib.sha256()
    sites,groups,leases={},{},{}
    header=result=None
    total=maximum=parks=refusals=0
    for line,raw in enumerate(lines,1):
        digest.update(raw)
        row=json.loads(raw)
        if not isinstance(row,dict) or result is not None:
            raise ValueError("invalid row or data after completion")
        event=row.get("event")
        if header is None:
            header=capture_header(row,"omnis-file-reads/1")
        elif event=="site":
            add_site(sites,row)
        elif event=="result":
            if (not isinstance(row.get("value"),str) or integer(row,"fileObservations")!=total
                    or integer(row,"started")<maximum):
                raise ValueError("inconsistent final file observation count")
            if any(k in row for k in ("chunkParks","chunkRefusals","chunkLimitBytes","chunkPeakBytes")) or parks or refusals:
                if (integer(row,"chunkParks")!=parks or integer(row,"chunkRefusals")!=refusals
                        or integer(row,"chunkPeakBytes")>integer(row,"chunkLimitBytes")):
                    raise ValueError("inconsistent chunk pressure")
            result=row
        elif event=="file-read":
            check_read(row,sites)
            total+=1
            ticket,source=row.get("ticket"),row.get("grant")
            maximum=max(maximum,row["actor"],ticket or 0)
            if ticket is not None and leases.setdefault(ticket,source)!=source:
                raise ValueError("one file ticket attributed to two inputs")
            parks+=row["state"]=="park"
            refusals+=row.get("code")=="chunk_budget"
            if (state!="all" and row["state"]!=state) or (grant is not None and source!=grant) or (code and row.get("code")!=code):
                continue
            key=tuple(row.get(k) for k in ("site","pc","actor","ticket","operation","state","code","osCode"))
            origin=sites[row["site"]]
            if key not in groups:
                groups[key]={k:row[k] for k in ("pc","actor","ticket","grant","operation","state","code","osCode") if k in row}
                groups[key].update(statement={k:origin[k] for k in ("unit","path","line","id") if k in origin},
                                   count=0,firstLine=line)
            group=groups[key]
            group["count"]+=1
            group["lastLine"]=line
            if "offset" in row:
                group.setdefault("firstOffset",row["offset"])
                group["lastOffset"]=row["offset"]
        else:
            raise ValueError("unknown file trace event")
    fingerprint=digest.hexdigest()
    if result is None or (expected_digest is not None and fingerprint!=expected_digest):
        raise ValueError("incomplete or changed capture")
    packet={k:header[k] for k in ("artifactSha256","packageRevision") if k in header}
    if include_result:
        packet["result"]=result["value"]
    return {**packet,"captureSha256":fingerprint,"matches":list(groups.values())}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture",type=Path)
    p.add_argument("--state",choices=(*STATES,"all"),required=True)
    p.add_argument("--grant",type=int,help="one-based position of the --read-file input")
    p.add_argument("--code",choices=ERRORS)
    p.add_argument("--sha256")
    p.add_argument("--artifact",type=Path,help="require the exact file used for this capture")
    view=p.add_mutually_exclusive_group()
    view.add_argument("--origins",action="store_true",help="expand offset sources and uses in the matching ONS package")
    view.add_argument("--choices",action="store_true",help="show static edit choices and relevant source rows at this revision")
    args=p.parse_args()
    try:
        with args.capture.open("rb") as stream:
            result=select_reads(stream,args.state,grant=args.grant,code=args.code,expected_digest=args.sha256)
        if args.origins or args.choices:
            from file_offset_sources import choice_ticket, scope_choices, value_flow
            from omnis_view import EXE, native
            if args.artifact is None or "packageRevision" not in result:
                raise ValueError("출처를 조회하려면 이 기록과 같은 정규 패키지(--artifact)가 필요합니다.")
            data=args.artifact.read_bytes()
            if hashlib.sha256(data).hexdigest()!=result["artifactSha256"]:
                raise ValueError("program file changed")
            with tempfile.TemporaryDirectory() as folder:
                frozen=Path(folder)/"snapshot.ons"
                frozen.write_bytes(data)
                ids=dict.fromkeys(x["statement"].get("id") for x in result["matches"])
                if None in ids or json.loads(data).get("revision")!=result["packageRevision"]:
                    raise ValueError("기록의 문장 주소와 패키지 판본을 확인하세요.")
                key="choices" if args.choices else "origins"
                result[key]=[]
                rows=native("show",frozen,"--compact").splitlines() if args.choices and ids else []
                for uid in ids:
                    flow=value_flow(EXE,frozen,uid)
                    if flow["selected"]["id"]!=uid or flow["revision"]!=result["packageRevision"]:
                        raise ValueError("조회한 문장이나 판본이 기록과 다릅니다.")
                    if args.choices:
                        shown=scope_choices(flow,rows)
                        shown["choiceSet"]=choice_ticket(result["captureSha256"],shown["statement"],shown["staticOptions"])
                        result[key].append(shown)
                    else:
                        result[key].append(flow)
        elif args.artifact:
            with args.artifact.open("rb") as stream:
                if hashlib.file_digest(stream,"sha256").hexdigest()!=result["artifactSha256"]:
                    raise ValueError("program file changed")
    except (ValueError,OSError,subprocess.TimeoutExpired) as exc:
        p.exit(2,str(exc)+"\n")
    print(json.dumps(result,ensure_ascii=False,separators=(",",":")))


if __name__=="__main__":
    main()
