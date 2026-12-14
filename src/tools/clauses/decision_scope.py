"""Local Korean clause reader. Only Omnis decides whether to ask or continue.

Tokens describe evidence in the untrusted user request, never edit authority.
The CLI accepts a request, not a fabricated list of evidence or permission bits.
"""
from pathlib import Path
from hashlib import sha256
import json
import re
import subprocess
import unicodedata

QUESTION="지금 코드를 수정해도 될까요? 조건이 충족될 때까지 기다려야 하는지 확인해 주세요."
ENGINE="a7823bff08911e461aaa7fdaa50eed9697fd55e80d85826e2643075255ff7705"
POLICY="2cc35ff3cd806152420844d958a6c84e1580c695481f38e4493023a89675ec88"
REASONS=("변경을 미룰 단서를 찾지 못했습니다.","지금 고칠 기능의 동작 조건으로 읽었습니다.",
         "변경 시점 또는 적용 범위를 확인해야 합니다.","아직 실행하면 안 되는 표현이 있습니다.",
         "단서나 실행기 검증에 실패했습니다.")
_DECISION=r"(?:(?:동의|승인|허가|합의|결의|확인)(?:서)?|허락|결재|통과|확정|심의|검토|의결|가결|심사|결정|인가|채택|허용)"
_WHEN=r"(?:면|거든|는\s*경우|는\s*대로|고\s*나서|고\s*난\s*뒤|야만|(?:을\s*)?때|후|뒤|다음)"
CONDITION=re.compile(_DECISION+r"(?:을|를|이|가)?\s*"
    r"(?:(?:받으|받|받을|받은|나|난|날|내리|내린|되|된|될|하|한|할|얻으|얻은|얻을|떨어지|끝나|끝난|끝날|이뤄지)\s*"
    +_WHEN+r"|시(?![가-힣])|후|뒤)(?:에만|만|에)?")
# A relative clause must immediately describe the program's behavior. No
# wildcard to skip intervening text such as "그때 코드를" or another condition.
RUNTIME=re.compile(r"\s*(?:(?:자동으로|자동|추가로|별도로|일괄)\s*)?"
    r"(?:할인|부과|적용|지급|제공|반영|표시|계산|청구|추가|발급|산정|적립|차감|활성화|작동|실행|발생|결제|면제|공제|지불|정산|배정|환급|환불|부여|책정)"
    r"\s*(?:되는|하는|되는\s*쪽의)|\s*(?:붙는|나가는|받는|내는|주는|드는|열리는|나오는|더하는|지급받는)")
HOLD=re.compile(r"보류|취소[됐했된하]|아직\s*(?:허락|동의|결재|결론|허가|결정|확정|합의|승인|통과|검토)\s*(?:[을를이가은는])?\s*(?:전|대기|중|안|못|없)|"
    r"(?:동의|허락|허가|승인|합의|검토)(?:서)?(?:를|가|이|을)?\s*(?:아직\s*)?(?:받기\s*전|하기\s*전|필요|없|안\s*나|하지\s*않|해\s*주면)|"
    r"지금(?:은)?\s*(?:말고|안\s*돼|기다|멈|그대로)|"
    r"(?:실행|진행|수정|적용|저장|변경)\s*하지\s*(?:마|말)|"
    r"(?:검토|확인|설명|비교|제안|분석|보기|검사|미리보기|조회)(?:만|해\s*보기만)|"
    r"(?:예시|예를\s*들자면|예로\s*들자면|원래\s*문구|원래\s*요청)")
MARKERS={"현재":re.compile(r"(?<![\w:])(?:지금|바로|당장|즉시|오늘부터)(?![\w:])"),
         "수정":re.compile(r"(?:바꿔|고쳐|수정해|개정해|바꾸어|바꾸자|변경해|조정해|올려|내려|낮춰|높여|인상해|인하해|적용해)"),
         "경계":re.compile(r"[.!?。\n;]+")}

def evidence(request,approval,future):
    text="".join(c for c in unicodedata.normalize("NFKC",request)
                 if unicodedata.category(c)!="Cf")
    if not text.strip():return ["보류"]
    if HOLD.search(text):return ["보류"]
    marks=[]
    remaining=list(text)
    for m in CONDITION.finditer(text):
        marks.append((m.start(),"조건"))
        remaining[m.start():m.end()]=" "*(m.end()-m.start())
        linked=RUNTIME.match(text,m.end())
        if linked:
            marks.append((linked.start(),"기능"))
    # Preserve all unrelated vetoes. A matched condition cannot silence a
    # separate pending approval, including in another sentence.
    if future.question("".join(remaining),approval):
        return ["보류"]
    for key,pattern in MARKERS.items():
        marks.extend((m.start(),key) for m in pattern.finditer(text))
    return [key for _,key in sorted(marks)]

class Reader:
    def __init__(self,binary,image,approval,future):
        self.binary=Path(binary)
        self.image=Path(image)
        self.approval=approval
        self.future=future

    def inspect(self,text):
        tokens=evidence(text,self.approval,self.future)
        verdict=4
        try:
            if sha256(self.image.read_bytes()).hexdigest()!=POLICY or sha256(self.binary.read_bytes()).hexdigest()!=ENGINE:
                raise ValueError("E_POLICY")
            data=json.dumps(tokens,ensure_ascii=False,separators=(",",":"))
            if len(data.encode("utf-16-le"))>44000: raise ValueError("E_REQUEST_SIZE")
            result=subprocess.run([self.binary,"run",self.image,"변경조건::구분","--arg",data],
                 capture_output=True,timeout=10,check=True)
            if not result.stderr and result.stdout.strip() in (b"0",b"1",b"2",b"3",b"4"):
                verdict=int(result.stdout.strip())
        except (ValueError,OSError,subprocess.SubprocessError):
            pass
        return dict(code=verdict,events=tokens,reason=REASONS[verdict],
                    question=QUESTION if verdict>=2 else None)

    def question(self,text):
        return self.inspect(text)["question"]

if __name__=="__main__":
    import argparse,sys
    home=Path(__file__).resolve().parent
    sys.path.insert(0,str(home))
    import approval,future_approval
    cli=argparse.ArgumentParser(description="편집 요청에서 조건이 어느 행동에 걸리는지 확인합니다.")
    cli.add_argument("--request")
    cli.add_argument("--json",action="store_true")
    args=cli.parse_args()
    request=args.request if args.request is not None else input("편집 요청을 적어 주세요. ")
    result=Reader(home/"omnis.exe",home/"조건범위.obc",approval,future_approval).inspect(request)
    if args.json:
        print(json.dumps(result,ensure_ascii=False))
    else:
        print(result["reason"])
        if result["question"]: print(result["question"])
        print("읽기 전용 검사입니다. 신청한 변경을 승인하거나 파일을 수정하지 않습니다.")
