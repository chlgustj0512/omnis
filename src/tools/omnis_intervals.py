"""Public read-only reviewer. Independently enforce explicit quantity cues.
The original segment experiment stays runnable with its sealed policy.
"""
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path
import re
import sys
from unicodedata import normalize

if __name__=="__main__":sys.dont_write_bytecode=True
spec=spec_from_file_location("_private_segments",Path(__file__).with_name("omnis_segments.py"))
editor=module_from_spec(spec)
spec.loader.exec_module(editor)
base=editor.base

def cues(request):
    text=re.sub(r"\s+","",normalize("NFC",request))
    # These are vetoes, never a source of permission to change a number.
    once=bool(re.search(r"한번|한차례|수량과무관|개수와무관|인원수와무관|상관없이|관계없이|주문마다|주문별",text))
    scales=bool(re.search(r"(?:수|량|개수|수량)에곱|수량만큼|개마다|장마다|사람마다",text))
    sub=bool(re.search(r"합계에서.{0,12}빼|총액에서.{0,12}빼|차감하는|공제하는",text))
    return once,scales,sub

class Review(editor.Review):
    def process(self,request,respond,rule):
        self.hints=cues(request)
        return super().process(request,respond,rule)
    def resolve(self,r):
        once,scales,sub=self.hints
        if ((once and r.kind=="단가")or(scales and r.kind!="단가")or(sub and r.kind!="할인")):
            # Preserve the editor's ordinary retry if no expression fits
            # this interpretation. A plausible but conflicting choice is
            # stopped here, before any project preview or save.
            editor.choose(self,r)
            return dict(status="ask",reason="E_QUANTITY",
                        question="수량과 관계없이 한 번만 더하거나 빼는 금액인가요, 수량에 곱하는 단가인가요?")
        return super().resolve(r)
    def accept_plan(self,plan,tail):
        result=super().accept_plan(plan,tail)
        changes=[]
        for row in result["probes"]:
            if row["entry"]!=self.intent.role or row["before"]==row["after"]:continue
            changes.append(dict(quantity=int(row["args"][0]),before=int(row["before"]),after=int(row["after"]),
                                difference=int(row["after"])-int(row["before"])))
        result["effect"]={"기본료":"수량과 관계없이 고정액을 한 번 더함","할인":"수량과 관계없이 할인액을 한 번 뺌",
                          "단가":"수량을 곱함","기준":"위 구간이 시작하는 수량 변경"}[self.intent.kind]
        result["differences"]=changes
        return result

if __name__=="__main__":
    editor.Review=Review
    try:editor.main()
    except (ValueError,TypeError,IndexError,KeyError,OSError,base.subprocess.SubprocessError,base.http.client.HTTPException)as exc:
        reason=str(exc)if re.fullmatch("E_[A-Z_]+",str(exc))else "E_REVIEW"
        print(base.wire(dict(status="error",saved=False,reason=reason)))
        raise SystemExit(2)
