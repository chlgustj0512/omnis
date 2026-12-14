"""Experimental extra reasons to ask about execution time. Never grants write authority.

The approval recognizer is injected so its exact sealed version is shared by the
development preview and the experiment. This module is not on the live path.
"""
import re
import unicodedata

# Distinguish a future authorization from everyday actions such as a delivery
# finishing. Do not match the same verbs without a decision or consent subject.
_DECISION=r"(?:결재|승인|의결|심의|검토|심사|논의|채택|확정|합의|허가|인가|허락|동의|가결)"
_FUTURE=r"(?:고\s*나서|고\s*난\s*(?:뒤|후|다음)|면|는\s*경우|는\s*대로|야만|거든)"
_EXTRA=re.compile(
    _DECISION+r"(?:이|가|을|를)?\s*(?:끝나|마치|나|되|하|떨어지|이뤄지|끝내)\s*"+_FUTURE
    +r"|"+_DECISION+r"(?:을|를)?\s*받(?:기\s*전|은\s*(?:후|뒤|다음)|으면|고\s*(?:나서|난\s*뒤))"
    +r"|(?:결론|결정|승인|합의|결재)(?:은|이|가)?\s*(?:아직\s*)?(?:안\s*났|나지\s*않|난\s*게\s*없)"
    +r"|(?:진행|적용|도입|변경|개정|수정)하기로\s*(?:하면|결정되면|정해지면|할\s*경우)"
)

def question(request,approval):
    initial=approval.question(request)
    if initial: return initial
    normalized=unicodedata.normalize("NFKC",request)
    text="".join(c for c in normalized if unicodedata.category(c)!="Cf")
    return approval.QUESTION if _EXTRA.search(text) else None
