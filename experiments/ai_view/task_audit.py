"""Read-only, in-memory queries on one verified audit-tasks --events capture.
No model call, no program rerun and no write capability. Integrity checks do
not authenticate who recorded the events. Use a previously saved SHA-256."""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
from wait_view import add_site,capture_header,integer

OPERATIONS={"task.start":"tasks","task.scope":"scopes","task.cleanup":"cleanups","file.close":"fileClosers"}
OUTCOMES={"done":"done","failed":"failed","resource":"resource","cancelled":"cancelled","child-failed":"childFailed"}
REASONS={"budget":"budget","no-scope":"noScope","capacity":"capacity"}
WAITABLE={"task.start","task.scope"}
COUNT_KEYS={"unread-errors":"unreadFailures","unsettled":"unsettledMemberFailures",
            "denials":"denied","cleanup-failures":"cleanupFailures"}

def require(ok):
    if not ok:raise ValueError("작업 기록의 판본, 순서 또는 합계가 맞지 않습니다.")

def fields(pairs):
    require(len(pairs)==len(dict(pairs)))
    return dict(pairs)

CAUSES=set(OUTCOMES.values())-{"cancelled"}|{"explicitCancel","rootCancel","scopeCancel"}

def pass_event(row,here,tickets,last):
    kind=row.get("kind")
    require(kind in ("call","spawn","return","body","entry","receive"))
    path=row.get("path")
    require(type(path) is list and len(path)<128 and all(type(k) is int and -1<=k<2**32 for k in path))
    info=dict(**here,event="pass",kind=kind,path=path)
    if kind in ("call","spawn"):
        info["slot"]=integer(row,"slot")
        require(info["slot"]<16)
    if kind in ("spawn","receive"):
        peer=info["peer"]=integer(row,"peer",1)
        require(peer in tickets and peer!=row["ticket"] and
                last==("admit" if kind=="spawn" else "read",peer,here["actor"],here["site"],here["pc"]))
    if kind=="body":require(here["actor"]>0)
    if kind=="entry":require(not here["actor"])
    require(set(row)==(set(info)-{"line"})|{"ticket"})
    return info

def verify_causes(end,tickets,counts):
    require(type(end.get("passesComplete")) is bool and integer(end,"passes")==counts["passes"])
    require(type(end.get("requireRead")) is bool and end.get("allTicketErrorsRead") is (not counts["unreadFailures"]))
    total=Counter();unread=Counter();root=Counter()
    for r in tickets.values():
        cause=r["cause"];total[cause]+=1
        if r["operation"] in WAITABLE and cause!="done" and not r["reads"]:
            unread[cause]+=1
            if not r["owner"]:root[cause]+=1
    for category,values,labels in (("byCause",total,CAUSES),("unreadByCause",unread,CAUSES-{"done"}),
                                   ("unreadRootByCause",root,CAUSES-{"done"})):
        require(type(end.get(category)) is dict and set(end[category])==labels)
        for k in labels:require(integer(end[category],k)==values[k])

class TaskAudit:
    def __init__(self,lines,*,artifact_sha256,expected_digest=None):
        self.sites={};self.tickets={};self.denials=[]
        header=end=last=None;digest=sha256()
        extended=False
        counts=Counter();finished=Counter();denied=Counter()
        pending={};members=Counter();active=peak=0
        def actor_owner(actor):
            if not actor:return 0
            require(actor in self.tickets and "outcome" not in self.tickets[actor])
            r=self.tickets[actor]
            require(r["operation"]!="file.close")
            return actor if r["operation"]!="task.start" else r["owner"]
        for no,raw in enumerate(lines,1):
            digest.update(raw);row=json.loads(raw,object_pairs_hook=fields)
            require(type(row) is dict and end is None)
            event=row.get("event")
            if not header:
                extended=row.get("format")=="omnis-task-audit/2"
                header=capture_header(row,"omnis-task-audit/2" if extended else "omnis-task-audit/1")
                require(header["artifactSha256"]==artifact_sha256)
                integer(row,"entryUnit");integer(row,"channelLimitBytes")
                require(isinstance(row.get("entryPath"),str) and type(row.get("fileGrants")) is bool)
                if "entryDataSha256" in row:require(re.fullmatch("[0-9a-f]{64}",row["entryDataSha256"]))
                continue
            if event=="result":end=row;continue
            if event=="site":
                add_site(self.sites,row);continue
            if extended and event=="automatic":
                ticket=integer(row,"ticket",1);actor=integer(row,"actor")
                require(ticket in self.tickets and set(row)=={"event","ticket","actor","origin"})
                r=self.tickets[ticket]
                require(r["operation"] in WAITABLE and "outcome" not in r and "origin" not in r)
                require(r["owner"]==actor and row["origin"]==("scope" if actor else "root"))
                if actor:require(actor_owner(actor)==actor)
                r["origin"]=row["origin"]
                r["activity"].append(dict(actor=actor,event=event,line=no,origin=row["origin"]))
                last=None
                continue
            require(event in ("admit","deny","request","read","park","finish") or (extended and event=="pass"))
            if event!="finish":
                actor=integer(row,"actor");owner=actor_owner(actor)
                site=integer(row,"site");pc=integer(row,"pc")
                require(site in self.sites and (actor not in pending or event=="read"))
                here=dict(actor=actor,site=site,pc=pc,line=no)
            if event=="pass":
                ticket=integer(row,"ticket",1)
                require(ticket in self.tickets and self.tickets[ticket]["operation"] in WAITABLE)
                self.tickets[ticket]["activity"].append(pass_event(row,here,self.tickets,last))
                counts["passes"]+=1
                continue
            last=(event,row.get("ticket"),row.get("actor"),row.get("site"),row.get("pc"))
            if event in ("admit","deny"):
                op=row.get("operation")
                require(op in OPERATIONS and integer(row,"owner")==owner)
                if op!="file.close":
                    target=integer(row,"target")
                    require(target in self.sites)
                    here["target"]=target
                else:require("target" not in row)
                here.update(owner=owner,operation=op)
                if event=="deny":
                    reason=row.get("reason")
                    require("ticket" not in row and reason in REASONS and op!="file.close")
                    if reason=="no-scope":require(op=="task.cleanup" and not owner)
                    self.denials.append(dict(**here,reason=reason))
                    denied[REASONS[reason]]+=1;continue
                ticket=integer(row,"ticket",1)
                require(ticket==len(self.tickets)+1 and "reason" not in row)
                if op not in WAITABLE:require(owner>0)
                self.tickets[ticket]=dict(ticket=ticket,**here,reads=0,parks=0,requests=0,accepted=0,settled=False,activity=[])
                members[owner]+=1;counts[OPERATIONS[op]]+=1
                active+=1;peak=max(peak,active);continue
            ticket=integer(row,"ticket",1);require(ticket in self.tickets)
            r=self.tickets[ticket]
            if event=="finish":
                outcome=row.get("outcome")
                require(outcome in OUTCOMES and "outcome" not in r and members[ticket]==0)
                if ticket in pending:require(outcome in ("cancelled","resource"))
                if r["accepted"]:require(outcome=="cancelled")
                if extended:
                    require(("origin" in r)==(outcome=="cancelled"))
                    r["cause"]=r["origin"]+"Cancel" if outcome=="cancelled" else OUTCOMES[outcome]
                r.update(outcome=outcome,finishLine=no)
                members[r["owner"]]-=1;active-=1
                finished[OUTCOMES[outcome]]+=1;continue
            require(r["operation"] in WAITABLE)
            action=dict(**here,event=event)
            if event=="request":
                accepted=row.get("accepted");require(type(accepted) is bool)
                if accepted:
                    require("outcome" not in r and not r["accepted"] and "origin" not in r)
                    if extended:r["origin"]="explicit"
                r["accepted"]+=int(accepted);counts["accepted"]+=int(accepted)
                r["requests"]+=1;counts["requests"]+=1
                action.update(accepted=accepted)
            elif event=="park":
                require("outcome" not in r and "outcome" not in row and actor!=ticket)
                pending[actor]=(ticket,site,pc)
                r["parks"]+=1;counts["parks"]+=1
            else:
                require("outcome" in r and r["outcome"]==row.get("outcome"))
                require(pending.pop(actor,(ticket,site,pc))==(ticket,site,pc))
                first=not r["reads"]
                settled=owner>0 and owner==r["owner"] and r["outcome"]!="done" and not r["settled"]
                require(row.get("first") is first and row.get("settled") is settled)
                if first:counts["distinctRead"]+=1
                if settled:counts["settledMembers"]+=1;r["settled"]=True
                counts["reads"]+=1;r["reads"]+=1
                action.update(first=first,settled=settled)
            r["activity"].append(action)
        require(header and end and active==0 and isinstance(end.get("value"),str))
        require(0 not in pending)
        for r in self.tickets.values():
            require("outcome" in r)
            if r["operation"] in WAITABLE:
                if not r["reads"]:
                    counts["unread"]+=1
                    if r["outcome"]!="done":
                        counts["unreadFailures"]+=1
                        if not r["owner"]:counts["unreadRootFailures"]+=1
                if r["owner"] and r["outcome"]!="done" and not r["settled"]:
                    counts["unsettledMemberFailures"]+=1
            elif r["outcome"]!="done":counts["cleanupFailures"]+=1
        counts.update(started=len(self.tickets),denied=len(self.denials),peak=peak,waits=counts["parks"])
        for k in ("tasks","scopes","cleanups","fileClosers","started","denied","peak","waits","parks",
                  "reads","distinctRead","requests","accepted","settledMembers","unsettledMemberFailures",
                  "cleanupFailures","unread","unreadFailures","unreadRootFailures"):
            require(integer(end,k)==counts[k])
        for key,known,actual in (("refusals",REASONS,denied),("outcomes",OUTCOMES,finished)):
            require(type(end.get(key)) is dict and set(end[key])==set(known.values()))
            for k in known.values():require(integer(end[key],k)==actual[k])
        if extended:verify_causes(end,self.tickets,counts)
        else:require(not {"byCause","unreadByCause","unreadRootByCause","passes","passesComplete","requireRead","allTicketErrorsRead"}.intersection(end))
        self.digest=digest.hexdigest()
        if expected_digest is not None:require(self.digest==expected_digest)
        self.header=header;self.end=end
        self._counts={kind:counts[key] for kind,key in COUNT_KEYS.items()}

    def count(self,kind):
        """A named answer within this already validated capture. No repeated ticket scan."""
        require(type(kind) is str and kind in self._counts)
        return dict(view=kind,count=self._counts[kind])

    def review(self):
        """The two meanings of unconfirmed overlap. Never infer one from the other."""
        unread=self._counts["unread-errors"];owner=self._counts["unsettled"]
        both=unread-self.end["unreadRootFailures"]
        require(0<=both<=owner)
        result=dict(captureSha256=self.digest,artifactSha256=self.header["artifactSha256"],
                    unread=unread,unsettled=owner,both=both,distinct=unread+owner-both,
                    cleanupFailures=self._counts["cleanup-failures"],denied=self._counts["denials"])
        if "passesComplete" in self.end:
            result.update(unreadByCause=self.end["unreadByCause"].copy(),passesComplete=self.end["passesComplete"])
        return result

    def view(self,kind="unread-errors",*,ticket=None,detail=False):
        if kind=="ticket":
            require(type(ticket) is int and ticket in self.tickets)
            rows=[self.tickets[ticket]]
        elif kind=="denials":rows=self.denials
        elif kind=="unread-errors":
            rows=[r for r in self.tickets.values() if r["operation"] in WAITABLE and not r["reads"] and r["outcome"]!="done"]
        elif kind=="unsettled":
            rows=[r for r in self.tickets.values() if r["operation"] in WAITABLE and r["owner"] and r["outcome"]!="done" and not r["settled"]]
        elif kind=="cleanup-failures":
            rows=[r for r in self.tickets.values() if r["operation"] not in WAITABLE and r["outcome"]!="done"]
        else:raise ValueError("지원하지 않는 조회입니다.")
        if kind!="ticket":require(ticket is None)
        sites={};records=[]
        for row in rows:
            item={k:v for k,v in row.items() if k!="activity" or detail}
            for use in [item,*item.get("activity",[])]:
                for k in ("site","target"):
                    if k in use:sites[use[k]]=self.sites[use[k]]
            records.append(item)
        result=dict(captureSha256=self.digest,artifactSha256=self.header["artifactSha256"],
                    view=kind,sites=list(sites.values()),records=records)
        if "passesComplete" in self.end:result["passesComplete"]=self.end["passesComplete"]
        return deepcopy(result)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture",type=Path);p.add_argument("--artifact",required=True,type=Path)
    p.add_argument("--sha256")
    display=p.add_mutually_exclusive_group()
    display.add_argument("--detail",action="store_true")
    display.add_argument("--count",action="store_true")
    group=p.add_mutually_exclusive_group()
    group.add_argument("--ticket",type=int)
    group.add_argument("--review",action="store_true")
    group.add_argument("--view",choices=tuple(COUNT_KEYS),default="unread-errors")
    a=p.parse_args()
    if a.review and (a.count or a.detail):p.error("--review는 두 집계를 함께 반환합니다.")
    if a.count and a.ticket is not None:p.error("--count는 --ticket과 함께 쓸 수 없습니다.")
    with a.capture.open("rb") as f:
        audit=TaskAudit(f,artifact_sha256=sha256(a.artifact.read_bytes()).hexdigest(),expected_digest=a.sha256)
    if a.review:result=audit.review()
    elif a.count:
        result=dict(captureSha256=audit.digest,artifactSha256=audit.header["artifactSha256"],**audit.count(a.view))
    else:result=audit.view("ticket" if a.ticket is not None else a.view,ticket=a.ticket,detail=a.detail)
    print(json.dumps(result,ensure_ascii=False,separators=(",",":")))
if __name__=="__main__":main()
