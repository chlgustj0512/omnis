#Requires -Version 7.5
[CmdletBinding()]
param(
    [string]$QemuPath,
    [string]$ZigPath=(Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'),
    [string]$Destination=(Join-Path $PSScriptRoot 'build/first'),
    [ValidateSet(1,2)][int]$ReaderWorkers=1
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false
$zig=(Get-Item -LiteralPath $ZigPath).FullName
$dest=[IO.Path]::GetFullPath($Destination,$PWD.Path)
if (Test-Path -LiteralPath $dest) { throw 'E_DESTINATION 새 빌드 폴더 이름을 지정하세요.' }
if ((Get-FileHash -LiteralPath $zig).Hash -cne 'F54B14F02A4D7D8AC62A94A0663486EB166BBA3745D85B466238C1B93E723D46') {
    throw 'E_ZIG Windows x64용 Zig 0.17.0 실행 파일 지문이 다릅니다.'
}
$version=& $zig version
if ($LASTEXITCODE -or $version -cne '0.17.0') { throw 'E_ZIG_VERSION' }
Push-Location -LiteralPath $PSScriptRoot
try {
    $elapsed=[Diagnostics.Stopwatch]::StartNew()
    python -B -X utf8 -c 'import sys; assert sys.version_info >= (3,11); print(sys.version)'
    if ($LASTEXITCODE) { throw 'E_PYTHON Python 3.11 이상이 필요합니다.' }
    & ./build-sources.ps1 -Destination $dest -ZigPath $zig -RegionFaultTests
    $meta=Get-Content -Raw -LiteralPath (Join-Path $dest 'rebuild.json') | ConvertFrom-Json
    $stages=foreach ($file in 'first/omnis.exe','second/omnis.exe','omnis.exe') {
        (Get-FileHash -LiteralPath (Join-Path $dest $file)).Hash
    }
    if ($meta.compiler.Count -ne 2 -or $meta.compiler[0] -ne $stages[0] -or $meta.compiler[1] -ne $stages[1] -or
        $stages[0] -cne $stages[1] -or $stages[0] -cne $stages[2]) { throw 'E_GENERATION' }
    python -B -X utf8 -u tests/check_build_inputs.py $dest --zig $zig
    if ($LASTEXITCODE) { throw 'E_BUILD_INPUTS' }
    python -B -X utf8 -u tests/test_bootstrap_views.py
    if ($LASTEXITCODE) { throw 'E_BOOTSTRAP_POLICY' }
    python -B -X utf8 -u tests/probe_bootstrap_views.py $dest --zig $zig --baseline docs/implementation/SEED-INPUTS-CHECK.json
    if ($LASTEXITCODE) { throw 'E_BOOTSTRAP_VIEWS' }
    $runner=Join-Path $dest 'omnis.exe'
    Write-Output "두 세대 및 실행기 SHA-256  $($stages[0])"
    $virtArgs=@()
    if ($QemuPath) { $virtArgs=@('--qemu',(Get-Item -LiteralPath $QemuPath).FullName) }
    Write-Output "실행기 준비와 입력 확인 경과 $($elapsed.Elapsed)"
    python -B -X utf8 -u tests/check_file_reads.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe')
    if ($LASTEXITCODE) { throw 'E_FILE_READ_BOUNDARY' }
    python -B -X utf8 -u tests/check_output_budget.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_OUTPUT_BUDGET' }
    python -B -X utf8 -u tests/check_call_storage.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_CALL_STORAGE_TEST' }
    python -B -X utf8 -u tests/check_reorder.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_REORDER' }
    Write-Output "출력·호출·재배치 확인까지 경과 $($elapsed.Elapsed)"
    python -B -X utf8 -u tests/check_instruction_table.py --exe $runner --base (Join-Path $dest 'base') --zig $zig
    if ($LASTEXITCODE) { throw 'E_INSTRUCTION_TABLE' }
    python -B -X utf8 -u tests/check_checkout.py $runner
    if ($LASTEXITCODE) { throw 'E_CHECKOUT' }
    python -B -X utf8 -u tests/check_settlement.py $runner
    if ($LASTEXITCODE) { throw 'E_SETTLEMENT' }
    python -B -X utf8 -u tests/check_linked_sources.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_LINKED_SOURCES' }
    python -B -X utf8 -u tests/check_source_keys.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe')
    if ($LASTEXITCODE) { throw 'E_SOURCE_KEYS' }
    Write-Output "여러 원문과 앱별 판본 확인까지 경과 $($elapsed.Elapsed)"
    python -B -X utf8 -u tests/check_app_refactor.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_APP_REFACTOR' }
    python -B -X utf8 -u tests/check_app_consumers.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_APP_CONSUMERS' }
    Write-Output "여러 원문 구조 편집 확인까지 경과 $($elapsed.Elapsed)"
    python -B -X utf8 -u tests/check_app_explore.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_APP_EXPLORE' }
    Write-Output "여러 원문 조회와 변경 확인까지 경과 $($elapsed.Elapsed)"
    python -B -X utf8 -u tests/check_app_inputs.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_APP_INPUTS' }
    Write-Output "여러 원문 입력 변경 확인까지 경과 $($elapsed.Elapsed)"
    python -B -X utf8 -u tests/check_app_tasks.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_APP_TASKS' }
    Write-Output "여러 원문 작업 인계 확인까지 경과 $($elapsed.Elapsed)"
    python -B -X utf8 -u tests/check_app_readers.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_APP_READERS' }
    Write-Output "여러 원문 읽기표 수명 확인까지 경과 $($elapsed.Elapsed)"
    python -B -X utf8 -u tests/check_stream_bytes.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_STREAM_BYTES' }
    python -B -X utf8 -u tests/check_wav_channels.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_WAV_CHANNELS' }
    python -B -X utf8 -u tests/check_integer_output.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_INTEGER_OUTPUT' }
    python -B -X utf8 -u tests/check_aligned_streams.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_ALIGNED_STREAMS' }
    Write-Output "바이트 사본과 소리·지형 확인까지 경과 $($elapsed.Elapsed)"
    $storage=Join-Path $dest 'store'
    & ./build-storage.ps1 -ZigPath $zig -Runner $runner -Destination $storage -FaultTests
    $reference=Get-Content -Raw -LiteralPath ./docs/implementation/STORAGE-CHECK.json | ConvertFrom-Json
    foreach ($name in 'omnis-store.exe','omnis-store-test.exe','이체.obc','저장장부.obc') {
        if ((Get-FileHash -LiteralPath (Join-Path $storage $name)).Hash -ne $reference.binaries.$name) {
            throw "E_STORAGE_BINARY $name 빌드 결과가 검증 기록과 다릅니다."
        }
    }
    python -B -X utf8 -u tests/check_storage.py --exe $runner --bin $storage
    if ($LASTEXITCODE) { throw 'E_STORAGE_TEST' }
    $records=Join-Path $dest 'records'
    $null=New-Item -ItemType Directory -Path $records
    python -B -X utf8 -u tests/check_migration.py --exe $runner --bin $storage --record (Join-Path $records 'MIGRATIONS-CHECK.json')
    if ($LASTEXITCODE) { throw 'E_MIGRATION_TEST' }
    python -B -X utf8 -u tests/check_refactor.py --exe $runner --record (Join-Path $records 'REFACTOR-CHECK.json')
    if ($LASTEXITCODE) { throw 'E_REFACTOR_TEST' }
    python -B -X utf8 -u tests/check_fold_refactor.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_FOLD_REFACTOR_TEST' }
    python -B -X utf8 -u tests/check_stream_refactor.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_STREAM_REFACTOR_TEST' }
    python -B -X utf8 -u tests/check_share.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_SHARE' }
    python -B -X utf8 -u tests/check_rows_refactor.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_ROWS_REFACTOR_TEST' }
    python -B -X utf8 -u tests/check_task_refactor.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_TASK_REFACTOR_TEST' }
    python -B -X utf8 -u tests/check_task_file_refactor.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe')
    if ($LASTEXITCODE) { throw 'E_TASK_FILE_REFACTOR_TEST' }
    python -B -X utf8 -u tests/check_task_limits.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_TASK_LIMIT_TEST' }
    python -B -X utf8 -u tests/check_consumers.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_CONSUMER_TEST' }
    python -B -X utf8 -u tests/check_workspace.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_WORKSPACE_TEST' }
    python -B -X utf8 -u tests/check_keep_app.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_KEEP_APP_TEST' }
    python -B -X utf8 -u tests/check_fields.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_FIELDS_TEST' }
    python -B -X utf8 -u tests/check_signature.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_SIGNATURE_TEST' }
    python -B -X utf8 -u tests/check_inline.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_INLINE_TEST' }
    python -B -X utf8 -u tests/check_value_types.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_VALUE_TYPE_TEST' }
    python -B -X utf8 -u tests/check_usage.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_USAGE_TEST' }
    python -B -X utf8 -u tests/check_unbox_inputs.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_INPUT_STORAGE_TEST' }
    python -B -X utf8 -u tests/check_fold_inputs.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_FOLD_INPUT_STORAGE_TEST' }
    python -B -X utf8 -u tests/check_memory_budget.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_MEMORY_BUDGET_TEST' }
    python -B -X utf8 -u tests/check_regions.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe')
    if ($LASTEXITCODE) { throw 'E_REGION_TEST' }
    python -B -X utf8 -u tests/check_paced_regions.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe')
    if ($LASTEXITCODE) { throw 'E_PACED_REGIONS' }
    python -B -X utf8 -u tests/check_cooperation.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe')
    if ($LASTEXITCODE) { throw 'E_COOPERATION' }
    python -B -X utf8 -u tests/check_outputs.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe')
    if ($LASTEXITCODE) { throw 'E_OUTPUT_TEST' }
    python -B -X utf8 -u tests/check_block.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_BLOCK_TEST' }
    python -B -X utf8 -u tests/check_explore.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_EXPLORE_TEST' }
    python -B -X utf8 -u tests/audit_flow.py --report docs/implementation/REFACTOR-FLOW-RESULTS.json --replay docs/implementation/REFACTOR-FLOW-REPLAY.json --exe $runner
    if ($LASTEXITCODE) { throw 'E_FLOW_AUDIT' }
    python -B -X utf8 -u tests/check_bound_refactor.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_BOUND_PREVIEW' }
    python -B -X utf8 -u tests/audit_bound_refactor.py --report docs/implementation/REFACTOR-BOUND-RESULTS.json --replay docs/implementation/REFACTOR-BOUND-REPLAY.json --exe $runner
    if ($LASTEXITCODE) { throw 'E_BOUND_AUDIT' }
    python -B -X utf8 -u tests/check_refactor_intent.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_REFACTOR_INTENT' }
    python -B -X utf8 -u tests/trial_refactor_intent.py --report docs/implementation/REFACTOR-INTENT-RESULTS.json --replay docs/implementation/REFACTOR-INTENT-REPLAY.json --exe $runner
    if ($LASTEXITCODE) { throw 'E_REFACTOR_INTENT_AUDIT' }
    python -B -X utf8 -u tests/check_value_sources.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_VALUE_SOURCES' }
    python -B -X utf8 -u tests/trial_refactor_sources.py --report docs/implementation/REFACTOR-SOURCES-RESULTS.json --replay docs/implementation/REFACTOR-SOURCES-REPLAY.json --exe $runner
    if ($LASTEXITCODE) { throw 'E_VALUE_SOURCES_AUDIT' }
    python -B -X utf8 -u tests/check_edit_costs.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_EDIT_COSTS' }
    python -B -X utf8 -u tests/check_refactor_guide.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_GUIDE_TEST' }
    $replicas=Join-Path $dest 'replica'
    & ./build-replica.ps1 -ZigPath $zig -Runner $runner -Destination $replicas -FaultTests
    python -B -X utf8 -u tests/check_replica.py --exe $runner --bin $replicas --record (Join-Path $records 'REPLICATION-CHECK.json')
    if ($LASTEXITCODE) { throw 'E_REPLICA_TEST' }
    python -B -X utf8 -u tests/test_build_records.py
    if ($LASTEXITCODE) { throw 'E_RECORD_TEST' }
    python -B -X utf8 -u tests/check_build_records.py $records --exe $runner
    if ($LASTEXITCODE) { throw 'E_BUILD_RECORDS' }
    python -B -X utf8 -u tests/test_reader_review.py $runner --standalone
    if ($LASTEXITCODE) { throw 'E_READER_REVIEW' }
    python -B -X utf8 -u tests/test_reader_records.py $runner --standalone
    if ($LASTEXITCODE) { throw 'E_READER_RECORDS' }
    python -B -X utf8 -u tests/check_reader_lifetime.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_READER_LIFETIME' }
    python -B -X utf8 -u tests/check_reader_scopes.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_READER_SCOPES' }
    python -B -X utf8 -u tests/check_list_access.py --exe $runner --base (Join-Path $dest 'base')
    if ($LASTEXITCODE) { throw 'E_LIST_ACCESS' }
    python -B -X utf8 -u tests/check_portable_inputs.py --exe $runner --base (Join-Path $dest 'base')
    if ($LASTEXITCODE) { throw 'E_PORTABLE_INPUTS' }
    python -B -X utf8 -u tests/check_address_inputs.py --exe $runner --builder (Join-Path $dest 'base/omnis.exe')
    if ($LASTEXITCODE) { throw 'E_ADDRESS_INPUTS' }
    python -B -X utf8 -u tests/check_board_inputs.py $runner --bootstrap (Join-Path $dest 'base/omnis.exe')
    if ($LASTEXITCODE) { throw 'E_BOARD_INPUTS' }
    python -B -X utf8 -u tests/check_circuit_inputs.py $runner (Join-Path $dest 'base/omnis.exe')
    if ($LASTEXITCODE) { throw 'E_CIRCUIT_INPUTS' }
    python -B -X utf8 -u tests/check_rv_inputs.py $runner (Join-Path $dest 'base/omnis.exe')
    if ($LASTEXITCODE) { throw 'E_RV_INPUTS' }
    python -B -X utf8 -u tests/check_reader_stops.py --exe $runner --base (Join-Path $dest 'base')
    if ($LASTEXITCODE) { throw 'E_READER_STOPS' }
    python -B -X utf8 -u tests/check_reader_overlap.py --exe $runner --base (Join-Path $dest 'base')
    if ($LASTEXITCODE) { throw 'E_READER_OVERLAP' }
    python -B -X utf8 -u tests/check_reader_carry.py --exe $runner --base (Join-Path $dest 'base')
    if ($LASTEXITCODE) { throw 'E_READER_CARRY' }
    python -B -X utf8 -u tests/check_reader_arguments.py --exe $runner --base (Join-Path $dest 'base')
    if ($LASTEXITCODE) { throw 'E_READER_ARGUMENTS' }
    python -B -X utf8 -u tests/check_reader_choices.py --exe $runner --base (Join-Path $dest 'base') --workers $ReaderWorkers
    if ($LASTEXITCODE) { throw 'E_READER_CHOICES' }
    python -B -X utf8 -u tests/check_reader_decisions.py --exe $runner --base (Join-Path $dest 'base') @virtArgs
    if ($LASTEXITCODE) { throw 'E_READER_DECISIONS' }
    python -B -X utf8 -u tests/check_reader_handoff.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_READER_HANDOFF' }
    python -B -X utf8 -u tests/check_binary_stream.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_BINARY_STREAM' }
    python -B -X utf8 -u tests/check_pacing.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_PACING_TEST' }
    python -B -X utf8 -u tests/check_execution_cost.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_EXECUTION_COST' }
    python -B -X utf8 -u tests/check_linked_units.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_LINKED_UNIT_REUSE' }
    python -B -X utf8 -u tests/check_document_scale.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_DOCUMENT_SCALE' }
    python -B -X utf8 -u tests/check_function_scale.py --exe $runner --plan (Join-Path $dest "base/first/relocation.obc") @virtArgs
    if ($LASTEXITCODE) { throw 'E_FUNCTION_SCALE' }
    python -B -X utf8 -u tests/check_local_scale.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_LOCAL_SCALE' }
    python -B -X utf8 -u tests/check_result_owners.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_RESULT_OWNERS' }
    python -B -X utf8 -u tests/check_preparation.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_PREPARATION' }
    python -B -X utf8 -u tests/check_flow_storage.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_FLOW_STORAGE' }
    python -B -X utf8 -u tests/check_linked_inputs.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_LINKED_INPUTS' }
    python -B -X utf8 -u tests/check_entry_contract.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_ENTRY_CONTRACT' }
    python -B -X utf8 -u tests/check_driver_inputs.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_DRIVER_INPUTS' }
    python -B -X utf8 -u tests/check_target.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_CHECK_TARGET' }
    python -B -X utf8 -u tests/check_fault_sites.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_FAULT_SITES' }
    python -B -X utf8 -u tests/check_call_values.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_CALL_VALUES' }
    python -B -X utf8 -u tests/check_truth_paths.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_TRUTH_PATHS' }
    python -B -X utf8 -u tests/check_fixed_paths.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_FIXED_PATHS' }
    python -B -X utf8 -u tests/check_seek_share.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe') @virtArgs
    if ($LASTEXITCODE) { throw 'E_SEEK_SHARE' }
    python -B -X utf8 -u tests/check_byte_cases.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_BYTE_CASES' }
    python -B -X utf8 -u tests/check_contract_sites.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_CONTRACT_SITES' }
    python -B -X utf8 -u tests/check_upgrade_contracts.py --exe $runner --seed (Join-Path $dest 'base/seed.exe')
    if ($LASTEXITCODE) { throw 'E_UPGRADE_CONTRACTS' }
    python -B -X utf8 -u tests/check_input_key.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe') @virtArgs
    if ($LASTEXITCODE) { throw 'E_INPUT_KEY' }
    python -B -X utf8 -u tests/check_common_semantics.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe') @virtArgs
    if ($LASTEXITCODE) { throw 'E_COMMON_SEMANTICS' }
    python -B -X utf8 -u tests/check_file_range.py --exe $runner --seed (Join-Path $dest 'base/seed.exe') --fault-exe (Join-Path $dest 'region-faults.exe') @virtArgs
    if ($LASTEXITCODE) { throw 'E_FILE_RANGE' }
    python -B -X utf8 -u tests/check_task_stream.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_TASK_STREAM' }
    python -B -X utf8 -u tests/check_chunk_refactor.py --exe $runner --fault-exe (Join-Path $dest 'region-faults.exe') --scale @virtArgs
    if ($LASTEXITCODE) { throw 'E_CHUNK_REFACTOR' }
    python -B -X utf8 -u tests/check_task_states.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_TASK_STATES' }
    python -B -X utf8 -u tests/check_task_inputs.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_TASK_INPUTS' }
    python -B -X utf8 -u tests/check_channel_choices.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_CHANNEL_CHOICES' }
    python -B -X utf8 -u tests/check_task_identity.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_TASK_IDENTITY' }
    python -B -X utf8 -u tests/check_type_context.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_TYPE_CONTEXT' }
    python -B -X utf8 -u tests/check_peer_types.py --exe $runner --seed (Join-Path $dest 'base/seed.exe') @virtArgs
    if ($LASTEXITCODE) { throw 'E_PEER_TYPES' }
    python -B -X utf8 -u tests/check_type_origins.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_TYPE_ORIGINS' }
    python -B -X utf8 -u tests/check_type_witnesses.py --exe $runner
    if ($LASTEXITCODE) { throw 'E_TYPE_WITNESSES' }
    python -B -X utf8 -u tests/check_step_budget.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_STEP_BUDGET' }
    python -B -X utf8 -u tests/check_state_identity.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_STATE_IDENTITY' }
    python -B -X utf8 -u tests/check_virt.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_TEST' }
    python -B -X utf8 -u tests/check_task_turns.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_TASK_TURNS' }
    python -B -X utf8 -u tests/check_virt_tasks.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_TASK_TEST' }
    python -B -X utf8 -u tests/check_virt_channels.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_CHANNEL_TEST' }
    python -B -X utf8 -u tests/check_virt_input.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_INPUT_TEST' }
    python -B -X utf8 -u tests/check_virt_output.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_OUTPUT_TEST' }
    python -B -X utf8 -u tests/check_virt_records.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_RECORD_TEST' }
    python -B -X utf8 -u tests/check_virt_wide.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_WIDE_TEST' }
    python -B -X utf8 -u tests/check_virt_file.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_FILE_TEST' }
    python -B -X utf8 -u tests/check_virt_disk.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_DISK_TEST' }
    python -B -X utf8 -u tests/check_virt_lists.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_LIST_TEST' }
    python -B -X utf8 -u tests/check_virt_latency.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_LATENCY_TEST' }
    python -B -X utf8 -u tests/check_virt_scan.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_SCAN_TEST' }
    python -B -X utf8 -u tests/check_virt_reserve.py --exe $runner @virtArgs
    if ($LASTEXITCODE) { throw 'E_VIRT_RESERVE_TEST' }
    Write-Output '기본 검사와 파일 정산, 저장 복구, 구조 이전, 구조 변경, 연결 앱, 작업 폴더, 입력 선택, 매개변수 변경, 함수 합치기, 값 자료형 변경, 문장 분리, 구간 탐색, 분리 제안, 요청 대조, 계산 출처, 선택형 함수 분리, 복제 검사를 통과했습니다. 저장한 편집 선택을 다시 실행했습니다. 새 모델 호출과 비공개 대화 재생은 포함하지 않습니다.'
} finally {
    Write-Output "전체 검사 종료까지 경과 $($elapsed.Elapsed)"
    Pop-Location
}
