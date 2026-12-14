"""Local, lossless review receipts for pinned launch proposals. No edit authority."""
from dataclasses import dataclass
import json
from launch_edit import check,digest,parse
from slot_intent import Review

# Experimental instruction only. The parser and output schema stay unchanged.
BRIEF=("a의 위치 조건 하나만 JSON으로. by는 왼쪽·오른쪽(1부터 센 순서), 명령(번호), "
       "읽음·발급(횟수), n은 그 수. 불명확하거나 복수 조건이면 보류와 0.")

def seal(key,card):
    record=["omnis-local-review/1",key,card]
    return digest(json.dumps(record,sort_keys=True,separators=(",",":")).encode())

@dataclass(frozen=True)
class LocalReview:
    proposal:Review

    def receipt(self):
        card=self.proposal.preview()
        # A hold has no selection or authority. Its full text is already short.
        return {"review":seal(self.proposal.key,card) if "site" in card else card}

    def expand(self,raw):
        """Recreate the original selection and preview only on the same pinned panel."""
        check(type(raw) is str and len(raw)<=4096)
        item=parse(raw)
        check(type(item) is dict and set(item)=={"review"})
        card=self.proposal.preview()
        if "site" not in card:
            # Compare with types intact (True and 1 must not compare equal).
            check(json.dumps(item["review"],sort_keys=True)==json.dumps(card,sort_keys=True))
            return [dict(review=card)]
        check(len(raw)<=128 and type(item["review"]) is str and item["review"]==seal(self.proposal.key,card))
        return [dict(key=self.proposal.key,slot=card["site"]["slot"]),dict(review=card)]

    def confirm(self,raw,**approval):
        # The independent UI must still confirm every original approval field.
        check(set(approval)=={"by","n","key","path","slot","command","read","issued","scope","old","new"})
        check("site" in self.expand(raw)[-1]["review"])
        return self.proposal.confirm(**approval)
