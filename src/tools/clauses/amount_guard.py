"""Experimental won-only policy. Do not infer user constraints from model output."""
from hashlib import sha256
from pathlib import Path
import json
import subprocess

POLICY="fe6bb09ac66eba4c622b02a7ead95c7066d6190bbc050d7ed0f6a8dcb3f648b9"
HERE=Path(__file__).resolve().parent
IMAGE=HERE/"금액요청.obc"

def decode(text,old,new,vector):
    if type(vector)!=list or not all(type(n) is int for n in vector):
        raise ValueError("E_AMOUNT")
    if vector==[8]:
        return dict(code=8,question="현재 금액 조건과 바꿀 금액을 원 단위로 확인해 주세요.",quotes={})
    if len(vector) not in (4,7) or not 0<=vector[0]<=7:
        raise ValueError("E_AMOUNT")
    raw=text.encode("utf8")
    def quote(value,start,end):
        if not 0<=start<end<=len(raw):raise ValueError("E_RANGE")
        word=raw[start:end].decode("ascii")
        if word not in (str(value),format(value,",")) or value<0:raise ValueError("E_QUOTE")
        return dict(value=value,start=start,end=end,text=word)
    code=vector[0]
    quotes={"goal":quote(*vector[1:4])}
    if len(vector)==7:
        quotes["prior"]=quote(*vector[4:])
        if vector[2]<vector[6] and vector[5]<vector[3]:raise ValueError("E_OVERLAP")
    if (bool(code&1)!=("prior" in quotes and old!=quotes["prior"]["value"])
            or bool(code&2)!=(new!=quotes["goal"]["value"])):
        raise ValueError("E_CODE")
    issues=[]
    if code&1:issues.append("요청한 기존 금액과 실제 금액이 다릅니다.")
    if code&2:issues.append("제안한 금액과 요청한 목표 금액이 다릅니다.")
    if code&4:issues.append("금액의 변경 방향을 확인해야 합니다.")
    question=" ".join([*issues,"어떤 금액을 적용할까요?"]) if issues else None
    return dict(code=code,quotes=quotes,question=question)

def inspect(invoke,image,text,old,new):
    if type(text)!=str or type(old)!=int or type(new)!=int:
        raise ValueError("E_AMOUNT_INPUT")
    if sha256(image.read_bytes()).hexdigest()!=POLICY:raise ValueError("E_AMOUNT_IMAGE")
    if len(text.encode("utf8"))>4096:return decode(text,old,new,[8])
    raw=invoke("run",image,"수읽기::원화대조","--arg",json.dumps(text,ensure_ascii=False),
               "--arg",str(old),"--arg",str(new))
    if sha256(image.read_bytes()).hexdigest()!=POLICY:raise ValueError("E_AMOUNT_IMAGE")
    return decode(text,old,new,raw)

class AmountGuard:
    amount_image=IMAGE
    def run(self,request,*args,**kwargs):
        if hasattr(self,"_amount_text"):raise ValueError("E_CLOSED")
        self._amount_text=request
        return super().run(request,*args,**kwargs)

    def finish(self,plan,tail):
        # Existing preview has already matched statement, position, ID, users,
        # session and old value. Refuse before the original save or preview.
        try:
            text=self._amount_text
            change,=plan["changes"]
            if (text!=self.request_text or self.closed or self.initial!=self.hashes()
                    or plan["session"]!=self.session or self.session!=self.offer_session):
                raise ValueError("E_SNAPSHOT")
            info=inspect(self.native,self.amount_image,text,int(change["old"]),int(change["new"]))
            if self.initial!=self.hashes():raise ValueError("E_SNAPSHOT")
        except (AttributeError,KeyError,IndexError,TypeError,ValueError,OSError,subprocess.SubprocessError):
            return dict(status="stale",error="E_AMOUNT_CHECK")
        if info["code"]:
            return dict(status="ask",question=info["question"],amount=info)
        result=super().finish(plan,tail)
        return dict(result,amount=info)
