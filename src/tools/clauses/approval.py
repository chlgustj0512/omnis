"""Experimental Korean hold probe. A negative result never authorizes a write."""
import re
import unicodedata

QUESTION="변경 조건이 아직 확정되지 않은 것으로 읽힙니다. 지금 변경할까요, 조건이 확정될 때까지 보류할까요?"
# Preserve spaces between words. Permit them inside known phrases only.
DECISION=r"(?:확정|결정|승인|합의|개정|허가|통과|가결|결재|심사|검토|논의)"
PENDING=re.compile(
    r"(?<!이)미\s*(?:확\s*정|결\s*정|승\s*인|정(?:해짐)?)(?!산|리|책)|보류|"
    +DECISION+r"\s*(?:전(?:이|입|인|에|까|으|\b)|중(?:이|입|에|인|\b)|대기)|"
    +DECISION+r"(?:은|는|이|가|을|를)?\s*(?:아직\s*)?"
    r"(?:안\s*(?:됐|났|되|나|했|하)|못\s*(?:받|했|하)|(?:하|되)지\s*않|나중|없)|"
    r"(?:안|못)\s*(?:정[해했하]|결정|확정|승인)|"
    r"정(?:해지지\s*않|해진\s*게\s*없|한\s*게\s*없|해지면|해진\s*(?:후|뒤|다음))|"
    +DECISION+r"(?:을|를|이|가)?\s*"
    r"(?:받|나|되|하|된|한|할|난|받은|받을|될|날|되는|하는|끝나|끝난|마친|마치|났을|받았을|됐을)"
    r"\s*(?:으)?(?:면|때|후|뒤|다음|경우|다면|거든)|"
    r"(?:바꿀|적용할|올릴|내릴|고칠|변경할|개정할|수정할|진행할|확정할)지(?:는|를)?\s*"
    r"(?:아직\s*)?(?:몰|모르|나중|정하|정할|결정\s*전)"
)


def question(request):
    text=unicodedata.normalize("NFKC",request)
    probe="".join(c for c in text if unicodedata.category(c)!="Cf")
    return QUESTION if PENDING.search(probe) else None
