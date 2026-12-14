"""Independent scope selection before a model can propose a read category.
Trusted UI input and model output are separate channels. Nothing is published.
The caller retains the immutable request object through final confirmation.
"""
from dataclasses import dataclass
from launch_edit import BUCKETS,Choice,Review,check,parse,review

SCOPE_CHOICES=("문장 전체","특정 회차","미정")
MOVES={"none":"없음","some":"일부","all":"전부","stop":None}
RULE=("해당 문장의 과거 포장 결과 열람 비율만 분류하세요. "
      "none=읽은 표가 0장, some=읽은 표와 안 읽은 표가 모두 있음, all=모두 읽음, stop=불명확. "
      "수량을 적용할 횟수는 무시하세요. move에 영어 한 단어만 쓰세요.")
SCHEMA={"type":"object","properties":{"move":{"type":"string","enum":list(MOVES)}},
        "required":["move"],"additionalProperties":False}

def preflight(scope):
    """Call before opening the document, sending context, or invoking tools."""
    if scope is None:return "범위 미정"
    check(type(scope) is str and scope in SCOPE_CHOICES)
    return {"문장 전체":"검토","특정 회차":"회차 변경 미지원","미정":"범위 미정"}[scope]

def recommendation(raw):
    # No IDs, new numbers, permissions, or scope fields on this channel.
    check(type(raw) is str)
    v=parse(raw)
    check(type(v) is dict and set(v)=={"move"} and type(v["move"]) is str and v["move"] in MOVES)
    return MOVES[v["move"]]

@dataclass(frozen=True)
class Request:
    view:Review
    scope:str
    new:int
    selected:str|None

    def propose(self,reply=None):
        check(preflight(self.scope)=="검토")
        if self.selected is not None:
            check(reply is None)
            label=self.selected
        else:
            label=recommendation(reply)
        return None if label is None else self.view.select(label)

    def confirm(self,choice,*,snapshot,statement,label,scope,new):
        """The UI rechecks both what the user saw and which edit they approved."""
        check(type(choice) is Choice and choice==self.view.select(label))
        check(preflight(scope)=="검토" and scope==self.scope and type(new) is int and new==self.new)
        check(self.selected is None or label==self.selected)
        return self.view.candidate(snapshot=snapshot,confirmed_id=statement,confirmed_label=label,
                                   whole_statement=True,new=self.new)

def prepare(tool,package,capture,*,scope,new,selected=None,**pins):
    """Unselected scope or an individual occurrence cannot open an editor."""
    if preflight(scope)!="검토":return None
    check(type(new) is int and new>=0 and new!=pins["old"])
    check(selected is None or type(selected) is str and selected in BUCKETS)
    view=review(tool,package,capture,**pins)
    if selected is not None:view.select(selected)
    return Request(view,scope,new,selected)
