"""Explain a rejected prior value only for a current authorized candidate.
Never infer a replacement, invert the operands, or perform a second edit.
"""


class ValueFeedback:
    def review(self, action):
        report=super().review(action)
        if (not isinstance(report,dict) or report.get("error")!="그 순번의 기존 정수를 확인해"
                or not self.session or self.offer_session!=self.session
                or action["target"] not in self.selected):
            return report
        ref=self.refs[action["target"]]
        at=action["at"]
        if type(at) is not int or not 1<=at<=len(ref["values"]):
            return report
        if self.initial!=self.hashes():
            return dict(error="E_SNAPSHOT")
        current=int(ref["values"][at-1])
        note="old는 조회한 현재 값이고 new는 요청한 새 값입니다."
        if action["new"]==current:
            note+=" 제출한 new가 현재 값과 같습니다. 변경 방향을 다시 확인하세요."
        note+=" 대상과 값이 확실할 때만 다시 제안하고 불확실하면 ask로 확인하세요."
        return dict(report,target=action["target"],at=at,현재값=current,안내=note)
