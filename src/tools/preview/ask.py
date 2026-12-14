"""Optional split-format preview. The executable and analysis are unchanged."""
from pathlib import Path
import argparse, json, sys, subprocess
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import review as app
import separate


def preview(editor,request,respond):
    def checked(messages,base,i):
        response=respond(messages,separate.schema(base),i)
        raw=response["answer"]
        if separate.validate(raw,base,app.ui.base.action) is None:
            return dict(response,answer="")
        return response
    result=editor.run(request,checked,app.RULE)
    turns=result["turns"]
    state=result["status"]
    last=turns[-1]["result"] if turns else {}
    summary=dict(status=state,saved=False,turns=len(turns),
                 actions=[t["action"]["tool"] if t["action"] else "invalid" for t in turns])
    if state=="review":
        summary.update(change=last["change"],affected=last["affected"])
    elif state=="ask":
        summary["question"]=last.get("question") or next((t["result"]["확인필요"] for t in reversed(turns)
                                    if "확인필요" in t["result"]),"수정할 대상을 모델이 확정하지 못했습니다.")
    elif state=="rejected":
        summary["reason"]="수정 제안 두 번이 모두 검사를 통과하지 못했습니다."
    elif state=="stale":
        summary["reason"]="처음 읽은 파일과 현재 파일이 다릅니다. 다시 조회하세요."
    else:
        summary["reason"]="허용한 응답 횟수를 모두 썼습니다. 수정이 완료되지 않았습니다."
    return summary


def main():
    p=argparse.ArgumentParser(description="조회와 수정을 구분하는 실험용 미리보기. 파일을 저장하지 않습니다.")
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local",action="store_true")
    mode.add_argument("--stdio",action="store_true")
    p.add_argument("--request")
    p.add_argument("--source")
    p.add_argument("--lock")
    p.add_argument("--library",action="append")
    opts=p.parse_args()
    if any((opts.source,opts.lock,opts.library)):
        if not all((opts.source,opts.lock,opts.library)):
            p.error("프로젝트를 지정할 때 원문, 연결표, 꾸러미를 모두 지정하세요.")
        source,lock,libs=opts.source,opts.lock,opts.library
    else:
        root=HERE/"예제"
        source,lock,libs=root/"program.omni",root/"omnis.lock",[root/"unit1.ons",root/"unit2.ons"]
    request=opts.request
    if not request:
        if not opts.local or not sys.stdin.isatty():
            p.error("요청을 지정하세요.")
        print("파일을 저장하지 않습니다. 요청과 조회한 코드가 이 PC의 Ollama로 전달됩니다.")
        if not opts.source:
            print("예제에서 동부와 서부는 각각 세 항목의 합으로 한 개당 27원입니다.")
            print("예시  동부만 한 개당 9원을 12원으로 올려 줘.")
        request=input("변경 요청을 입력하세요. 빈칸이면 종료합니다. ").strip()
        if not request:
            return
    def local(messages,schema,i):
        return app.ui.base.local(app.LOCAL,messages,schema)
    # Keep preview-only publication, and enforce exact current-session targets.
    summary=preview(app.Review(source,lock,libs),request,local if opts.local else app.stdio)
    if opts.stdio:
        print(app.ui.wire(summary))
        return
    if summary["status"]=="review":
        change=summary["change"]
        print("수정 제안",change["alias"]+"::"+change["function"],"· 정수 순번",change["position"])
        print("값",change["old"],"→",change["new"])
        print("영향을 받는 함수")
        for r in summary["affected"]:
            if r["kind"]=="function":
                print("  ",r["module"]+"::"+r["name"])
        print("실제 동작은 확인하지 않았습니다. 제안을 검토하세요.")
    else:
        print(summary.get("question") or summary["reason"])
    print("선택 순서"," → ".join({"list":"조회","edit":"수정 제안","source":"원문","ask":"질문","invalid":"형식 오류"}[a]
                             for a in summary["actions"]))
    print("원본은 그대로입니다. 사본도 저장하지 않았습니다.")


if __name__=="__main__":
    try:
        main()
    except (app.ui.base.http.client.HTTPException,ConnectionError,TimeoutError) as exc:
        print("이 PC의 Ollama에 연결할 수 없습니다. qwen2.5-coder:7b 모델과 서비스 상태를 확인하세요.")
        sys.exit(2)
    except (ValueError,TypeError,IndexError,KeyError,EOFError,OSError,subprocess.SubprocessError) as e:
        print("미리보기 중단",str(e) if str(e).startswith("E_") else "E_REVIEW")
        sys.exit(2)
