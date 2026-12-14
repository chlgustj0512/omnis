"""Whole-statement choices pinned to a local, immutable task review.

Only the trusted client confirms. A proposal has no write operation.
The short index is meaningful only with the board fingerprint.
"""
from dataclasses import dataclass,replace
import json
from launch_edit import check,digest
from launch_scope import Request
from launch_preview import preview,approve

@dataclass(frozen=True)
class Board:
    request:Request
    cards:tuple
    key:str

    def display(self):
        return dict(key=self.key,scope=self.request.scope,old=self.request.view.old,new=self.request.new,
                    fields=["번호","문장","명령","읽음","발급","구분"],
                    rows=[[i,c.statement,c.command,c.read,c.issued,c.label] for i,c in enumerate(self.cards,1)])

    def propose(self,*,key,index):
        check(type(key) is str and self.key==key and type(index) is int and 1<=index<=len(self.cards))
        return self.cards[index-1]

    def candidate(self,*,key,index,label,scope,read,issued,new):
        card=self.propose(key=key,index=index)
        # Independent confirmation must match a unique row on this board.
        check(type(label) is str and label==card.label and type(scope) is str)
        return approve(self.request,card,statement=card.statement,scope=scope,
                       expected_read=read,expected_issued=issued,new=new)

def board(request):
    check(type(request) is Request and request.selected is None and request.scope=="문장 전체")
    # A repeated label makes confirmation ambiguous. Do not silently hide it.
    cards=tuple(preview(replace(request,selected=row.label)) for row in request.view.rows)
    check(bool(cards))
    raw=json.dumps(["omnis-board/1",request.view.snapshot,request.scope,request.new,
                    [c.__dict__ for c in cards]],sort_keys=True,separators=(",",":"))
    return Board(request,cards,digest(raw.encode()))
