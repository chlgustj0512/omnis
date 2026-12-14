"""Run the existing paired protocol with a project-wide writable-module contract.
Only --live sends local model requests. No answers are passed to either tool.
"""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
import sys
import trial_aim as t
from trial_aim import ROOT,HERE,EXE,LIB,WITNESS,read,lines,seal,digest,judge
from test_where import OUT,FILTER,RULE,WhereReview,public_settings
import where_review
import post_aim
import account_aim
import count_aim

PROOF=t.OUT/"verification.json"
PREVIOUS=t.LOCK
HISTORY=[*t.HISTORY,t.BASE]
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/f for f in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/WHERE-PLAN.md"
DATA=HERE/"layouts_where.py"
PUBLIC=(0,1,3,5)
CHECK=(*PUBLIC,-1,2,4,6,8)
ORIGINAL=judge.execute
PROMPT="""자연어 요청대로 옴니스 프로젝트를 편집해. 매번 JSON 명령 하나, 총 다섯 번까지야.
먼저 list로 공개 입력, 기능 이름과 위치를 찾아. 필요하면 source로 원문을 봐. 변경할 대상이 정해지지 않았으면 변경을 시도하지 말고 ask의 question에 실제 두 대상 이름을 넣어 물어봐.
먼저 seek로 원하는 결과를 제안해. goals 배열의 항목마다 {spec} 바뀐 결과 문자열 value를 적어. 조건에 맞는 입력을 모두 포함하고 나머지 공개 예시는 그대로 둬.
위치를 직접 바꾸려면 edit의 changes 배열에 편집가능이 true인 위치 번호 site와 문자열 old, new를 적어. 두 제안 도구를 합쳐 두 번까지야. 정수는 십진 문자열, 글자는 내용 그대로, 판정은 true 또는 false 문자열이야.
출력과 변경 위치가 모두 맞는 후보 한 개만 apply의 candidate 번호로 확정해야 완료야. 사용자가 지정한 위치가 있다면 반드시 지켜."""
def prompt(arm):
    return PROMPT.format(spec={
      "focus":"바꿀 공개 예시의 번호 목록 cases와",
      "split":"정확한 기능 이름 entry, 입력을 비교할 기호 op, 비교 기준 정수 문자열 bound와"}[arm])

def build_protocol():
    assert digest(PROOF)=="baafb99ca531889d289598ba92e44c600130f562ee2ca0eab16476ef0d33639a"
    assert digest(FILTER)==where_review.IMAGE and len(HISTORY)==57
    cfg=read(PREVIOUS)
    assert all(digest(ROOT/k)==v for k,v in cfg["files"].items())
    for p in (PROOF,PREVIOUS,FILTER,RULE,PLAN,DATA.with_name("test_where.py"),OUT/"checks.json",HERE/"smoke_where.py",
              HERE/"account_aim.py",HERE/"post_aim.py",HERE/"count_where.py",HERE/"trial_where.py",
              ROOT/"src/tools/where_review.py",HERE/"judge_public.py",HERE/"count_separate.py"):
        cfg["files"][p.relative_to(ROOT).as_posix()]=digest(p)
    cfg.update(format="omnis-where-trial/1",order=148921,seeds=[17,91],
        prompts={arm:prompt(arm) for arm in cfg["arms"]},public=list(PUBLIC),check=list(CHECK),
        exposure=dict(focus="seek by public input indices",split="seek by entry and input comparison"),
        hold="blind review of missing choice, independent human review not measured",
        scope="only public module settings serving requested features, with any explicit position constraints")
    return cfg

def make_editor(*args,by=False):
    return WhereReview(*args,image=FILTER,by_condition=by,writable=public_settings(args[3]))

def execute(exe,project,home,p,c,arm,fetch):
    def factory(*args):
        return make_editor(*args,by=arm=="split")
    with patch.object(judge,"AimReview",factory):
        return ORIGINAL(exe,project,home,p,c,arm,fetch)

@contextmanager
def environment():
    # Restore module globals before returning. Trial 147's library and files are immutable.
    with patch.multiple(t,LOCK=LOCK,LOG=LOG,RESPONSES=RESPONSES,BASE=BASE,SUITE=SUITE,PROJECTS=PROJECTS,
                        DATA=DATA,OUT=OUT,HISTORY=HISTORY,protocol=build_protocol,
                        adapter=SimpleNamespace(AimReview=make_editor)), \
         patch.multiple(judge,PUBLIC=PUBLIC,CHECK=CHECK,prompt=prompt,execute=execute), \
         patch.object(count_aim,"OUT",OUT):
        yield

def validate():
    cfg,projects,cases,overlap=t.inspect()
    assert overlap["previousSuites"]==57
    for n,(p,c) in enumerate(zip(projects,cases,strict=True)):
        package=BASE/str(n)/"app.ons"
        nodes=read(package)["nodes"]
        settings=public_settings(package)
        assert len(settings)==2
        functions=[f["attributes"] for f in nodes if f["id"] in settings]
        assert {f["module"] for f in functions}==set(p["modules"])
        assert {f["name"]for f in functions}=={p["leaf"]}
        assert all(k in set(PUBLIC+CHECK) for k in p["minimum"])
        if c["group"]=="open":
            for v,allowed in zip(c["wanted"],c["allow"],strict=True):
                assert allowed==([] if v==p["old"] else list(range(1,p["width"]+1)))
    return cfg

def prepare():
    assert read(LOCK)==build_protocol()
    import layouts_where
    with patch.dict(sys.modules,layouts_aim=layouts_where):
        t.prepare()
    validate()

def mode(action):
    if action=="--freeze":
        assert not BASE.exists() and not DATA.exists()
        cfg=build_protocol()
        BASE.mkdir()
        seal(LOCK,cfg)
        print("locked",digest(LOCK))
        return
    with environment():
        if action=="--prepare":prepare();return
        validate()
        if action=="--controls":
            doc=t.controls()
            seal(OUT/"controls.json",doc)
            print(doc)
        elif action=="--live":
            with t.local_draft.private():t.play(True)
        elif action=="--blind":
            seal(OUT/"blind.json",count_aim.blind())
        elif action=="--replay":
            result=post_aim.replay()
            seal(OUT/"replay.json",result)
            print(result)
        elif action=="--score":
            doc=account_aim.recount(True)
            seal(OUT/"scores.json",doc)
            print(doc["receipts"])
        else:raise ValueError(action)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    action,=sys.argv[1:]
    mode(action)
