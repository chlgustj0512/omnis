"""Find the last executed write for a selected read in a native trace-value capture."""
import argparse
import hashlib
import json
from pathlib import Path

from file_sites import STATES,check_read
from wait_view import add_site,capture_header,integer


def history(lines, *, at=None, occurrence=None, actor=None, file_state=None, grant=None, digest=None):
    if (occurrence is not None and (type(occurrence) is not int or occurrence<1)
            or actor is not None and (type(actor) is not int or actor<0)
            or file_state is not None and file_state not in (*STATES,"all")
            or grant is not None and (file_state is None or type(grant) is not int or grant<1)):
        raise ValueError("확인할 읽기 순번·작업 번호·파일 상태 또는 입력 번호를 확인하세요.")
    sha=hashlib.sha256()
    sites,frames,groups={},{},{}
    ended=set()
    maximum=reads=writes=observations=matched=0
    header=result=selected=None

    def point(row,line,role):
        site=sites[row["site"]]
        value={k:site[k] for k in ("unit","path","id") if k in site}
        value.update(role=role,eventLine=line)
        if "pc" in row: value["pc"]=row["pc"]
        return value

    def observe(read,writer,frame,row,line,kind):
        nonlocal matched,selected
        if (at is not None and at not in (read["path"],read.get("id"))
                or actor is not None and actor!=row["actor"]): return
        matched+=1
        if occurrence is not None and occurrence!=matched: return
        sample={"actor":row["actor"],"depth":row["depth"],"enterLine":frame["enter"],
                "writer":writer,"read":read}
        if kind=="file-read":
            sample["file"]={k:row[k] for k in ("operation","state","code","osCode","grant","ticket","offset","bytes") if k in row}
            sample["file"]["eventLine"]=line
        if occurrence is not None:
            selected=sample
            return
        key=(read["unit"],read["path"],read["pc"],writer["unit"],writer["path"],writer.get("pc"),writer["role"],
             row.get("state"),row.get("grant"),row.get("code"))
        if key not in groups:
            groups[key]={"count":0,"first":sample}
        groups[key]["count"]+=1
        groups[key]["lastEventLine"]=line

    for line,raw in enumerate(lines,1):
        sha.update(raw)
        row=json.loads(raw)
        if not isinstance(row,dict) or result is not None: raise ValueError("invalid or trailing trace record")
        kind=row.get("event")
        if header is None:
            header=capture_header(row,"omnis-value-watch/1")
            if type(row.get("parameter")) is not bool or not isinstance(row.get("function"),str):
                raise ValueError("invalid watched function")
            integer(row,"slot"); integer(row,"unit")
        elif kind=="site": add_site(sites,row)
        elif kind=="result":
            started=integer(row,"started")
            if (not isinstance(row.get("value"),str) or frames or started<maximum or len(ended)!=started
                    or integer(row,"valueReads")!=reads or integer(row,"valueWrites")!=writes
                    or integer(row,"fileObservations")!=observations):
                raise ValueError("incomplete activations or inconsistent final counts")
            result=row
        else:
            owner=integer(row,"actor")
            if owner in ended: raise ValueError("event from a finished task")
            maximum=max(maximum,owner)
            if kind=="actor-end":
                if not owner: raise ValueError("invalid completed task")
                ended.add(owner)
                frames.pop(owner,None)
                continue
            depth=integer(row,"depth",1)
            if depth>64: raise ValueError("invalid call depth")
            active=frames.setdefault(owner,{})
            if kind=="leave":
                if depth not in active or max(active)!=depth: raise ValueError("unknown or still nested invocation")
                del active[depth]
                if not active: del frames[owner]
                continue
            if integer(row,"site") not in sites: raise ValueError("unknown statement")
            if kind=="enter":
                if active and depth<=max(active): raise ValueError("overlapping invocations")
                if "pc" in row:
                    integer(row,"pc")
                    caller=integer(row,"caller")
                    caller_depth=integer(row,"callerDepth",1)
                    if caller in ended or (caller==owner and caller_depth!=depth-1) or (caller!=owner and depth!=1):
                        raise ValueError("inconsistent caller")
                    maximum=max(maximum,caller)
                elif owner or depth!=1 or "caller" in row or "callerDepth" in row:
                    raise ValueError("invalid program entry")
                writer=None
                if header["parameter"]:
                    writer=point(row,line,"argument" if "pc" in row else "entry")
                    writer.update({k:row[k] for k in ("caller","callerDepth") if k in row})
                    writes+=1
                active[depth]={"enter":line,"writer":writer,"lastRead":None}
                continue
            if depth not in active or depth!=max(active): raise ValueError("event outside the current invocation")
            integer(row,"pc")
            frame=active[depth]
            if kind in ("write","element"):
                frame["writer"]=point(row,line,kind)
                frame["lastRead"]=None
                writes+=1
            elif kind=="read":
                if frame["writer"] is None: raise ValueError("read before an observed write")
                read=point(row,line,kind)
                frame["lastRead"]=read
                reads+=1
                if file_state is None: observe(read,frame["writer"],frame,row,line,kind)
            elif kind=="file-read":
                check_read(row,sites)
                read=frame["lastRead"]
                if read is None or read["pc"]+1!=row["pc"] or read["path"]!=sites[row["site"]]["path"] or read["unit"]!=sites[row["site"]]["unit"]:
                    raise ValueError("file offset has no corresponding observed load")
                observations+=1
                if file_state in ("all",row["state"]) and (grant is None or grant==row.get("grant")):
                    observe(read,frame["writer"],frame,row,line,kind)
                if row["state"]!="park": frame["lastRead"]=None
            else: raise ValueError("unknown watch event")
    fingerprint=sha.hexdigest()
    if result is None or (digest is not None and fingerprint!=digest): raise ValueError("incomplete or changed capture")
    if occurrence is not None and selected is None: raise ValueError("해당 순번의 읽기가 관찰되지 않았습니다.")
    out={k:header[k] for k in ("artifactSha256","packageRevision","function","unit","functionId","slot",
                                "parameter","declaration","declarationId") if k in header}
    out.update(captureSha256=fingerprint,matched=matched)
    if occurrence is None: out["groups"]=list(groups.values())
    else: out["occurrence"]=occurrence; out["selected"]=selected
    return out


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture",type=Path)
    p.add_argument("--at",help="source path or stable statement ID")
    p.add_argument("--occurrence",type=int,help="one-based occurrence among matching events")
    p.add_argument("--actor",type=int)
    p.add_argument("--file-state",choices=(*STATES,"all"))
    p.add_argument("--grant",type=int)
    p.add_argument("--artifact",type=Path)
    p.add_argument("--sha256")
    args=p.parse_args()
    try:
        with args.capture.open("rb") as src:
            packet=history(src,at=args.at,occurrence=args.occurrence,actor=args.actor,file_state=args.file_state,
                           grant=args.grant,digest=args.sha256)
        if args.artifact:
            with args.artifact.open("rb") as src:
                if hashlib.file_digest(src,"sha256").hexdigest()!=packet["artifactSha256"]: raise ValueError("program changed")
    except (ValueError,OSError) as err: p.exit(2,str(err)+"\n")
    print(json.dumps(packet,ensure_ascii=False,separators=(",",":")))
