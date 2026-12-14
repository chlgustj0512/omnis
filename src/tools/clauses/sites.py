"""Ask the local reader, without model, credentials, output files or edit permissions."""
import argparse,json,sys,subprocess
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import review


def query(source,lock,libs,request):
    app=review.Review(source,lock,libs)
    app.request_text=request
    view=app.accept(dict(tool="list"),app.tools())
    if not isinstance(view,dict):
        raise ValueError("E_SITE_LIST")
    if "편집후보" not in view:
        if "확인필요" not in view:
            raise ValueError("E_SITE_LIST")
        return dict(status="ask",reason=view["확인필요"],saved=False)
    return dict(status="found",change=view["변경"],keep=view["보호"],quotes=view["요청근거"],
                candidates=[dict(function=v["함수"],values=v["values"],callers=v["직접호출자"])
                            for v in view["편집후보"]],saved=False)


def main():
    p=argparse.ArgumentParser(description="원문과 사용처를 대조해 정수 변경 후보만 보여 줍니다.")
    p.add_argument("--source")
    p.add_argument("--library",action="append")
    p.add_argument("--lock")
    p.add_argument("--request")
    p.add_argument("--json",action="store_true")
    opts=p.parse_args()
    if any((opts.source,opts.library,opts.lock)):
        if not all((opts.source,opts.library,opts.lock)):
            p.error("원문, 잠금 파일, 꾸러미를 모두 지정하세요.")
        src,lock,libs=opts.source,opts.lock,opts.library
    else:
        d=HERE/"예제"
        src,lock,libs=d/"program.omni",d/"omnis.lock",[d/"unit1.ons",d/"unit2.ons"]
    text=opts.request
    if not text:
        if opts.json or not sys.stdin.isatty():
            p.error("요청을 지정하세요.")
        if not opts.source:
            print("예시   한 개당 9원을 12원으로 늘려 줘. 동부에서만 쓰는 항목이야.")
        text=input("어디를 바꾸고 싶은지 입력하세요. ").strip()
        if not text:
            return
    result=query(src,lock,libs,text)
    if opts.json:
        print(json.dumps(result,ensure_ascii=False))
        return
    if result["status"]=="ask":
        print("후보를 확정하지 않았습니다.",result["reason"])
    else:
        print("변경할 곳",result["change"],"  유지할 곳",result["keep"])
        print("요청에서 찾은 표현",", ".join(result["quotes"]))
        for row in result["candidates"]:
            print("후보",row["function"],"  현재 값",row["values"],"  부르는 함수",", ".join(row["callers"]))
    print("위치만 조회했습니다. 파일은 바꾸지 않았습니다.")


if __name__=="__main__":
    try:
        main()
    except (ValueError,TypeError,IndexError,KeyError,EOFError,OSError,subprocess.SubprocessError) as e:
        print("후보 조회 중단",str(e) if str(e).startswith("E_") else "E_READER",file=sys.stderr)
        sys.exit(2)
