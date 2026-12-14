"""Run the previous reader, lookup, and response checks against this compiler."""
from test_list_edit import (EXE,BEFORE,PRIOR,ROOT,OUT,Path,sys,digest,read,setup,patch,save,get,
                            contextmanager,ExitStack,tempfile)
from verify_layout import stable
import test_function_table as tables
import test_signature_queries as queries
import review_signatures as answers
import trial_signatures as prompts
import test_literal_selection as literal
import review_value_pairs as paired

def with_fixture(k):
    if k=="frozen":return read(PRIOR/"frozen.json")
    return get(k)
@contextmanager
def context():
    with ExitStack() as stack:
        for mod in (tables,queries,answers,literal,paired):
            stack.enter_context(patch.multiple(mod,EXE=EXE,BEFORE=BEFORE,get=with_fixture))
        stack.enter_context(patch.object(answers,"OUT",OUT))
        stack.enter_context(patch.multiple(literal,OUT=OUT,HELPER=OUT/"literal.obc"))
        stack.enter_context(patch.object(tables,"setup",setup))
        yield

def run(w,k):
    with context():
        if k=="functions":return tables.run(w)
        if k=="tables":return tables.types_again(w)
        if k=="queries":return queries.run(w)
        if k=="questions":
            with patch.object(prompts,"EXE",EXE):result=prompts.prepare()
            assert result==dict(read(PRIOR/"questions.json"),binary=digest(EXE))
            return result
        if k=="literals":return literal.run(w)
        if k=="ai":return answers.trial()
        if k=="changes":return answers.change_tests(w,get("ai"))
        if k=="timing":return queries.measure()
        if k=="paired":return paired.run(w)
    raise AssertionError(k)
SUITE=["functions","tables","queries","questions","literals","ai","changes","timing","paired"]
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for k in sys.argv[1:]or SUITE:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d),k)
        if not (OUT/(k+".json")).exists():save(k,r)
        if k!="timing":assert stable(get(k))==stable(r)
        print("PASS",k,r["summary"]if k in ("functions","tables")else "",flush=True)
