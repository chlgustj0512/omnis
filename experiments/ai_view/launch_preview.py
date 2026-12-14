"""Scoped read-only suggestions. A separate UI must confirm an immutable card.
This module cannot infer permission to edit from model-generated fields."""
from dataclasses import dataclass
from launch_edit import check,parse
from launch_scope import Request,recommendation

NAMES={"모두":"전부","일부":"일부","없음":"없음","불명확":None}
RULE=("포장 결과를 읽은 비율을 묻습니다. 전부 읽음은 모두, 한 건도 안 읽음은 없음, "
      "읽은 것과 안 읽은 것이 섞이면 일부, 비율이 안 나오면 불명확입니다. "
      "수량은 무시하고 move에 한 단어만 답하세요.")
SCHEMA={"type":"object","properties":{"move":{"type":"string","enum":list(NAMES)}},
        "required":["move"],"additionalProperties":False}

def interpret(reply,language):
    check(type(language) is str and language in ("ko","en") and type(reply) is str)
    if language=="en":return recommendation(reply)
    result=parse(reply)
    check(type(result) is dict and set(result)=={"move"} and type(result["move"]) is str and result["move"] in NAMES)
    return NAMES[result["move"]]

@dataclass(frozen=True)
class Preview:
    snapshot:str
    statement:str
    command:int
    label:str
    issued:int
    read:int
    scope:str
    old:int
    new:int

def preview(request,*,reply=None,language="en"):
    """Zero calls for a direct selection. Unknown instructions have no card."""
    check(type(request) is Request and request.scope=="문장 전체")
    if request.selected is not None:
        choice=request.propose(reply)
    else:
        label=interpret(reply,language)
        if label is None:return None
        choice=request.view.select(label)
    return Preview(request.view.snapshot,choice.statement,choice.pc,choice.label,choice.issued,choice.seen,
                   request.scope,request.view.old,request.new)

def approve(request,card,*,statement,scope,expected_read,expected_issued,new):
    """Confirmation fields come from the independent UI, never the recommendation."""
    check(type(request) is Request and type(card) is Preview)
    check(type(expected_read) is int and type(expected_issued) is int and type(statement) is str)
    check(type(card.read) is int and type(card.issued) is int and type(card.command) is int)
    check(type(card.old) is int and type(card.new) is int)
    row=request.view.select(card.label)
    check(card.old==request.view.old and card.new==request.new and card.scope==request.scope)
    check(card.statement==statement==row.statement and card.command==row.pc)
    check(card.read==expected_read==row.seen and card.issued==expected_issued==row.issued)
    return request.confirm(row,snapshot=card.snapshot,statement=statement,scope=scope,label=card.label,new=new)
