"""Locate equal observations without letting a label choose a statement.

Keep the request and this panel in the trusted client. Only propose() accepts
an index. An independent confirmation supplies the displayed location and
counts. Like the label path, this returns a new candidate and never publishes.
"""
from dataclasses import dataclass
import json
from launch_edit import check,digest,BUCKETS
from launch_scope import Request
from launch_clarify import Facts

@dataclass(frozen=True)
class Located:
    key:str
    index:int
    path:str
    statement:str
    command:int
    operation:str
    label:str
    read:int
    issued:int
    scope:str
    old:int
    new:int

@dataclass(frozen=True)
class Locations:
    request:Request
    facts:Facts
    label:str|None
    indices:tuple
    key:str

    def display(self,*,compact=False):
        check(type(compact) is bool)
        if not self.indices:return {"hold":"이 기록과 맞는 문장이 없습니다."}
        view=self.request.view
        rows=[]
        for j,i in enumerate(self.indices,1):
            r=view.rows[i]
            row=[j,view.paths[i],r.seen,r.issued,r.label,r.operation]
            if not compact:row.extend([r.pc,r.statement])
            rows.append(row)
        return dict(key=self.key,scope=self.request.scope,old=view.old,new=self.request.new,
                    fields=["번호","위치","읽음","발급","구분","작업"]+([] if compact else ["명령","문장"]),rows=rows)

    def propose(self,*,key,index):
        check(type(key) is str and key==self.key and type(index) is int and 1<=index<=len(self.indices))
        check(self==locate(self.request,self.facts,self.label))
        i=self.indices[index-1]
        view=self.request.view
        row=view.rows[i]
        return Located(self.key,index,view.paths[i],row.statement,row.pc,row.operation,row.label,row.seen,
                       row.issued,self.request.scope,view.old,self.request.new)

    def confirm(self,proposal,*,key,path,read,issued,scope,old,new):
        # A position index from the suggestion channel cannot double as confirmation.
        check(type(proposal) is Located and proposal==self.propose(key=key,index=proposal.index))
        check(all(type(v) is int for v in (read,issued,old,new,proposal.read,proposal.issued,
                                             proposal.command,proposal.old,proposal.new)))
        check(type(scope) is str and scope==proposal.scope=="문장 전체")
        check(type(path) is str and path==proposal.path and self.request.view.paths.count(path)==1)
        check((read,issued,old,new)==(proposal.read,proposal.issued,proposal.old,proposal.new))
        view=self.request.view
        return view.candidate_at(snapshot=view.snapshot,statement=proposal.statement,command=proposal.command,
                   path=path,label=proposal.label,read=read,issued=issued,old=old,new=new,whole_statement=True)

def locate(request,facts=Facts(),label=None):
    check(type(request) is Request and request.scope=="문장 전체" and request.selected is None)
    check(type(facts) is Facts and (label is None or type(label) is str and label in BUCKETS))
    v=request.view
    check(len(v.rows)==len(v.paths)==len(set(v.paths)) and len(v.rows)>0)
    check(all(type(p) is str and p for p in v.paths))
    indices=tuple(i for i,c in enumerate(v.rows) if facts.matches(c) and (label is None or c.label==label))
    # Pin the full map, including the hidden siblings, so changing the subset
    # cannot give a previously issued short index a new meaning.
    frame=["omnis-locations/1",v.snapshot,v.paths,[r.__dict__ for r in v.rows],
           request.scope,v.old,request.new,facts.__dict__,label,indices]
    raw=json.dumps(frame,sort_keys=True,separators=(",",":"))
    return Locations(request,facts,label,indices,digest(raw.encode()))
