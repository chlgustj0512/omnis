"""Offline read-only trial with a structured user choice. Never changes an input file."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import pending,review
from bound_choice import Choices,REVIEWED

def example():
    d=HERE/"예제"
    return review.Review(d/"program.omni",d/"omnis.lock",[d/"unit1.ons",d/"unit2.ons"])

def main():
    parser=argparse.ArgumentParser(description="이미 조회한 값을 다시 적지 않고 변경을 미리 봅니다.")
    parser.add_argument("--side",choices=["동부","서부"],default="동부")
    prior=parser.add_mutually_exclusive_group()
    prior.add_argument("--reviewed",action="store_true")
    prior.add_argument("--expect",type=int)
    parser.add_argument("--item",type=int)
    parser.add_argument("--new",type=int)
    parser.add_argument("--json",action="store_true")
    opts=parser.parse_args()
    text=f"지금 고객이 동의하면 붙는 {opts.side} 접수 비용 하나를 바꿔 줘."
    if opts.expect is not None:old=opts.expect
    elif opts.reviewed:old=REVIEWED
    elif not opts.json and sys.stdin.isatty():
        print("옴니스 134   |   조회한 값으로 변경 미리 보기")
        print(text)
        print("기존 값이 조건이라면 그 정수를 적어 주세요. 다르면 중단합니다.")
        result=input("조건이 없고 조회한 금액을 쓸 때만 '조회'를 입력하세요. ").strip()
        old=REVIEWED if result=="조회" else int(result)
    else:parser.error("--reviewed 또는 --expect 필요")
    if opts.json and (opts.new is None or opts.item is None):
        parser.error("--new, --item 필요")
    app=example()
    offer=Choices(app,text,old,pending.reader)
    if offer.question:
        report=dict(status="ask",question=offer.question,saved=False)
    else:
        if not opts.json:
            for i,row in enumerate(offer.rows,1):
                print(i,row["function"],"정수 순번",row["at"],"현재 값",row["value"],
                      "사용처",", ".join(row["callers"]))
        item=opts.item if opts.item is not None else int(input("어느 항목을 바꿀까요? "))
        if not 1<=item<=len(offer.rows):raise ValueError("E_SELECTION")
        new=opts.new if opts.new is not None else int(input("새 금액을 입력하세요. "))
        outcome=offer.propose(offer.rows[item-1]["key"],new)
        if outcome.get("status")!="review":raise ValueError("E_REVIEW")
        report=dict(outcome,saved=False)
    if opts.json:
        print(json.dumps(report,ensure_ascii=False))
    elif report["status"]=="review":
        change=report["change"]
        print(change["alias"]+"::"+change["function"],change["old"],"→",change["new"])
        print("미리보기입니다. 저장하지 않았습니다.")
    else: print(report["question"])

if __name__=="__main__":
    try:
        main()
    except (ValueError,TypeError,IndexError,KeyError,OverflowError,EOFError,OSError,subprocess.SubprocessError) as e:
        code=str(e) if str(e).startswith("E_") else "E_INPUT"
        reason={"E_PRECONDITION":"요구한 기존 값과 조회한 값이 다릅니다.",
                "E_UNCHANGED":"새 값이 기존 값과 같습니다.",
                "E_SNAPSHOT":"판본이 달라졌습니다. 다시 조회하세요."}
        print(code,reason.get(code,"확인할 수 없어 중단했습니다."),"저장하지 않았습니다.",file=sys.stderr)
        sys.exit(2)
