"""Post-trial safety veto. Quantity evidence never selects an edit or authorizes a write."""
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path
from unicodedata import normalize
import sys,re

if __name__=="__main__":sys.dont_write_bytecode=True
spec=spec_from_file_location("_checked_flow",Path(__file__).with_name("omnis_callflow.py"))
flow=module_from_spec(spec)
spec.loader.exec_module(flow)
ui=flow.ui

def quantity_evidence(text):
    raw=re.sub(r"\s+","",normalize("NFC",text))
    # Only unambiguous count expressions. "주문마다" alone refers to one
    # order in this vocabulary and is not evidence of a per-item charge.
    per=re.search(r"(?:하루|한(?:시간|개|명|장|건|권|대|상자|마리|달|분|번|봉|회))"
                  r"(?:씩)?(?:더|추가로)?(?:(?:할|추가할|늘어날|늘릴|길어질|지날|맡길|쓸|사용할|될)때)?마다"
                  r"|(?:매시간|매일|사람마다|장마다|개마다|수량에곱|수량만큼)",raw)
    once=re.search(r"상관없이한번|관계없이한번|한번만|딱한번|한차례만",raw)
    return bool(per),bool(once)

class Guard:
    def process(self,request,respond,rule):
        self.evidence=quantity_evidence(request)
        return super().process(request,respond,rule)
    def review(self,action):
        per,once=self.evidence
        if per or once:
            old=self.forms[self.intent.role].before
            new=self.table
            # For a whole polynomial of degree at most two, three different
            # arguments distinguish every pair. With conditions, leave the
            # existing per-band checks in place and use the semantic label.
            valid=(per!=once and self.intent.kind in ("기본료","할인","단가")
                   and (self.intent.kind=="단가")==per)
            if valid and not old.cuts:
                gap=self.intent.new-self.intent.old
                sign=-1 if self.intent.kind=="할인"else 1
                expected=[gap*x if per else sign*gap for x in (0,1,2)]
                actual=[new.value(x)-old.value(x)for x in (0,1,2)]
                valid=actual==expected
            if not valid:
                return dict(status="ask",reason="E_FREQUENCY",
                            question="한 번만 적용하는 금액인가요, 수량이 하나 늘 때마다 적용하는 금액인가요?")
        return super().review(action)

class Project(Guard,ui.Project):pass
class Plain(Guard,ui.Plain):pass
ui.Project=Project
ui.Plain=Plain
run=flow.run
if __name__=="__main__":sys.exit(flow.app.main())
