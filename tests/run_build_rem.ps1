#Requires -Version 7.0
# Use the recorded binaries. The two local models are not needed for replay.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$root = Join-Path $PWD 'output/build-rem-0.23'
$evidence = Get-Content -Raw -LiteralPath (Join-Path $root 'verification.json') | ConvertFrom-Json -AsHashtable
foreach ($file in $evidence.toolSha256.Keys) {
    if ((Get-FileHash -LiteralPath (Join-Path $PWD "build/standalone/$file")).Hash -ne $evidence.toolSha256[$file]) {
        throw "기록과 다른 도구 $file"
    }
}
$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/global'; $env:ZIG_LOCAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/local'; & ./.tools/zig-x86_64-windows-0.17.0/zig.exe cc -target x86_64-windows-gnu -mcpu=x86_64 -std=c11 -Wall -Wextra -Werror -pedantic -O2 -g src/seed/main.c src/seed/number.c -municode -lnormaliz -lbcrypt -o build/omnis-rem-seed.exe; if ($LASTEXITCODE -eq 0) { ./build/omnis-rem-seed.exe --version } else { exit $LASTEXITCODE }
if ($LASTEXITCODE -ne 0) { throw '시험 중단 sb25' }

$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/global'; $env:ZIG_LOCAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/local'; & ./.tools/zig-x86_64-windows-0.17.0/zig.exe cc -target x86_64-windows-gnu -mcpu=x86_64 -std=c11 -Wall -Wextra -Werror -pedantic -O2 -DOMNIS_GC_STRESS=1 -g src/seed/main.c src/seed/number.c -municode -lnormaliz -lbcrypt -o build/omnis-rem-stress.exe; if ($LASTEXITCODE -eq 0) { ./build/omnis-rem-stress.exe --version } else { exit $LASTEXITCODE }
if ($LASTEXITCODE -ne 0) { throw '시험 중단 stress25' }

$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/global'; $env:ZIG_LOCAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/local'; & ./.tools/zig-x86_64-windows-0.17.0/zig.exe cc -target x86_64-windows-gnu -mcpu=x86_64 -std=c11 -Wall -Wextra -Werror -pedantic -O2 -g tests/file_probe.c src/seed/number.c -municode -lnormaliz -lbcrypt -o build/omnis-rem-probe.exe; if ($LASTEXITCODE -eq 0) { ./build/omnis-rem-probe.exe real check ./examples/files/읽기인계.omni } else { exit $LASTEXITCODE }
if ($LASTEXITCODE -ne 0) { throw '시험 중단 probeBuild25' }

$ErrorActionPreference='Stop'; foreach ($suite in 'self','corpus','errors','reviews','examples','native','links','time') { python -X utf8 tests/test_standalone_build.py $suite --out output/build-rem-0.23/regression; if ($LASTEXITCODE -ne 0) { throw "검사 실패 $suite" } }; python -X utf8 tests/test_build_annotations.py --out output/build-rem-0.23/annotations; if ($LASTEXITCODE -ne 0) { throw "계산식 대조 실패" }; python -X utf8 tests/test_operator_referrers.py --out output/build-rem-0.23/referrers
if ($LASTEXITCODE -ne 0) { throw '시험 중단 suite25' }

python -X utf8 tests/test_standalone_build.py hardware --out output/build-rem-0.23/regression
if ($LASTEXITCODE -ne 0) { throw '시험 중단 hw25' }

python -X utf8 tests/rem_release.py launch
if ($LASTEXITCODE -ne 0) { throw '시험 중단 launch25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_results as r,test_write_history as h;r.OUT=h.OUT=r.ROOT/'output/build-rem-0.23/results';r.main();h.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 reg25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_collections as c,test_write_uses as u;c.OUT=u.OUT=c.ROOT/'output/build-rem-0.23/collections';c.main();u.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 collect25' }

python -X utf8 tests/rem_release.py locations
if ($LASTEXITCODE -ne 0) { throw '시험 중단 locations25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_history_client as h,test_use_client as u;from test_build_record_results import wire,previous,ROOT;OUT=ROOT/'output/build-rem-0.23';import tempfile,trial_use_choices as t;from pathlib import Path;d=tempfile.TemporaryDirectory(dir=ROOT/'tmp');t.STAGE=previous(Path(d.name)).parent; a=h.audit();print(a['counts']); (OUT/'results/replay.json').write_text(wire(a),encoding='utf8');b=u.audit();print(b['counts']); (OUT/'collections/replay.json').write_text(wire(b),encoding='utf8')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 again25' }

$ErrorActionPreference='Stop'; foreach ($suite in 'types','layout','words','fields') { python -X utf8 "tests/test_build_$suite.py" --out "output/build-rem-0.23/$suite"; if ($LASTEXITCODE -ne 0) { throw "검사 실패 $suite" } }; python -X utf8 tests/test_input_types.py --out output/build-rem-0.23
if ($LASTEXITCODE -ne 0) { throw '시험 중단 more25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_names as n, test_read_contracts as c;n.OUT=c.OUT=n.ROOT/'output/build-rem-0.23/names';n.main();c.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 older25' }

python -X utf8 tests/test_build_impact.py --out output/build-rem-0.23/impact
if ($LASTEXITCODE -ne 0) { throw '시험 중단 impact25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_record_results as r,test_expression_buckets as b,test_copy_uses as u,test_result_review as c;w=r.ROOT/'output/build-rem-0.23/records';r.OUT=u.OUT=c.OUT=b.OUT=w;r.main();u.main();t=r.tempfile.TemporaryDirectory(dir=r.ROOT/'tmp');report=b.audit(r.Path(t.name));(w/'keywords.json').write_text(r.wire(report),encoding='utf8');report=c.audit(r.Path(t.name),r.previous(r.Path(t.name)));(w/'comparison-review.json').write_text(r.wire(report),encoding='utf8');t.cleanup();print('PASS prior review')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 prev25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_stages as s,test_field_routes as f;s.OUT=f.OUT=s.ROOT/'output/build-rem-0.23/stages';s.main();f.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 previous25' }

python -X utf8 tests/rem_release.py test_launch_board
if ($LASTEXITCODE -ne 0) { throw '시험 중단 board25' }

python -X utf8 tests/rem_release.py test_launch_clarify
if ($LASTEXITCODE -ne 0) { throw '시험 중단 clarify25' }

python -X utf8 tests/rem_release.py test_launch_focus
if ($LASTEXITCODE -ne 0) { throw '시험 중단 focus25' }

python -X utf8 tests/rem_release.py review_board_replay
if ($LASTEXITCODE -ne 0) { throw '시험 중단 replay25' }

python -X utf8 tests/rem_release.py review_clarify
if ($LASTEXITCODE -ne 0) { throw '시험 중단 sim25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_members as m;m.OUT=m.ROOT/'output/build-rem-0.23/members';m.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 member25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_space as s, test_space_publication as p;s.OUT=p.OUT=s.ROOT/'output/build-rem-0.23/space';s.main();t=s.tempfile.TemporaryDirectory(dir=s.ROOT/'tmp');w=s.Path(t.name);data=dict(toolSha256={n:s.digest(s.STAGE/n) for n in s.FILES},scope=p.scopes(w),races=p.competing(w));(s.OUT/'publication.json').write_text(s.json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8');print('PASS',data['races']);t.cleanup()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 space25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_audit as a,test_effect_sites as e,test_task_audit_clients as v;from pathlib import Path;a.FRESH=e.FRESH=v.FRESH=a.ROOT/'build/omnis-rem-seed.exe';a.STRESS=e.STRESS=a.ROOT/'build/omnis-rem-stress.exe';a.OUT=e.OUT=v.OUT=a.ROOT/'output/build-rem-0.23/audit';a.main();e.main();v.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 prior25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_fills as f, test_fill_states as s;f.OUT=s.OUT=f.ROOT/'output/build-rem-0.23/fills';f.main();s.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 fills25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_paths as p, test_round_paths as r;p.OUT=r.OUT=p.ROOT/'output/build-rem-0.23/paths';p.main();data=r.audit(True);(p.OUT/'rounds.json').write_text(p.json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8');print('PASS rounds')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 paths25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_cases as c;c.OUT=c.ROOT/'output/build-rem-0.23/cases';c.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 cases25' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_duty as d,test_duty_clients as c;d.FRESH=c.FRESH=d.ROOT/'build/omnis-rem-seed.exe';d.STRESS=d.ROOT/'build/omnis-rem-stress.exe';d.OUT=c.OUT=d.ROOT/'output/build-rem-0.23';d.main();c.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 duty25' }

foreach ($test in 'tasks','task_scopes','cleanups','effects','modules','channels','channel_records') { python -X utf8 "tests/test_$test.py" ./build/omnis-rem-seed.exe; if ($LASTEXITCODE -ne 0) { throw "시험 오류 $test" } }
if ($LASTEXITCODE -ne 0) { throw '시험 중단 tasks25' }

python -X utf8 tests/test_wait_sites.py ./build/omnis-rem-seed.exe --out output/build-rem-0.23/legacy-waits; if ($LASTEXITCODE -ne 0) { throw '대기 기록 실패' }; python -X utf8 tests/test_task_fuel.py ./build/omnis-rem-seed.exe --previous
if ($LASTEXITCODE -ne 0) { throw '시험 중단 extra25' }

python -X utf8 tests/rem_release.py test_build_shifts
if ($LASTEXITCODE -ne 0) { throw '시험 중단 shift25' }

python -X utf8 tests/rem_release.py test_shift_contract
if ($LASTEXITCODE -ne 0) { throw '시험 중단 vec25' }

python -X utf8 tests/rem_release.py test_shift_contract prior
if ($LASTEXITCODE -ne 0) { throw '시험 중단 legacy25' }

python -X utf8 tests/rem_release.py test_shift_flow
if ($LASTEXITCODE -ne 0) { throw '시험 중단 arith25' }

python -X utf8 tests/rem_release.py test_build_logic
if ($LASTEXITCODE -ne 0) { throw '시험 중단 logic25' }

python -X utf8 tests/rem_release.py test_build_demand
if ($LASTEXITCODE -ne 0) { throw '시험 중단 reread25' }

python -X utf8 tests/rem_release.py test_truth_demand
if ($LASTEXITCODE -ne 0) { throw '시험 중단 demand25' }

python -X utf8 -c "import sys,runpy;sys.path.insert(0,'tests');import test_file_chunks as f;f.PROBE=f.ROOT/'build/omnis-rem-probe.exe';import test_chunk_budget as b;import json,tempfile; out=f.ROOT/'output/build-rem-0.23';exe=f.ROOT/'build/omnis-rem-seed.exe';t=tempfile.TemporaryDirectory(dir=f.ROOT/'tmp');p=f.Path(t.name);a=f.run(exe,p,None);(out/'chunk-files.json').write_text(json.dumps(a,ensure_ascii=False,indent=2),encoding='utf8');t.cleanup();t=tempfile.TemporaryDirectory(dir=f.ROOT/'tmp');p=f.Path(t.name);c=b.suite(exe,p,None,True);(out/'chunk-budget.json').write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf8');t.cleanup();print('PASS',len(c['cases']),c['large']['fileBytes'])"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 chunks25' }

python -X utf8 tests/test_rv64.py ./build/omnis-rem-seed.exe
if ($LASTEXITCODE -ne 0) { throw '시험 중단 rv6425' }

python -X utf8 tests/test_fixed.py ./build/omnis-rem-seed.exe
if ($LASTEXITCODE -ne 0) { throw '시험 중단 fixed25' }

python -X utf8 tests/test_bits.py ./build/omnis-rem-seed.exe
if ($LASTEXITCODE -ne 0) { throw '시험 중단 bits25' }

python -X utf8 tests/test_fixed_arrays.py ./build/omnis-rem-seed.exe --report build/omnis-rem-seed-fixed_arrays.json
if ($LASTEXITCODE -ne 0) { throw '시험 중단 fixed_arrays25' }

python -X utf8 tests/test_build_rem.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 rem25' }

python -X utf8 tests/test_launch_slot.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 slots25' }

python -X utf8 tests/rem_release.py cost
if ($LASTEXITCODE -ne 0) { throw '시험 중단 cost25' }

python -X utf8 tests/review_launch_slot.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 slotcost25' }

python -X utf8 tests/replay_rem_history.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 hist25' }

python -X utf8 tests/package_build_rem.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 pkg25' }

python -X utf8 tmp/pdfs/review_build_rem.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 pdf25' }

python -X utf8 tests/verify_build_rem.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 verify25' }
