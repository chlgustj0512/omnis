"""Pre-freeze tests on previously used and development-only packages."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
import trial_roles as t
from trial_roles import EXE,OUT,ROOT,read,cli,digest,role_review,api
from omnis_values import Reject

def check():
    samples=[]
    for folder,q,f in [(OUT,"전시요금.ons","전시요금.examples"),
                        (t.prev.BASE/"1","app.ons","public.examples")]:
        with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            file,examples=folder/q,folder/f
            revision=read(file)["revision"]
            args=(EXE,file,revision,examples,digest(examples),tmp)
            host=role_review.RoleReview(*args,roles=True,enforce=False)
            before=api.PublicReview(*args,enforce=False).act(dict(tool="list"))
            after=host.act(dict(tool="list"))
            assert after==host.act(dict(tool="list")) and host.engine.calls.count("value-roles")==1
            labels=[x.pop("역할") for x in after["값목록"]]
            assert before==after
            assert sum("조건식 " in x for x in labels)==2
            assert sum("거짓 · 반환" in x for x in labels)==2
            assert sum(" 인자" in x for x in labels)==2
            assert all("@" not in x and revision not in x for x in labels)
            if folder==OUT:
                item,=[x for x,label in zip(after["값목록"],labels) if "기획전시요금 인원>0 참" in label]
                view=host.act(dict(tool="edit",changes=[dict(site=item["site"],old="0",new="500")]))
                assert view["바뀐기능수"]==1 and view["바뀐예시수"]==2
                host.act(dict(tool="apply"))
                new=Path(tmp)/"reviewed.ons"
                assert cli("run",new)=='[0, 500]'
                assert cli("run",new,"기획전시요금","--arg",0)=="0"
            else:
                assert labels[:2]==["조건식 개수>0 · > 뒤 항","개수>0 거짓 · 반환"]
                assert any("호출 경로 자전거완주추가점수 개수>0 참" in x for x in labels)
            original=json.loads(cli("value-roles",file,revision))
            for attack in ("statement","revision","order","value"):
                bad=deepcopy(original)
                if attack=="statement":bad["sites"][0]["statement"]["id"]=bad["sites"][1]["statement"]["id"]
                if attack=="revision":bad["revision"]="0"*64
                if attack=="order":bad["sites"].reverse()
                if attack=="value":bad["sites"][0]["before"][1]="9"
                try:role_review.projection(read(file),bad,host.engine.known)
                except Reject as e:assert str(e)=="E_ROLE"
                else:raise AssertionError(attack)
            samples.append(labels)
    return dict(labels=samples,invalid=8,modelCalls=0)

if __name__=="__main__":print(check())
