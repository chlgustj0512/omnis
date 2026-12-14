"""Optional list annotation. No authority to edit, save, or bypass final review."""
import json
import subprocess


class Draft:
    def list_rows(self):
        result=super().list_rows()
        if not isinstance(result,dict) or not result.get("편집후보"):
            return result
        try:
            text=self._amount_text
            def fresh():
                return (not self.closed and text==self.request_text and self.session
                        and self.session==self.offer_session and self.initial==self.hashes())
            if not fresh():return result
            agent=self.suggestion(text)
            if json.loads(agent.answer([],{},0)["answer"])!={"tool":"list"}:
                return result
            reply=[dict(content=json.dumps(result,ensure_ascii=False))]
            op=json.loads(agent.answer(reply,{},1)["answer"])
            if op.get("tool")!="edit":return result
            target=op["target"]
            if self.selected!=(target,) or op["at"]!=1:return result
            ref=self.refs[target]
            if ref["length"]!=1 or list(map(int,ref["values"]))!=[op["old"]]:
                return result
            check=self.amount_reader(self.native,self.amount_image,text,op["old"],op["new"])
            if check["code"] or not fresh():return result
        except (AttributeError,KeyError,IndexError,TypeError,ValueError,OSError,subprocess.SubprocessError):
            # This hint is optional. The independent check on edit stays mandatory.
            return result
        return dict(result,검토안=op,확인="요청·현재 값·사용처가 맞을 때만 직접 edit를 제출해. 맞지 않으면 ask.")
