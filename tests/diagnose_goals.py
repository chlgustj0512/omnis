"""Post-hoc explanation experiment only. No replacement of held-out scores.
Keep the projects, permissions and stored goal choices, expose names instead
of numbered options. Translate a complete label to a slot by exact lookup."""
from run_goals import *
import random
DLOG=BASE/"labels.jsonl"
STEPS=BASE/"labels-stages.jsonl"
SEAL=BASE/"labels.json"
INTRO="""옴니스 프로젝트를 편집하는 중이다. 사용자 문장에서 변경할 사용처와 적용 기준을 찾아 도구 이름을 그대로 답해.
수량과 무관하면 한 번만, 한 수량마다 적용하면 그 수량에 비례, 두 수량 모두에 비례하면 두 수량의 곱을 선택해.
어느 사용처인지 정할 수 없으면 대상 질문, 어떤 수량에 따라 바꿀지 정할 수 없으면 기준 질문을 선택해."""
def config():
    return dict(file=digest(Path(__file__)),protocol=digest(PROTOCOL),suite=digest(SUITE),originalLog=digest(LOG),
                intro=INTRO,orderSeed=9901,observed=True)
def labels(meta):
    choices={}
    for alias,role in zip(meta["names"],meta["roles"]):
        for rule,term in meta["rules"]:
            choices[role.split("::")[-1]+" · "+term]=str(len(choices)+1)
    choices.update({"대상 질문":"ask-target","기준 질문":"ask-basis"})
    assert len(choices)==10
    return choices

def explain(folder,home,c,arm,model,respond):
    def named(messages,schema,j):
        meta=read(folder/"goals.json")
        original=labels(meta)
        # The listed order is native package order, which can differ from
        # aliases in goals.json. Recover the exact displayed number by role.
        choices={}
        view=messages[2]["content"]
        for text,num in original.items():
            if not num.isdigit():
                choices[text]=num;continue
            idx,term=divmod(int(num)-1,4)
            name=meta["roles"][idx]
            entry,=[s for s in view.splitlines()if s.startswith(name+" ")]
            suffix=meta["rules"][term][1]
            positions=re.findall(r"\[([0-9]+)\]"+re.escape(suffix)+r"(?: |$)",entry)
            assert len(positions)==1
            choices[text]=positions[0]
        assert set(choices.values())==set(schema["properties"]["tool"]["enum"])
        # The same order as in the prior goal arm. Preserve aliases and the
        # public function name in the evidence available to located tasks.
        idx=sorted(choices,key=lambda key:list(schema["properties"]["tool"]["enum"]).index(choices[key]))
        info=[re.sub(r"\s*\[.*$","",s)for s in view.splitlines()]
        prompt=[dict(role="system",content=INTRO),messages[1],dict(role="user",content="\n".join(info+idx))]
        request=driver.app.schema(idx,len(choices)-2)
        r=respond(prompt,request,0)
        parsed=driver.app.parse(r["answer"],idx)
        adapted=wire(dict(tool=choices[parsed["tool"]]))if parsed else "{}"
        return dict(r,rawAnswer=r["answer"],answer=adapted,order=idx,actualPrompt=driver.key(wire(prompt)))
    return episode(folder,home,c,arm,model,named)
def sequence(cfg,cs):
    for m,i,a in schedule(cfg,cs):
        if a=="goal":yield m,i,a
def diagnose(rows):
    cfg,cases=inspect_suite()
    assert list(sequence(cfg,cases))==[(r["model"],r["index"],r["arm"])for r in rows]
    assert len(rows)==24 and all(r["seal"]==digest(SUITE)for r in rows)
    stats={g:{m:summary([r for r in rows if r["group"]==g and m in (r["model"],"pool")])
              for m in (*MODELS,"pool")}for g in cfg["groups"]}
    events=[json.loads(s)for s in STEPS.read_bytes().splitlines()]
    assert len([v for v in events if v["stage"]=="done"])==len(rows)
    return dict(stats=stats,log=digest(DLOG),stages=digest(STEPS),modelCalls=len(rows),heldOut=False)
def rerun(live=False):
    assert read(SEAL)==config()
    if live:assert not DLOG.exists()and not STEPS.exists()
    cases=inspect_suite()
    with patch.multiple(driver,BASE=BASE,SUITE=SUITE,LOG=DLOG,inspect_suite=lambda:cases,schedule=sequence,
                        episode=explain,report=lambda rows:rows),patch.multiple(lab,LOGGING=live,STAGES=STEPS):
        rows=driver.play(live)
    return diagnose(rows)
if __name__=="__main__":
    assert __debug__
    if "--seal"in sys.argv:
        assert not DLOG.exists()and not STEPS.exists()
        driver.sealed(SEAL,config())
    else:
        result=rerun("--live"in sys.argv)
        if "--record"in sys.argv:save("diagnostic",result)
        assert result==read(OUT/"diagnostic.json")
        print("PASS",result["stats"]["open"]["pool"])
