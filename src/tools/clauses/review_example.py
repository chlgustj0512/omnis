"""Human review of a list result, using the same read-only endpoint as the model."""
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import ask

EXAMPLE="수동 포장 한 개당 비용을 174원에서 201원으로 올려 줘."

def main():
    root=HERE/"위치찾기"
    editor=ask.app.Review(root/"program.omni",root/"omnis.lock",[root/"unit1.ons",root/"unit2.ons"])
    print("포장 예제  /  검토안 확인  /  모델 호출과 파일 저장 없음")
    print("그대로 엔터를 누르면 다음 요청을 사용합니다.")
    print(EXAMPLE)
    request=input("요청  ").strip() or EXAMPLE
    def choose(messages,_,turn):
        if not turn:return dict(answer='{"tool":"list"}')
        action={"tool":"ask"}
        if turn==1:
            result=json.loads(messages[-1]["content"])
            rows=result.get("편집후보",[])
            if rows:
                print("바꿀 기능 ",result["변경"],"  유지할 기능 ",result["보호"])
                for row in rows:
                    print("후보 ",row["함수"],"  현재 값 ",row["values"])
                    print("사용처 ",", ".join(row["사용처"]))
            op=result.get("검토안")
            if not op:
                print("제안 없음  위치, 기존 값 조건, 목표 금액과 변경 방향을 확인해 주세요.")
            else:
                print("검토안 ",op["old"],"원 →",op["new"],"원")
                if input("이대로 다시 검사할까요? ‘예’를 입력하면 검사합니다.  ").strip()=="예":
                    action=op
                else:print("직접 보류")
        return dict(answer=json.dumps(action))
    result=ask.preview(editor,request,choose)
    if result["status"]=="review":
        change=result["change"]
        print("검사 통과 ",change["alias"]+"::"+change["function"],change["old"],"→",change["new"])
        print("수정 후 동작은 이 미리보기에서 실행하지 않습니다.")
    elif result["turns"]!=2 or "amount" in result:
        print(result.get("question") or result.get("reason") or "보류")
    print("원본과 사본 모두 저장하지 않았습니다.")

if __name__=="__main__":
    main()
