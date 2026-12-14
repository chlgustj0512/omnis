"""A local veto on granting edit scope. No marker ever grants permission."""
import re
import unicodedata

QUESTION="변경 조건이 아직 확정되지 않은 것으로 읽힙니다. 지금 변경할까요, 조건이 확정될 때까지 보류할까요?"
# Remove spacing and format marks only from the veto probe. The editor still
# receives the unmodified request and must enforce its normal checks.
PENDING=re.compile(
    r"미(?:정|확정|결정|승인|정해짐)|보류|확정전|승인전|검토중|논의중|"
    r"(?:확정|결정|승인|합의|정)(?:은|이|은아직|하지|되지|해지지|해진게|한게)?"
    r"(?:아직)?(?:안|못|않|나중|없)|(?:안|못)(?:정[해했하]|결정|확정|승인)|"
    r"(?:승인|합의|확정|결정|개정|허가|통과)(?:을|를|이|가)?"
    r"(?:받|나|되|하|된|한|할|난|받은|받을|될|날)(?:으)?(?:면|때|후|뒤|다음|경우|다면|거든)|"
    r"(?:바꿀|적용할|올릴|내릴|고칠|변경할|개정할|수정할|진행할)지(?:는|를)?(?:아직)?(?:몰|모르|나중|정하|정할)"
)


def question(request):
    normalized=unicodedata.normalize("NFKC",request)
    probe="".join(c for c in normalized if not c.isspace() and unicodedata.category(c)!="Cf")
    return QUESTION if PENDING.search(probe) else None


class PendingReview:
    def run(self,request,respond,rule):
        prompt=question(request)
        if not prompt:
            return super().run(request,respond,rule)
        if self.closed:
            raise ValueError("E_CLOSED")
        self.closed=True
        self.selected=()
        self.offer_session=None
        self.session=None
        self.refs={}
        self.question_text=prompt
        result=dict(status="ask",question=prompt,turns=[],commands=self.log,edits=0)
        if self.hashes()!=self.initial:
            result=dict(status="stale",error="E_SNAPSHOT",turns=[],commands=self.log,edits=0)
        return result
