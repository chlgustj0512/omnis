"""Independent approval of both the revision and the granularity of a write."""
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
from unicodedata import normalize
from test_build_paths import ROOT,OUT,TOOL,STAGE,FILES,PAST,previous,digest,revision,ok,rejected,QUERY,POSITIONS,ident
from review_build_paths import fixture,guards,SIZES,review
import trial_fill_choices
import test_member_selection as prior_client


def audit():
    cost=json.loads((OUT/"cost.json").read_bytes())
    assert cost["toolSha256"]=={n:digest(STAGE/n) for n in FILES}
    def no_call(*_):
        raise AssertionError("no unapproved model call")
    def reject(func,*args,**kwargs):
        try: func(*args,**kwargs)
        except ValueError: return
        raise AssertionError("expected rejection")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as wd:
        work=Path(wd)
        verified=0
        for n in SIZES:
            src,tag=fixture(work,n)
            case=cost["cases"][str(n)]
            assert case["sha256"]==digest(src)
            assert guards(src,tag,case)==case["guards"]
            verified+=len(case["guards"])
        old=previous(work)
        # Recheck the previous 72 decisions with the archived five-file
        # package after factoring the menu transport out of its client.
        with patch.object(prior_client,"STAGE",old.parent),patch.object(prior_client,"TOOL",old),patch.object(trial_fill_choices,"TOOL",old):
            saved=prior_client.audit()
            assert saved==json.loads((PAST/"selection.json").read_bytes())
        src=OUT/"게임체력.ons";rev=revision(src)
        for opts in ({},{"scope":"iteration"},{"scope":"unknown"},{"scope":True}):
            assert review(work/"absent.exe",work/"absent.ons",rev,*QUERY,into="체력",value=90,ask=no_call,**opts) is None
        def choose(raw):
            return review(TOOL,src,rev,*QUERY,into=normalize("NFD","체력"),scope="statement",value=90,
                          ask=lambda *_:raw)
        for msg in ('{"move":"1","move":"3"}','{"move":3}','{"move":"3","scope":"statement"}',
                    '{"move":"03"}','{"move":"--and"}','{"move":"9"}','{"move":"회복값"}'):
            reject(choose,msg)
        chosen=choose('{"move":"3"}')
        sid=ident(POSITIONS[3])
        fixed=review(TOOL,src,rev,*QUERY,into="체력",value=90,scope="statement",statement=sid)
        assert fixed==chosen and fixed.selected.in_loop
        approve=dict(revision=rev,statement=sid,scope="statement")
        reject(chosen.confirmed,**{**approve,"scope":"iteration"})
        reject(chosen.confirmed,**{**approve,"statement":ident(POSITIONS[1])})
        reject(chosen.confirmed,**{**approve,"revision":"0"*64})
        proposal=fixed.confirmed(**approve)
        dest=work/"approved.ons";args=proposal.arguments(dest)
        ok(TOOL,"edit-members",*args)
        assert json.loads(ok(TOOL,"verify-members",*args))["verified"]
        assert digest(dest)==digest(OUT/"회복조정.ons")
        stale=work/"stale.ons"
        rejected("E_REVISION",TOOL,"edit-members",dest,*proposal.arguments(stale)[1:])
        assert not stale.exists()
        return dict(toolSha256=cost["toolSha256"],previousResponses=saved["sameDecision"],invalidAnswers=7,
                    beforeQueryHolds=4,reviewRefusals=verified,approved=digest(dest),staleRejected=True)
if __name__=="__main__":
    result=audit()
    (OUT/"client-scope.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    print("PASS",result)
