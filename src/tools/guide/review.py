"""User-facing preview. Model replies cannot approve publication."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import assist
import omnis_literals as ui
import reach_view
import usage_focus
import public_calls

RULE=reach_view.PROMPT.replace("첫 저장이 최종이야.","검사를 통과한 첫 제안에서 끝나.")
LOCAL="qwen2.5-coder:7b"
EXAMPLE="서부는 유지하고 동부만 9원에서 12원으로 올려 줘."


class Review(usage_focus.Focus,reach_view.CallerView,ui.Review):
    flow=public_calls
    loader=staticmethod(ui.load)
    scope_image=HERE/"scope.obc"
    scope_digest="3682b371a1d9fa01201ab1d05b515f54809c095e7ceaffec4036ffb9d6d5711d"
    names_image=HERE/"names.obc"
    pending=None

    def finish(self,plan,tail):
        proposal=super().finish(plan,tail)
        self.pending=(ui.wire(plan),tuple(tail))
        return proposal

    def publish(self,folder,approved):
        if not self.pending or not self.closed:
            raise ValueError("E_NO_REVIEW")
        saved,tail=self.pending
        self.pending=None
        plan=json.loads(saved)
        if approved!=plan["ticket"] or self.hashes()!=self.initial:
            raise ValueError("E_SNAPSHOT")
        dest=Path(folder).resolve()
        if dest.exists() or not dest.parent.is_dir():
            raise ValueError("E_DESTINATION")
        receipt=self.native("save-literals",*tail,"--expect",approved,"--out",dest)
        if receipt!=plan:
            raise ValueError("E_RECEIPT")
        return receipt


class Help(assist.RepeatHelp,Review):
    pass


class Full(assist.QualifiedName,Review):
    pass


EDITORS={"focus":Review,"repeat":Help,"name":Full}


def example(messages,schema,i):
    if i==0:
        return dict(answer=ui.wire(dict(tool="list")))
    rows=json.loads(messages[-1]["content"])["편집후보"]
    return dict(answer=ui.wire(dict(tool="edit",target=rows[0]["함수"],at=1,old=9,new=12)))


def stdio(messages,schema,i):
    print(ui.wire(dict(messages=messages,format=schema)),flush=True)
    text=sys.stdin.readline(8194)
    if not text or len(text)>8193:
        raise ValueError("E_INPUT")
    return dict(answer=text.strip())


def main():
    parser=argparse.ArgumentParser(description="두 사용처의 정수 한 곳을 검토합니다. 원본을 덮어쓰지 않습니다.")
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo",action="store_true",help="모델 없이 고정된 두 동작으로 미리보기")
    mode.add_argument("--stdio",action="store_true",help="표준 입출력으로 연결해 미리보기")
    mode.add_argument("--local",action="store_true",help="선택한 프로젝트의 요청과 조회 결과를 로컬 Ollama로 전송")
    parser.add_argument("--method",choices=list(EDITORS))
    parser.add_argument("--request")
    parser.add_argument("--source")
    parser.add_argument("--lock")
    parser.add_argument("--library",action="append")
    parser.add_argument("--copy-to",help="대화형 터미널에서 사람이 확인한 경우에만 새 사본 저장")
    opt=parser.parse_args()
    if opt.copy_to and (opt.stdio or not sys.stdin.isatty() or not sys.stdout.isatty()):
        parser.error("사본은 대화형 터미널에서만 저장할 수 있습니다.")
    started=perf_counter()
    if opt.demo:
        if any((opt.request,opt.source,opt.lock,opt.library,opt.method)):
            parser.error("내장 예제는 프로젝트와 방식 인자를 받지 않습니다.")
        request=EXAMPLE
        folder=HERE/"예제"
        editor=Full(folder/"program.omni",folder/"omnis.lock",[folder/"unit1.ons",folder/"unit2.ons"])
        respond=example
    else:
        if not all((opt.request,opt.source,opt.lock,opt.library,opt.method)):
            parser.error("요청, 원문, 연결표, 꾸러미, 방식을 지정하세요.")
        request=opt.request
        editor=EDITORS[opt.method](opt.source,opt.lock,opt.library)
        respond=stdio if opt.stdio else lambda m,s,i:ui.base.local(LOCAL,m,s)
    result=editor.run(request,respond,RULE)
    last=result["turns"][-1]["result"] if result["turns"] else {}
    ok=result["status"]=="review"
    reviewed=last if ok else None
    summary=dict(status=result["status"],saved=False,proposal=reviewed,steps=len(result["turns"]),
                 calls=len(editor.log),ms=round((perf_counter()-started)*1000,3))
    if opt.local:
        for k in ("input","output"):
            summary[k]=sum(t["reply"][k] for t in result["turns"])
    if opt.stdio:
        print(ui.wire(summary))
        return
    print("고정 동작 예제" if opt.demo else "로컬 모델 제안", "·", request)
    if not ok:
        print("변경하지 않았습니다.",result["status"])
        if isinstance(last,dict):
            print(last.get("question") or last.get("확인필요") or getattr(editor,"question_text",""))
        return
    c=reviewed["change"]
    print("제안 위치",c["alias"]+"::"+c["function"],"· 정수 순번",c["position"])
    print("변경 내용",c["old"],"→",c["new"])
    print("직접 또는 간접 영향을 받는 공개 기능")
    for r in reviewed["affected"]:
        if r["kind"]=="function":
            print("  ",r["module"]+"::"+r["name"])
    print("이 변경이 요청과 일치하는지 직접 확인해 주세요. 실행 결과는 별도 검사가 필요합니다.")
    if opt.copy_to:
        print("새 사본 경로",Path(opt.copy_to).resolve())
        if input("위 내용대로 저장하려면 사본저장을 입력하세요. ")=="사본저장":
            editor.publish(opt.copy_to,reviewed["ticket"])
            print("새 사본을 저장했습니다. 원본은 그대로입니다.")
            return
    print("미리보기만 마쳤습니다. 저장한 파일이 없습니다.")


if __name__=="__main__":
    try:
        main()
    except (OSError,EOFError,KeyError,TypeError,ValueError,IndexError,subprocess.SubprocessError,
            ui.base.http.client.HTTPException) as error:
        message=str(error)
        print(ui.wire(dict(status="error",error=message if message.startswith("E_") else "E_REVIEW")))
        sys.exit(2)
