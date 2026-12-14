"""Propose a query on the pinned calls. A query never carries approval or updates a file."""
from slot_pick import panel
from launch_edit import check,parse

RULE=("호출을 직접 고르지 말고 요청에 명시된 위치 조건 하나만 JSON으로 전달하세요. "
      "by는 왼쪽 또는 오른쪽에서 센 순서, 명령 번호, 읽음 횟수, 발급 횟수 중 하나이고 n은 해당 수입니다. "
      "호출 번호는 왼쪽부터 1입니다. 조건이 불분명하거나 여러 조건이 필요하면 보류와 0을 쓰세요. 입력 a만 바꿀 수 있습니다.")
SCHEMA={"type":"object","properties":{
    "by":{"type":"string","enum":["왼쪽","오른쪽","명령","읽음","발급","보류"]},
    "n":{"type":"integer","minimum":0}},"required":["by","n"],"additionalProperties":False}

def locate(views,*,key,reply):
    """0 means abstain. Return only a one-based proposal for the ordinary preview."""
    check(type(key) is str and type(reply) is str and len(reply)<=512)
    book=panel(views)
    check(key==book.key)
    data=parse(reply)
    check(type(data) is dict and set(data)=={"by","n"})
    by,n=data["by"],data["n"]
    check(type(by) is str and type(n) is int and n>=0)
    if by=="보류":
        check(n==0)
        return 0
    if by in ("왼쪽","오른쪽"):
        if not 1<=n<=len(views):return 0
        return n if by=="왼쪽" else len(views)+1-n
    attr={"명령":"pc","읽음":"seen","발급":"issued"}.get(by)
    check(attr is not None)
    matches=[i for i,r in enumerate(views[0].rows,1) if getattr(r,attr)==n]
    return matches[0] if len(matches)==1 else 0
