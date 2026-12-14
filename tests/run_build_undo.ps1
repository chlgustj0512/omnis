#Requires -Version 7.0
# Use the recorded binaries. The two local models are not needed for replay.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$root = Join-Path $PWD 'output/build-undo-0.23'
$evidence = Get-Content -Raw -LiteralPath (Join-Path $root 'verification.json') | ConvertFrom-Json -AsHashtable
foreach ($file in $evidence.toolSha256.Keys) {
    if ((Get-FileHash -LiteralPath (Join-Path $PWD "build/standalone/$file")).Hash -ne $evidence.toolSha256[$file]) {
        throw "기록과 다른 도구 $file"
    }
}
# All three local inference experiments are replayed from immutable logs.
foreach ($record in $evidence.receipts.Keys) {
    if ($record -match '^(selection|choice|choice-clean)/[^/]+/.*[.]jsonl$') {
        if ((Get-FileHash -LiteralPath (Join-Path $root $record)).Hash -ne $evidence.receipts[$record]) {
            throw "기록과 다른 질문 또는 답변 $record"
        }
    }
}
$ErrorActionPreference='Stop'; foreach ($suite in 'self','corpus','errors','reviews','examples','native','links','time') { python -X utf8 tests/test_standalone_build.py $suite --out output/build-undo-0.23/regression; if ($LASTEXITCODE -ne 0) { throw "검사 실패 $suite" } }; python -X utf8 tests/test_build_annotations.py --out output/build-undo-0.23/annotations; if ($LASTEXITCODE -ne 0) { throw "계산식 대조 실패" }; python -X utf8 tests/test_operator_referrers.py --out output/build-undo-0.23/referrers
if ($LASTEXITCODE -ne 0) { throw '시험 중단 suite31' }

python -X utf8 tests/test_standalone_build.py hardware --out output/build-undo-0.23/regression
if ($LASTEXITCODE -ne 0) { throw '시험 중단 hw31' }

python -X utf8 tests/undo_release.py launch
if ($LASTEXITCODE -ne 0) { throw '시험 중단 launch31' }

python -X utf8 tests/test_rv64.py ./build/omnis-opt-seed.exe
if ($LASTEXITCODE -ne 0) { throw '시험 중단 rv6431' }

python -X utf8 tests/test_fixed.py ./build/omnis-opt-seed.exe
if ($LASTEXITCODE -ne 0) { throw '시험 중단 fixed31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_results as r,test_write_history as h;r.OUT=h.OUT=r.ROOT/'output/build-undo-0.23/results';r.main();h.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 reg31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_collections as c,test_write_uses as u;c.OUT=u.OUT=c.ROOT/'output/build-undo-0.23/collections';c.main();u.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 collect31' }

python -X utf8 tests/undo_release.py locations
if ($LASTEXITCODE -ne 0) { throw '시험 중단 locations31' }

python -X utf8 tests/test_bits.py ./build/omnis-opt-seed.exe
if ($LASTEXITCODE -ne 0) { throw '시험 중단 bits31' }

python -X utf8 tests/test_fixed_arrays.py ./build/omnis-opt-seed.exe --report build/omnis-opt-seed-fixed_arrays.json
if ($LASTEXITCODE -ne 0) { throw '시험 중단 fixed_arrays31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_history_client as h,test_use_client as u;from test_build_record_results import wire,previous,ROOT;OUT=ROOT/'output/build-undo-0.23';import tempfile,trial_use_choices as t;from pathlib import Path;d=tempfile.TemporaryDirectory(dir=ROOT/'tmp');t.STAGE=previous(Path(d.name)).parent; a=h.audit();print(a['counts']); (OUT/'results/replay.json').write_text(wire(a),encoding='utf8');b=u.audit();print(b['counts']); (OUT/'collections/replay.json').write_text(wire(b),encoding='utf8')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 again31' }

$ErrorActionPreference='Stop'; foreach ($suite in 'types','layout','words','fields') { python -X utf8 "tests/test_build_$suite.py" --out "output/build-undo-0.23/$suite"; if ($LASTEXITCODE -ne 0) { throw "검사 실패 $suite" } }; python -X utf8 tests/test_input_types.py --out output/build-undo-0.23
if ($LASTEXITCODE -ne 0) { throw '시험 중단 more31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_names as n, test_read_contracts as c;n.OUT=c.OUT=n.ROOT/'output/build-undo-0.23/names';n.main();c.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 older31' }

python -X utf8 tests/test_build_impact.py --out output/build-undo-0.23/impact
if ($LASTEXITCODE -ne 0) { throw '시험 중단 impact31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_audit as a,test_effect_sites as e,test_task_audit_clients as v;from pathlib import Path;a.FRESH=e.FRESH=v.FRESH=a.ROOT/'build/omnis-opt-seed.exe';a.STRESS=e.STRESS=a.ROOT/'build/omnis-opt-stress.exe';a.OUT=e.OUT=v.OUT=a.ROOT/'output/build-undo-0.23/audit';a.main();e.main();v.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 prior31' }

foreach ($test in 'tasks','task_scopes','cleanups','effects','modules','channels','channel_records') { python -X utf8 "tests/test_$test.py" ./build/omnis-opt-seed.exe; if ($LASTEXITCODE -ne 0) { throw "시험 오류 $test" } }
if ($LASTEXITCODE -ne 0) { throw '시험 중단 tasks31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_record_results as r,test_expression_buckets as b,test_copy_uses as u,test_result_review as c;w=r.ROOT/'output/build-undo-0.23/records';r.OUT=u.OUT=c.OUT=b.OUT=w;r.main();u.main();t=r.tempfile.TemporaryDirectory(dir=r.ROOT/'tmp');report=b.audit(r.Path(t.name));(w/'keywords.json').write_text(r.wire(report),encoding='utf8');report=c.audit(r.Path(t.name),r.previous(r.Path(t.name)));(w/'comparison-review.json').write_text(r.wire(report),encoding='utf8');t.cleanup();print('PASS prior review')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 prev31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_stages as s,test_field_routes as f;s.OUT=f.OUT=s.ROOT/'output/build-undo-0.23/stages';s.main();f.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 previous31' }

python -X utf8 tests/undo_release.py test_launch_board
if ($LASTEXITCODE -ne 0) { throw '시험 중단 board31' }

python -X utf8 tests/undo_release.py test_launch_clarify
if ($LASTEXITCODE -ne 0) { throw '시험 중단 clarify31' }

python -X utf8 tests/undo_release.py test_launch_focus
if ($LASTEXITCODE -ne 0) { throw '시험 중단 focus31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_duty as d,test_duty_clients as c;d.FRESH=c.FRESH=d.ROOT/'build/omnis-opt-seed.exe';d.STRESS=d.ROOT/'build/omnis-opt-stress.exe';d.OUT=c.OUT=d.ROOT/'output/build-undo-0.23';d.main();c.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 duty31' }

python -X utf8 tests/test_wait_sites.py ./build/omnis-opt-seed.exe --out output/build-undo-0.23/legacy-waits; if ($LASTEXITCODE -ne 0) { throw '대기 기록 실패' }; python -X utf8 tests/test_task_fuel.py ./build/omnis-opt-seed.exe --previous
if ($LASTEXITCODE -ne 0) { throw '시험 중단 extra31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_fills as f, test_fill_states as s;f.OUT=s.OUT=f.ROOT/'output/build-undo-0.23/fills';f.main();s.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 fills31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_paths as p, test_round_paths as r;p.OUT=r.OUT=p.ROOT/'output/build-undo-0.23/paths';p.main();data=r.audit(True);(p.OUT/'rounds.json').write_text(p.json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8');print('PASS rounds')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 paths31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_cases as c;c.OUT=c.ROOT/'output/build-undo-0.23/cases';c.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 cases31' }

python -X utf8 tests/undo_release.py review_board_replay
if ($LASTEXITCODE -ne 0) { throw '시험 중단 replay31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_members as m;m.OUT=m.ROOT/'output/build-undo-0.23/members';m.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 member31' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_space as s, test_space_publication as p;s.OUT=p.OUT=s.ROOT/'output/build-undo-0.23/space';s.main();t=s.tempfile.TemporaryDirectory(dir=s.ROOT/'tmp');w=s.Path(t.name);data=dict(toolSha256={n:s.digest(s.STAGE/n) for n in s.FILES},scope=p.scopes(w),races=p.competing(w));(s.OUT/'publication.json').write_text(s.json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8');print('PASS',data['races']);t.cleanup()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 space31' }

python -X utf8 tests/undo_release.py test_launch_slot
if ($LASTEXITCODE -ne 0) { throw '시험 중단 slots31' }

python -X utf8 tests/undo_release.py test_build_shifts
if ($LASTEXITCODE -ne 0) { throw '시험 중단 shift31' }

python -X utf8 tests/undo_release.py test_shift_contract
if ($LASTEXITCODE -ne 0) { throw '시험 중단 vec31' }

python -X utf8 tests/undo_release.py test_shift_contract prior
if ($LASTEXITCODE -ne 0) { throw '시험 중단 legacy31' }

python -X utf8 tests/undo_release.py test_shift_flow
if ($LASTEXITCODE -ne 0) { throw '시험 중단 arith31' }

python -X utf8 tests/undo_release.py test_build_logic
if ($LASTEXITCODE -ne 0) { throw '시험 중단 logic31' }

python -X utf8 tests/undo_release.py review_clarify
if ($LASTEXITCODE -ne 0) { throw '시험 중단 sim31' }

python -X utf8 tests/undo_release.py test_build_rem
if ($LASTEXITCODE -ne 0) { throw '시험 중단 rem31' }

python -X utf8 tests/undo_release.py test_build_demand
if ($LASTEXITCODE -ne 0) { throw '시험 중단 reread31' }

python -X utf8 tests/undo_release.py test_truth_demand
if ($LASTEXITCODE -ne 0) { throw '시험 중단 demand31' }

python -X utf8 tests/undo_release.py review_launch_slot
if ($LASTEXITCODE -ne 0) { throw '시험 중단 slotcost31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import test_file_chunks as f;f.PROBE=f.ROOT/'build/omnis-opt-probe.exe';import test_chunk_budget as b;import json,tempfile; out=f.ROOT/'output/build-undo-0.23';exe=f.ROOT/'build/omnis-opt-seed.exe';t=tempfile.TemporaryDirectory(dir=f.ROOT/'tmp');p=f.Path(t.name);a=f.run(exe,p,None);(out/'chunk-files.json').write_text(json.dumps(a,ensure_ascii=False,indent=2),encoding='utf8');t.cleanup();t=tempfile.TemporaryDirectory(dir=f.ROOT/'tmp');p=f.Path(t.name);c=b.suite(exe,p,None,True);(out/'chunk-budget.json').write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf8');t.cleanup();print('PASS',len(c['cases']),c['large']['fileBytes'])"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 chunks31' }

python -X utf8 tests/undo_release.py cost
if ($LASTEXITCODE -ne 0) { throw '시험 중단 cost31' }

python -X utf8 tests/undo_release.py replay_rem_history
if ($LASTEXITCODE -ne 0) { throw '시험 중단 hist31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['test_build_opt'];runpy.run_module('test_build_opt',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 opt31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['test_small_edges'];runpy.run_module('test_small_edges',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 edges31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['test_opt_edges'];runpy.run_module('test_opt_edges',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 moreOpt31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();runpy.run_module('review_exact',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 times31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['review_small'];runpy.run_module('review_small',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 time31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['review_opt'];runpy.run_module('review_opt',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 optCost31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['test_slot_intent'];runpy.run_module('test_slot_intent',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 intent31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['test_slot_intent','--replay'];runpy.run_module('test_slot_intent',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 response31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['export_slot_intent'];runpy.run_module('export_slot_intent',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 export31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['check_slot_page'];runpy.run_module('check_slot_page',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 page31' }

python -X utf8 tests/trial_slot_local.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 freeze31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['review_slot_local'];runpy.run_module('review_slot_local',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 local31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['review_local_cost'];runpy.run_module('review_local_cost',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 localCost31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['export_slot_local'];runpy.run_module('export_slot_local',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 localExport31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['check_slot_local'];runpy.run_module('check_slot_local',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 localPage31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['test_argument_edits'];runpy.run_module('test_argument_edits',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 arg31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['review_arguments'];runpy.run_module('review_arguments',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 bench31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['argument_controls'];runpy.run_module('argument_controls',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 control31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['trial_arguments'];runpy.run_module('trial_arguments',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 frozen31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['review_argument_history'];runpy.run_module('review_argument_history',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 score31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['trial_arguments','--omit'];runpy.run_module('trial_arguments',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 cleanFreeze31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['review_argument_history','--omit'];runpy.run_module('review_argument_history',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 scoreClean31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['export_argument_history'];runpy.run_module('export_argument_history',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 exportArgs31' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import undo_release as r;r.setup();sys.argv=['check_argument_history'];runpy.run_module('check_argument_history',run_name='__main__')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 checkArgs31' }

python -X utf8 tests/test_argument_restore.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 restore31' }

python -X utf8 tests/trial_restore.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 restoreReplay31' }

python -X utf8 tests/review_restore.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 newScore31' }

python -X utf8 tests/export_restore.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 exportRestore31' }

python -X utf8 tests/check_restore.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 checkRestore31' }

python -X utf8 tests/package_build_undo.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 pack31' }

python -X utf8 tmp/pdfs/review_build_undo.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 pdf31' }

python -X utf8 tests/verify_build_undo.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 verify31' }
