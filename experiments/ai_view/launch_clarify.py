"""Ask a single observable question without asking the model to approve its own guess.
The answer produces an immutable preview or a hold, never an edit.
"""
from dataclasses import dataclass
import json
from launch_edit import check,digest
from launch_board import Board,board

def count(x):
    check(type(x) is int and x>=0)
    return x

@dataclass(frozen=True)
class Facts:
    read:int|None=None
    issued:int|None=None
    ratio:tuple[int,int]|None=None

    def matches(self,c):
        if self.read is not None:count(self.read)
        if self.issued is not None:check(count(self.issued)>0)
        if self.ratio is not None:
            check(type(self.ratio) is tuple and len(self.ratio)==2)
            n,d=self.ratio
            check(count(n)<=count(d) and d>0)
            if n*c.issued!=d*c.read:return False
        return (self.read is None or self.read==c.read) and (self.issued is None or self.issued==c.issued)

@dataclass(frozen=True)
class Question:
    panel:Board
    facts:Facts
    indices:tuple
    field:str
    key:str

    def choices(self):
        return tuple(getattr(self.panel.cards[i-1],self.field) for i in self.indices)

    def message(self):
        if self.field=="hold":return {"hold":"이 기록과 맞는 문장이 없습니다."}
        if self.field=="single":return {"preview":self.panel.cards[self.indices[0]-1].__dict__}
        title={"read":"지난 실행에서 결과를 읽은 표는 몇 장인가요?",
               "issued":"지난 실행에서 발급된 표는 몇 장인가요?",
               "label":"지난 실행에서 결과를 얼마나 읽었나요?"}
        return dict(key=self.key,question=title[self.field],options=[*sorted(self.choices()),"보류"])

    def answer(self,*,key,value):
        # The client keeps this object and its original review. Never rebuild
        # an index or a quantity from a model-supplied list of options.
        check(type(key) is str and key==self.key and self==clarify(self.panel,self.facts))
        check(self.field in ("read","issued","label"))
        if type(value) is str and value=="보류":return None
        if self.field=="label":check(type(value) is str)
        else:count(value)
        options=self.choices()
        check(options.count(value)==1)
        idx=self.indices[options.index(value)]
        return self.panel.propose(key=self.panel.key,index=idx)

def clarify(panel,facts=Facts()):
    """Fields are independent observations. Do not parse or trust free text here."""
    check(type(panel) is Board and type(facts) is Facts and panel==board(panel.request))
    ids=tuple(i for i,c in enumerate(panel.cards,1) if facts.matches(c))
    field="hold" if not ids else "single"
    if len(ids)>1:
        # Prefer a quantity over a label. A denominator alone may be enough.
        field=next(f for f in ("read","issued","label")
                   if len({getattr(panel.cards[i-1],f) for i in ids})==len(ids))
    raw=json.dumps(["omnis-question/1",panel.key,facts.__dict__,ids,field],
                   separators=(",",":"),sort_keys=True)
    return Question(panel,facts,ids,field,digest(raw.encode()))
