"""Offline single-candidate preview. Does not infer permission, select ties or publish."""
import argparse
import json
from pathlib import Path
import re
import sys
import subprocess

# Propose only a number literally marked as the destination. The actual
# comparison to the unmodified text is made by Omnis in AmountGuard.finish.
GOAL=re.compile(r"(?<!\S)(0|[1-9][0-9]{0,2}(?:,[0-9]{3})+|[1-9][0-9]*) *원으로(?:만|요)?(?=[\s.,!?;]|$)")
PENDING=re.compile(r"나중|아직|확답|대기|보류|미정|취소|말고|하지\s*마|마세요|금지|검토만|예시|예컨대|허락|추후|다음에|아니라|예정|승인\s*(?:후|전)")

class Suggestion:
    def __init__(self,request):
        self.request=request
        self.options=[]
        self.reason=None

    def answer(self,messages,_,turn):
        def send(**action):
            return dict(answer=json.dumps(action,ensure_ascii=False,separators=(",",":")))
        def ask(why):
            self.reason=why
            return send(tool="ask")
        if turn==0:
            if PENDING.search(self.request):return ask("변경 시점과 의사를 확인해 주세요.")
            return send(tool="list")
        if turn!=1:return ask("편집기에서 제안을 받아들이지 않았습니다.")
        out=json.loads(messages[-1]["content"])
        if not isinstance(out,dict):return ask("조회 결과를 해석할 수 없습니다.")
        choices=out.get("편집후보",[])
        self.options=[dict(name=r["함수"],values=r["values"],callers=r["직접호출자"]) for r in choices]
        if len(choices)!=1:
            return ask(out.get("확인필요") or "수정할 위치가 하나로 정해지지 않았습니다. 함수 이름을 확인해 주세요.")
        row,=choices
        values=row["values"]
        if len(values)!=1 or type(values[0])!=int:
            return ask("어느 숫자를 변경해야 하는지 확인해 주세요.")
        matches=GOAL.findall(self.request)
        if len(matches)!=1 or len(matches[0])>1024:
            return ask("목표 금액을 한 번만 ‘금액원으로’ 형태로 알려 주세요.")
        new=int(matches[0].replace(",",""))
        if new==values[0]:return ask("이미 해당 금액입니다. 수정할 위치와 금액을 확인해 주세요.")
        return send(tool="edit",target=row["target"],at=1,old=values[0],new=new)

def inspect_request(app,request,preview):
    driver=Suggestion(request)
    result=preview(app,request,driver.answer)
    if result["saved"] or result["status"] not in ("review","ask","stale"):
        raise ValueError("E_PREVIEW")
    if result["status"]=="review":
        note=result.get("amount")
        if not note or note["code"]!=0 or len(driver.options)!=1:
            raise ValueError("E_GUARD")
        if str(note["quotes"]["goal"]["value"])!=result["change"]["new"]:
            raise ValueError("E_GOAL")
    if driver.reason and result["status"]=="ask":
        result["question"]=driver.reason
    return dict(result,options=driver.options,modelCalls=0)

def main():
    here=Path(__file__).resolve().parent
    sys.path.insert(0,str(here))
    import ask,review
    parser=argparse.ArgumentParser(description="조회한 후보와 원문 목표가 하나일 때만 제안합니다.")
    parser.add_argument("--request")
    parser.add_argument("--source",type=Path)
    parser.add_argument("--lock",type=Path)
    parser.add_argument("--library",type=Path,action="append")
    parser.add_argument("--json",action="store_true")
    opts=parser.parse_args()
    if any([opts.source,opts.lock,opts.library]):
        if not all([opts.source,opts.lock,opts.library]):parser.error("원문, 잠금 파일, 꾸러미를 모두 지정하세요.")
        source,lock,libs=opts.source,opts.lock,opts.library
    else:
        d=here/"위치찾기"
        source,lock,libs=d/"program.omni",d/"omnis.lock",[d/"unit1.ons",d/"unit2.ons"]
    text=opts.request
    if not text:
        if opts.json or not sys.stdin.isatty():parser.error("요청을 입력하세요.")
        if not opts.source:
            print("예시   수동 포장 한 개당 비용을 174원에서 201원으로 올려 줘.")
            print("예시   수동 포장 한 개당 비용이 175원일 때만 201원으로 올려 줘.")
        text=input("변경 요청을 입력하세요. ")
        if not text.strip():return
    result=inspect_request(review.Review(source,lock,libs),text,ask.preview)
    if opts.json:
        print(json.dumps(result,ensure_ascii=False))
        return
    if result["status"]=="review":
        x=result["change"]
        print("검토할 제안",x["alias"]+"::"+x["function"],x["old"],"→",x["new"])
        print("위치와 수정 의사를 사람이 확인해야 합니다. 실행 결과는 검증하지 않았습니다.")
    else:
        print(result.get("question") or result.get("reason"))
        for x in result["options"]:
            print(x["name"],x["values"],", ".join(x["callers"]))
    print("AI에 보내지 않았고 파일에 저장하지 않았습니다.")

if __name__=="__main__":
    sys.dont_write_bytecode=True
    try: main()
    except (ValueError,KeyError,AttributeError,IndexError,OSError,TypeError,subprocess.SubprocessError):
        print("E_PREVIEW 미리보기를 검증하지 못해 중단했습니다.",file=sys.stderr)
        sys.exit(2)
