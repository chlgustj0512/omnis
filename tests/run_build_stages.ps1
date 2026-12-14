#Requires -Version 7.0
# Run against the released tool set. A different build must have its own new model logs.
# Default is offline replay. Keep the prior archives and frozen seed intact.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/global'; $env:ZIG_LOCAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/local'; & ./.tools/zig-x86_64-windows-0.17.0/zig.exe cc -target x86_64-windows-gnu -mcpu=x86_64 -std=c11 -Wall -Wextra -Werror -pedantic -O2 -g src/seed/main.c src/seed/number.c -municode -lnormaliz -lbcrypt -o build/omnis-stages-seed.exe; if ($LASTEXITCODE -eq 0) { ./build/omnis-stages-seed.exe --version } else { exit $LASTEXITCODE }
if ($LASTEXITCODE -ne 0) { throw '시험 중단 sb14' }

python -X utf8 tests/test_build_stages.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 stages14' }

python -X utf8 tests/test_field_routes.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 field14' }

$ErrorActionPreference='Stop'; foreach ($suite in 'self','corpus','errors','reviews','examples','native','links','time') { python -X utf8 tests/test_standalone_build.py $suite --out output/build-stages-0.23/regression; if ($LASTEXITCODE -ne 0) { throw "검사 실패 $suite" } }; python -X utf8 tests/test_build_annotations.py --out output/build-stages-0.23/annotations; if ($LASTEXITCODE -ne 0) { throw "계산식 대조 실패" }; python -X utf8 tests/test_operator_referrers.py --out output/build-stages-0.23/referrers
if ($LASTEXITCODE -ne 0) { throw '시험 중단 suite14' }

$ErrorActionPreference='Stop'; foreach ($suite in 'types','layout','words','fields') { python -X utf8 "tests/test_build_$suite.py" --out "output/build-stages-0.23/$suite"; if ($LASTEXITCODE -ne 0) { throw "검사 실패 $suite" } }; python -X utf8 tests/test_input_types.py --out output/build-stages-0.23
if ($LASTEXITCODE -ne 0) { throw '시험 중단 more14' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_results as r,test_write_history as h;r.OUT=h.OUT=r.ROOT/'output/build-stages-0.23/results';r.main();h.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 reg14' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_record_results as r,test_expression_buckets as b,test_copy_uses as u,test_result_review as c;w=r.ROOT/'output/build-stages-0.23/records';r.OUT=u.OUT=c.OUT=b.OUT=w;r.main();u.main();t=r.tempfile.TemporaryDirectory(dir=r.ROOT/'tmp');report=b.audit(r.Path(t.name));(w/'keywords.json').write_text(r.wire(report),encoding='utf8');report=c.audit(r.Path(t.name),r.previous(r.Path(t.name)));(w/'comparison-review.json').write_text(r.wire(report),encoding='utf8');t.cleanup();print('PASS prior review')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 prev14' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_names as n, test_read_contracts as c;n.OUT=c.OUT=n.ROOT/'output/build-stages-0.23/names';n.main();c.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 older14' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_members as m;m.OUT=m.ROOT/'output/build-stages-0.23/members';m.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 member14' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_space as s, test_space_publication as p;s.OUT=p.OUT=s.ROOT/'output/build-stages-0.23/space';s.main();t=s.tempfile.TemporaryDirectory(dir=s.ROOT/'tmp');w=s.Path(t.name);data=dict(toolSha256={n:s.digest(s.STAGE/n) for n in s.FILES},scope=p.scopes(w),races=p.competing(w));(s.OUT/'publication.json').write_text(s.json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8');print('PASS',data['races']);t.cleanup()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 space14' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_collections as c,test_write_uses as u;c.OUT=u.OUT=c.ROOT/'output/build-stages-0.23/collections';c.main();u.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 collect14' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_fills as f, test_fill_states as s;f.OUT=s.OUT=f.ROOT/'output/build-stages-0.23/fills';f.main();s.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 fills14' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_paths as p, test_round_paths as r;p.OUT=r.OUT=p.ROOT/'output/build-stages-0.23/paths';p.main();data=r.audit(True);(p.OUT/'rounds.json').write_text(p.json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8');print('PASS rounds')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 paths14' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_cases as c;c.OUT=c.ROOT/'output/build-stages-0.23/cases';c.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 cases14' }

python -X utf8 tests/test_standalone_build.py hardware --out output/build-stages-0.23/regression
if ($LASTEXITCODE -ne 0) { throw '시험 중단 hw14' }

python -X utf8 tests/test_build_impact.py --out output/build-stages-0.23/impact
if ($LASTEXITCODE -ne 0) { throw '시험 중단 impact14' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_history_client as h,test_use_client as u;from test_build_record_results import wire,previous,ROOT;OUT=ROOT/'output/build-stages-0.23';import tempfile,trial_use_choices as t;from pathlib import Path;d=tempfile.TemporaryDirectory(dir=ROOT/'tmp');t.STAGE=previous(Path(d.name)).parent; a=h.audit();print(a['counts']); (OUT/'results/replay.json').write_text(wire(a),encoding='utf8');b=u.audit();print(b['counts']); (OUT/'collections/replay.json').write_text(wire(b),encoding='utf8')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 again14' }

python -X utf8 tests/trial_field_routes.py --replay
if ($LASTEXITCODE -ne 0) { throw '시험 중단 model14' }

python -X utf8 tests/review_field_copies.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 cost14' }

python -X utf8 tests/review_field_trials.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 trials14' }

python -X utf8 tests/review_field_controls.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 ctrl14' }

python -X utf8 tests/trial_field_python.py --replay
if ($LASTEXITCODE -ne 0) { throw '시험 중단 modelpy14' }

python -X utf8 tests/review_field_transcripts.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 trans14' }

python -X utf8 tests/package_build_stages.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 pkg14' }

python -X utf8 tmp/pdfs/review_build_stages.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 render14' }

python -X utf8 tests/verify_build_stages.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 verify14' }
