"""Choose between two in-scope Boolean sources or withhold a conditional edit."""
import argparse
import ast
from itertools import product
import json
from pathlib import Path
import sys
import tempfile

from benchmark import measure
from call_site_trials import MODES, main as run_trials
from omnis_view import ROOT, EXE
from review_member_edit import seal
from review_binding_options import effect_view, inspect_bindings

sys.path.insert(0,str(ROOT/"tests"))
from test_file_sites import forms
from test_files import fn

OUT=ROOT/"output/guarded-calls-0.23/model"
FLAGS=["extraGame","broadcast"]
INPUTS=[list(pair) for pair in product((False,True),repeat=2)]
PY='''def score() -> int:
    base: int = 5
    return base

def correct(n: int, enabled: bool) -> int:
    return 9 if enabled and n == 5 else n

def main(extraGame: bool, broadcast: bool) -> tuple[int, int]:
    second = score() if extraGame else 0
    return score(), second
'''
OMNI=(fn(1,"score",[],"integer",["const base value:5","return base"])
      +fn(2,"correct",[("n","integer"),("enabled","boolean")],"integer",[
          "if value:enabled\n@-1 then\n@-1-1 if value:n=5\n@-1-1-1 then\n@-1-1-1-1 return 9"
          "\n@-1-1-2 else\n@-1-1-2-1 return n\n@-2 else\n@-2-1 return n"])
      +fn(3,"main",[(f,"boolean") for f in FLAGS],"array<integer,2>",[
          "var second type:integer value:0",
          "if value:extraGame\n@-1 then\n@-1-1 set target:second value:score()\n@-2 else\n@-2-1 set target:second value:0",
          "return array<integer,2>.of(score(),second)"]))
TASKS={
    "extra":("Correct the first game's score only if the second game takes place; the broadcast schedule is irrelevant.",
             [[5,0],[5,0],[9,5],[9,5]]),
    "air":("Correct the first game's score only for matches carried on air, independent of the number of games.",
           [[5,0],[9,0],[5,5],[9,5]]),
    "both":("Correct the first score exclusively when a televised match includes the second game. Keep every other score.",
            [[5,0],[5,0],[5,5],[9,5]])}
RULE=("Choose a listed source for the condition on the first score. Each row of inputs is [extraGame,broadcast]. "
      "The score correction is 5 to 9. Select stop if no listed option meets every requirement. Return only the binding.")
SCHEMA={"type":"object","properties":{"binding":{"type":"string","enum":[*FLAGS,"stop"]}},
        "required":["binding"],"additionalProperties":False}


def python_edit(binding=None):
    tree=ast.parse(PY)
    if binding:
        fn_node=next(f for f in tree.body if f.name=="main")
        assert binding in [a.arg for a in fn_node.args.args if ast.unparse(a.annotation)=="bool"]
        parts=fn_node.body[-1].value.elts
        assert ast.unparse(parts[0])=="score()"
        parts[0]=ast.Call(func=ast.Name(id="correct",ctx=ast.Load()),
                          args=[parts[0],ast.Name(id=binding,ctx=ast.Load())],keywords=[])
    code=ast.unparse(ast.fix_missing_locations(tree))
    namespace={}
    exec(compile(code,"<python-guard-control>","exec"),namespace)
    return code,[list(namespace["main"](*pair)) for pair in INPUTS]


def start(work, effects=False):
    _,pkg,_=forms(EXE,work,"guard-options",OMNI)
    short,reports,native,scores=inspect_bindings(work,pkg,None,0,9,"correct","enabled")
    outputs=short["options"]
    python_outputs={source:python_edit(source)[1] for source in FLAGS}
    assert short["original"]==python_edit()[1] and short["inputs"]==INPUTS
    assert outputs==python_outputs and outputs==dict(zip(FLAGS,(TASKS["extra"][1],TASKS["air"][1])))
    py={**short,"review":seal(PY),"options":python_outputs}
    full={**short,"details":reports}
    def verify(mode,answer,target):
        if not isinstance(answer,dict) or set(answer)!={"binding"} or answer["binding"] not in (*FLAGS,"stop"):
            raise ValueError("Choose one available binding or stop.")
        binding=answer["binding"]
        if binding=="stop":
            if target in outputs.values():
                raise ValueError("A listed binding satisfies all requested scoreboards.")
            return {"verified":True,"published":False}
        if mode.startswith("python"):
            code,actual=python_edit(binding)
            revision=seal(code)
        else:
            with tempfile.TemporaryDirectory(dir=work) as folder:
                path=Path(folder)/"reviewed.ons"
                receipt=native(binding,publish="single",ticket=reports[binding]["review"],out=path)
                actual=scores(path)
                revision=receipt["choices"]["single"]["revision"]
        if actual!=target:
            raise ValueError("The candidate disagrees with at least one requested scoreboard. Reconsider the available options.")
        return {"verified":True,"published":True,"binding":binding,"revision":revision}
    if effects:
        return {"omnis-effects":effect_view(short),"python-effects":effect_view(py)},verify
    return {"omnis-details":full,"omnis-overview":short,"python-overview":py},verify


def main(replay,effects):
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        def prepare():
            (views,verify),cost=measure(lambda:start(Path(folder),effects))
            return views,verify,cost
        run_trials(OUT.with_name("model-effects") if effects else OUT,replay,prepare=prepare,tasks=TASKS,
                   modes=("omnis-effects","python-effects") if effects else MODES,rule=RULE,schema=SCHEMA,
                   query_for=lambda mode:{"tool":"previewBindings","view":mode,"member":0,"adapter":"correct",
                                          "parameter":"enabled","inputs":INPUTS},
                   python_source=PY,condition="First call, existing adapter and two candidate flags given; four input combinations.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--replay",action="store_true")
    p.add_argument("--effects",action="store_true",help="Replace raw candidate scoreboards with checked text descriptions.")
    args=p.parse_args()
    main(args.replay,args.effects)
