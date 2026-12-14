"""Trusted editor selection for direct launches inside a returned list.

A slot is one-based in the canonical list. Neither a displayed statement
number nor a program counter alone grants permission. No guest is executed.
"""
from dataclasses import dataclass,replace
from pathlib import Path
import json
from launch_edit import Choice,check,checked_literal,digest,parse,pinned_review

SCOPE="선택한 호출의 모든 실행"

def literals(doc,statement,target,formal):
    nodes=[n for n in doc["nodes"] if n["id"]==statement]
    check(len(nodes)==1 and nodes[0]["kind"]=="return")
    value=nodes[0]["attributes"]["value"]
    check(len(value)==4 and value[0]=="variant" and value[2]=="ok")
    seq=value[3]
    check(len(seq)==3 and seq[0]=="list" and len(seq[2])>=2)
    out=[]
    for item in seq[2]:
        check(len(item)==2 and item[0]=="propagate")
        op=item[1]
        check(len(op)==2 and op[0] in ("task.start","task.scope"))
        call=op[1]
        check(len(call)==3 and call[:2]==["call",target])
        # Every item must have exactly one direct launch. A nested or
        # computed argument could invalidate the ordering proof.
        check(all(len(v)==2 and v[0]=="integer" for _,v in call[2]))
        args=[v for key,v in call[2] if key==formal]
        check(len(args)==1)
        out.append((op[0],args[0]))
    return out

@dataclass(frozen=True)
class Selection:
    revision:str
    statement:str
    path:str
    slot:int

@dataclass(frozen=True)
class Calls:
    tool:Path
    origin:Path
    package:bytes
    capture:str
    image:str
    target:str
    formal:str
    old:int
    new:int
    selection:Selection
    rows:tuple
    key:str

    def _key(self):
        a=self.selection
        payload=["omnis-list-launch/1",digest(self.package),self.capture,self.image,
                 self.target,self.formal,self.old,self.new,SCOPE,a.__dict__,[r.__dict__ for r in self.rows]]
        return digest(json.dumps(payload,sort_keys=True,separators=(",",":")).encode())

    def _row(self):
        a=self.selection
        check(self.origin.read_bytes()==self.package and self.key==self._key())
        check(type(a.slot) is int and 1<=a.slot<=len(self.rows))
        return self.rows[a.slot-1]

    def menu(self):
        self._row()
        return dict(key=self.key,fields=["호출","명령","읽음","발급","시작"],
                    rows=[[k,r.pc,r.seen,r.issued,r.operation] for k,r in enumerate(self.rows,1)])

    def pick(self,*,key,slot):
        check(type(key) is str and key==self.key and type(slot) is int and slot==self.selection.slot)
        return self.preview()

    def preview(self):
        r=self._row()
        return dict(key=self.key,statement=r.statement,path=self.selection.path,slot=self.selection.slot,
                    command=r.pc,operation=r.operation,read=r.seen,issued=r.issued,scope=SCOPE,
                    old=self.old,new=self.new,target=self.target,formal=self.formal)

    def confirm(self,*,key,path,slot,command,read,issued,scope,old,new):
        r=self._row()
        check(all(type(x) is int for x in (slot,command,read,issued,old,new)))
        check(all(type(x) is str for x in (key,path,scope)))
        check((key,path,slot,command,read,issued,scope,old,new)==
              (self.key,self.selection.path,self.selection.slot,r.pc,r.seen,r.issued,SCOPE,self.old,self.new))
        # Derive the intended tree independently of the tool's PC lookup.
        return checked_literal(self,r,new,lambda doc:literals(doc,r.statement,self.target,self.formal)[slot-1][1])

def select(tool,package,capture,*,selection,stamp,image,target,formal,old,new):
    a=selection
    check(type(a) is Selection and type(a.slot) is int and a.slot>0)
    check(all(type(x) is str and x for x in (a.revision,a.statement,a.path)))
    check(type(new) is int and new>=0 and new!=old)
    exe,origin,raw,doc,func,param,items=pinned_review(tool,package,capture,revision=a.revision,
                                        stamp=stamp,image=image,target=target,formal=formal,old=old)
    args=literals(doc,a.statement,func,param)
    # core_ir.inc lowers list elements from left to right. Do not filter
    # by target before checking cardinality or hide a denied sibling.
    found=[x for x in items if x["site"]["start"].get("id")==a.statement]
    check(a.slot<=len(args)==len(found))
    rows=[]
    for (op,v),item in zip(args,sorted(found,key=lambda x:x["site"]["start"]["pc"])):
        s=item["site"];start=s["start"]
        check(start["path"]==a.path and start["unit"]==s["target"]["unit"]==0)
        check(s["target"].get("id")==func and s["operation"]==op and s["status"]!="review")
        check(item["admitted"]>0 and not item["denied"])
        rows.append(Choice(a.statement,start["pc"],op,item["admitted"],item["readTickets"]))
    check(len({r.pc for r in rows})==len(rows) and args[a.slot-1][1]==["integer",str(old)])
    view=Calls(exe,origin,raw,stamp,image,func,param,old,new,a,tuple(rows),"")
    return replace(view,key=view._key())
