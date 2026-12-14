#Requires -Version 7.0
# Rerun from the repository after build.ps1 -BootstrapBuild. Keep the
# historical seed and prior release archives in place as independent controls.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/global'; $env:ZIG_LOCAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/local'; & ./.tools/zig-x86_64-windows-0.17.0/zig.exe cc -target x86_64-windows-gnu -mcpu=x86_64 -std=c11 -Wall -Wextra -Werror -pedantic -O2 -g src/seed/main.c src/seed/number.c -municode -lnormaliz -lbcrypt -o build/omnis-records-seed.exe; if ($LASTEXITCODE -eq 0) { ./build/omnis-records-seed.exe --version } else { exit $LASTEXITCODE }
if ($LASTEXITCODE -ne 0) { throw '시험 중단 sb13' }

python -X utf8 tests/test_build_record_results.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 record13' }

$ErrorActionPreference='Stop'; foreach ($suite in 'self','corpus','errors','reviews','examples','native','links','time') { python -X utf8 tests/test_standalone_build.py $suite --out output/build-records-0.23/regression; if ($LASTEXITCODE -ne 0) { throw "검사 실패 $suite" } }; python -X utf8 tests/test_build_annotations.py --out output/build-records-0.23/annotations; if ($LASTEXITCODE -ne 0) { throw "계산식 대조 실패" }; python -X utf8 tests/test_operator_referrers.py --out output/build-records-0.23/referrers
if ($LASTEXITCODE -ne 0) { throw '시험 중단 suite13' }

$ErrorActionPreference='Stop'; foreach ($suite in 'types','layout','words','fields') { python -X utf8 "tests/test_build_$suite.py" --out "output/build-records-0.23/$suite"; if ($LASTEXITCODE -ne 0) { throw "검사 실패 $suite" } }; python -X utf8 tests/test_input_types.py --out output/build-records-0.23
if ($LASTEXITCODE -ne 0) { throw '시험 중단 more13' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_results as r,test_write_history as h;r.OUT=h.OUT=r.ROOT/'output/build-records-0.23/results';r.main();h.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 reg13' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_names as n, test_read_contracts as c;n.OUT=c.OUT=n.ROOT/'output/build-records-0.23/names';n.main();c.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 older13' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_members as m;m.OUT=m.ROOT/'output/build-records-0.23/members';m.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 member13' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_space as s, test_space_publication as p;s.OUT=p.OUT=s.ROOT/'output/build-records-0.23/space';s.main();t=s.tempfile.TemporaryDirectory(dir=s.ROOT/'tmp');w=s.Path(t.name);data=dict(toolSha256={n:s.digest(s.STAGE/n) for n in s.FILES},scope=p.scopes(w),races=p.competing(w));(s.OUT/'publication.json').write_text(s.json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8');print('PASS',data['races']);t.cleanup()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 space13' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_collections as c,test_write_uses as u;c.OUT=u.OUT=c.ROOT/'output/build-records-0.23/collections';c.main();u.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 collect13' }

python -X utf8 tests/test_expression_buckets.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 keyword13' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_fills as f, test_fill_states as s;f.OUT=s.OUT=f.ROOT/'output/build-records-0.23/fills';f.main();s.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 fills13' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_paths as p, test_round_paths as r;p.OUT=r.OUT=p.ROOT/'output/build-records-0.23/paths';p.main();data=r.audit(True);(p.OUT/'rounds.json').write_text(p.json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8');print('PASS rounds')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 paths13' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_build_cases as c;c.OUT=c.ROOT/'output/build-records-0.23/cases';c.main()"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 cases13' }

python -X utf8 tests/test_copy_uses.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 copy13' }

python -X utf8 tests/test_build_impact.py --out output/build-records-0.23/impact
if ($LASTEXITCODE -ne 0) { throw '시험 중단 impact13' }

python -X utf8 tests/test_standalone_build.py hardware --out output/build-records-0.23/regression
if ($LASTEXITCODE -ne 0) { throw '시험 중단 hw13' }

python -X utf8 -c "import sys;sys.path.insert(0,'tests');import test_history_client as h,test_use_client as u;from test_build_record_results import OUT,wire,previous,ROOT;import tempfile,trial_use_choices as t;from pathlib import Path;d=tempfile.TemporaryDirectory(dir=ROOT/'tmp');t.STAGE=previous(Path(d.name)).parent; a=h.audit();print(a['counts']); (OUT/'results/replay.json').write_text(wire(a),encoding='utf8');b=u.audit();print(b['counts']); (OUT/'collections/replay.json').write_text(wire(b),encoding='utf8')"
if ($LASTEXITCODE -ne 0) { throw '시험 중단 again13' }

python -X utf8 tests/review_build_records.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 cost13' }

python -X utf8 tests/review_record_controls.py
if ($LASTEXITCODE -ne 0) { throw '시험 중단 ctrl13' }
python -X utf8 tests/test_result_review.py
if ($LASTEXITCODE -ne 0) { throw '비교 위치 검사 실패' }
python -X utf8 tests/package_build_records.py
if ($LASTEXITCODE -ne 0) { throw '압축 파일 검사 실패' }
python -X utf8 tmp/pdfs/review_build_records.py
if ($LASTEXITCODE -ne 0) { throw '지도 생성 실패' }
python -X utf8 tests/verify_build_records.py
if ($LASTEXITCODE -ne 0) { throw '배포본 검증 실패' }
