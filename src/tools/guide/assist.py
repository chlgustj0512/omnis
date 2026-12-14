"""Two independent options for the existing session-bound literal reviewer."""
from hashlib import sha256
import json


class RepeatHelp:
    """Offer the next choices only after another list request for the same offer."""
    previous_offer = None

    def list_rows(self):
        last = self.previous_offer
        self.previous_offer = None
        data = super().list_rows()
        if not isinstance(data, dict) or not data.get("편집후보"):
            return data
        self.previous_offer = (self.offer_session, self.selected)
        if last != self.previous_offer:
            return data
        # Keep every row and all the protections. The model still has to select
        # a site, literal position and value. Never infer a write from a read.
        return dict(data, 다음선택="같은 목록이야. 한 곳을 고를 수 있으면 edit, 원문이 필요하면 source, 모호하면 ask.",
                    수정방법="edit의 target은 후보의 짧은 표지, at은 정수 순번, old는 현재 값, new는 요청한 값이야.")


class QualifiedName:
    """Resolve exactly one site in the whole snapshot, then require authorization."""
    names_digest = "639d56da4c58b3b0b087a3f0fb6b8bd73c3672745b0b788ba136878e3a59a96f"

    def review(self, action):
        target = action["target"]
        if "::" not in target or not self.refs or not self.selected:
            return super().review(action)
        if not self.session or self.session != self.offer_session or self.initial != self.hashes():
            return dict(error="E_SNAPSHOT")
        if sha256(self.names_image.read_bytes()).hexdigest() != self.names_digest:
            raise ValueError("E_NAMES_IMAGE")
        marks = list(self.refs)
        names = [r["alias"]+"::"+r["function"] for r in self.refs.values()]
        allowed = [k in self.selected for k in marks]
        values = self.offer_session, self.session, names, marks, allowed, target
        args = []
        for value in values:
            args.extend(["--arg", json.dumps(value, ensure_ascii=False, separators=(",",":"))])
        if sum(len(s.encode("utf-16-le")) for s in args) > 44000:
            return dict(error="E_PAGE")
        reply = self.native("run", self.names_image, "이름표::해석", *args)
        if reply in (["E_AMBIGUOUS"], ["E_PROTECTED"], ["E_UNKNOWN"]):
            return dict(error=reply[0], 후보=list(self.selected))
        # No parser recovery, case folding, substring or positional guessing.
        expected = [k for k, n in zip(marks, names) if n == target]
        if len(expected) != 1 or reply != ["OK", expected[0]] or expected[0] not in self.selected:
            raise ValueError("E_NAMES_BINDING")
        if self.initial != self.hashes() or self.session != self.offer_session:
            return dict(error="E_SNAPSHOT")
        return super().review(dict(action, target=expected[0]))
