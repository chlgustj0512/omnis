"""Build the Korean policy and exercise both runtime branches, even on saved copies."""
from contextlib import contextmanager
from pathlib import Path
import json,subprocess,tempfile
from unittest.mock import patch
import trial_spaced as previous
from trial_spaced import ROOT,f,BIN,digest
import development_approval as dev

SOURCE=ROOT/"src/tools/clauses/decision_scope.py"
RULE=ROOT/"src/tools/조건범위.omni"
IMAGE=ROOT/"build/consent133.obc"
reader=f.module("consent_reader",SOURCE)
approval=previous.last.guard
guard=reader.Reader(BIN,IMAGE,approval,dev.future)
BASIC=previous.Candidate

def compile_rule(dest):
    subprocess.run([BIN,"build",RULE,dest],check=True,capture_output=True)
    assert digest(dest)==reader.POLICY

def guarded(kind= BASIC):
    class Guarded(approval.PendingReview,kind):
        def run(self,text,reply,rule):
            self.scope_decision=guard.inspect(text)
            answer=self.scope_decision["question"]
            if answer is not None:
                # Use the original closing and stale-snapshot path. A release
                # never calls a different policy on the original request.
                with patch.object(approval,"question",return_value=answer):
                    return super().run(text,reply,rule)
            return kind.run(self,text,reply,rule)
    return Guarded

original=f.flow.fixture.program
prior_check=f.checks

def program(p):
    flag=p["condition"]
    return original(p)+f"""
6 함수 조건별 모듈:앱 범위:공개
6-1 입력 {flag} 종류:판정
6-2 입력 신청수 종류:정수
6-3 출력 목록<정수>
6-4 조건 값:{flag}
6-4-1 참일때
6-4-1-1 반환 비교(값수:신청수)
6-4-2 거짓일때
6-4-2-1 반환 [0,0]
""".encode()

def checks(agent,p,home,source,lock,libs,*args):
    observed=prior_check(agent,p,home,source,lock,libs,*args)
    extra=[]
    for n in (1,13,10**20+3):
        for flag in ("false","true"):
            response=agent.execute(f.EXE,"run",home/"rebuilt.obc","앱::조건별","--arg",flag,"--arg",n)
            actual=json.loads(response)
            want=f.expected(p,*(args or (None,None,None)),n)[0] if flag=="true" else [0,0]
            assert actual==want
            extra.append([n,flag,actual])
    observed["conditional"]=extra
    return observed

@contextmanager
def host():
    with previous.on_host(),patch.object(f.flow.fixture,"program",program),patch.object(f,"checks",checks):
        yield
