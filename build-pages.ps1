#requires -Version 7.0
[CmdletBinding()]
param(
    [string]$Destination,
    [string]$ZigPath = (Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe')
)
# No previous Omnis executable, archived build tree or Python package is used.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = $PSScriptRoot
if (!$Destination) { $Destination = Join-Path $root ('build/pages/' + [guid]::NewGuid().ToString('N')) }
$dest = [IO.Path]::GetFullPath($Destination,$PWD.Path)
$zig = (Get-Item -LiteralPath $ZigPath -ErrorAction Stop).FullName
if (Test-Path -LiteralPath $dest) { throw 'E_BUILD_EXISTS 새 출력 폴더가 필요합니다.' }
$null = New-Item -ItemType Directory -Path $dest
$source = Join-Path $root 'src'
$target = Join-Path $source 'targets/current'
$portable = Join-Path $source 'bootstrap/portable'
$bootstrap = Join-Path $source 'bootstrap'
$compilerFlags = @('-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2','-g0')
$utf8 = [Text.UTF8Encoding]::new($false)
$pages=Join-Path $source 'pages'
$dense=Join-Path $source 'dense'
$rom=Join-Path $source 'rom'
$states=Join-Path $source 'states'
$assembly=Join-Path $source 'assembly'
$inputs=@('seed/main.c','seed/circuit.inc','bootstrap/lower/statement_words.inc','seed/imports.inc','bootstrap/lower/standalone.inc','bootstrap/portable/wiring_seed.h','bootstrap/portable/board.inc','bootstrap/lower/expr_link.c','bootstrap/portable/board.c','targets/current/compiler.c')
$outputs=@('gates_front.inc','gates_net.inc','readback_words.inc','readback_imports.inc','stage/bootstrap/lower/standalone.inc','stage/seed/main.c','stage/bootstrap/portable/board.inc','stage/bootstrap/lower/expr_link.c','stage/bootstrap/portable/board.c','compiler.c')
$denseInputs=@('prev/gates_front.inc','seed/main.c','seed/gc.inc','seed/core_execute.inc','seed/tasks.inc','seed/task_audit.inc','seed/task_responsibility.inc','seed/result_at.inc','bootstrap/portable/renew.inc','bootstrap/portable/project_items.inc','bootstrap/portable/probes.inc','bootstrap/portable/spans.inc','bootstrap/portable/contrast.inc','bootstrap/portable/wiring_generator.c','bootstrap/lower/generator_vm.c','bootstrap/lower/word_vm.inc','prev/address_vm.c','targets/arithmetic/arithmetic_vm.inc','targets/constants/constant_vm.inc','targets/current/conversion_vm.inc','targets/elf/header_vm.inc','targets/frames/frames_vm.inc','targets/profile/origin_vm.inc','targets/widths/width_vm.inc','targets/blocks/graph_vm.inc','states/state_vm.inc','rom/rom_vm.inc')
$denseOutputs=@('gates_front.inc','dense_main.c','gc.inc','core_execute.inc','dense_tasks.inc','dense_audit.inc','dense_responsibility.inc','result_at.inc','renew.inc','dense_project.inc','dense_probes.inc','spans.inc','contrast.inc','wiring_generator.c','dense_vm.c','word_vm.inc','address_vm.c','targets/arithmetic/arithmetic_vm.inc','targets/constants/constant_vm.inc','conversion_vm.inc','targets/elf/header_vm.inc','targets/frames/frames_vm.inc','targets/profile/origin_vm.inc','targets/widths/width_vm.inc','targets/blocks/graph_vm.inc','state_vm.inc','rom_vm.inc')
$pagesInputs=@('dense/dense_list.inc','prior20/gates_front.inc','prior20/dense_main.c','prior20/gc.inc','prior20/dense_vm.c','prior20/wiring_generator.c','prior20/word_vm.inc')
$pagesOutputs=@('flat_list.inc','gates_front.inc','dense_main.c','gc.inc','dense_vm.c','wiring_generator.c','word_vm.inc')
function New-OmnisView([string]$Tool,[string]$Work) {
    $view=Join-Path $Work 'view.obc'
    New-OmnisObject $Tool (Join-Path $assembly '호스트조립.omni') $view
    if ((Get-OmnisDigest $view) -cne '9b4e72bb9be6a10b09d41142f6a5b153d29f915c2bcbf631aab8bde738b19d0c') { throw 'E_VIEW_RULE' }
    Write-OmnisViews $Tool $Work $view '조립대상' $inputs $outputs 'views.json'
    $view=Join-Path $Work 'stateview.obc'
    $combined=Join-Path $Work '상태원문.omni'
    $request=@('fold-files',(Join-Path $Work 'join.obc'),'첫시작','첫누적','첫완료',
        '--read-file',(Join-Path $assembly '호스트조립.omni'),'--read-file',(Join-Path $states '상태조립.omni'),'--write-text',$combined)
    $receipt=(Invoke-OmnisStep $Tool $request) | ConvertFrom-Json
    if ($receipt.files -ne 2 -or $receipt.sha256 -cne (Get-OmnisDigest $combined)) { throw 'E_STATE_JOIN' }
    New-OmnisObject $Tool $combined $view
    if ((Get-OmnisDigest $view) -cne '2160bcf8fd2a562056dc443e9aa0bfb1fb416742cf593267585a526e41b7db3c') { throw 'E_STATE_RULE' }
    $files=@('address_vm.c','rv_fixed.inc','rv_board.inc','rv64.inc')
    $origins=@($files | ForEach-Object { "targets/current/$_" })
    Write-OmnisViews $Tool $Work $view '상태대상' $origins $files 'stateviews.json'
    $view=Join-Path $Work 'romview.obc'
    $combined=Join-Path $Work '읽기원문.omni'
    $request=@('fold-files',(Join-Path $Work 'join.obc'),'첫시작','첫누적','첫완료',
        '--read-file',(Join-Path $Work '상태원문.omni'),'--read-file',(Join-Path $rom '읽기조립.omni'),'--write-text',$combined)
    $receipt=(Invoke-OmnisStep $Tool $request) | ConvertFrom-Json
    if ($receipt.files -ne 2 -or $receipt.sha256 -cne (Get-OmnisDigest $combined)) { throw 'E_ROM_JOIN' }
    New-OmnisObject $Tool $combined $view
    if ((Get-OmnisDigest $view) -cne 'a1abb247d47ffbce8598dcc27030001ed1f58360c398e0bf184690f69f1314ff') { throw 'E_ROM_RULE' }
    $origins=@('base/address_vm.c','base/rv64.inc','base/stage/bootstrap/lower/expr_link.c','base/rv_board.inc','states/states.inc','states/state_read.inc','targets/profile/origins.inc')
    $files=@('address_vm.c','rv64.inc','stage/bootstrap/lower/expr_link.c','rv_board.inc','states.inc','state_read.inc','rom_origins.inc')
    Write-OmnisViews $Tool $Work $view '읽기대상' $origins $files 'romviews.json'
    $view=Join-Path $Work 'denseview.obc'
    $combined=Join-Path $Work '목록원문.omni'
    $request=@('fold-files',(Join-Path $Work 'join.obc'),'첫시작','첫누적','첫완료',
        '--read-file',(Join-Path $Work '읽기원문.omni'),'--read-file',(Join-Path $dense '목록조립.omni'),'--write-text',$combined)
    $receipt=(Invoke-OmnisStep $Tool $request) | ConvertFrom-Json
    if ($receipt.files -ne 2 -or $receipt.sha256 -cne (Get-OmnisDigest $combined)) { throw 'E_DENSE_JOIN' }
    New-OmnisObject $Tool $combined $view
    if ((Get-OmnisDigest $view) -cne 'c6aa0d5b4747c12d8d0dbf057ec5858b8ba3fc515fba1ccfd5140810a8189865') { throw 'E_DENSE_RULE' }
    Write-OmnisViews $Tool $Work $view '목록대상' $denseInputs $denseOutputs 'denseviews.json'
    $view=Join-Path $Work 'pageview.obc'
    $combined=Join-Path $Work '묶음원문.omni'
    $request=@('fold-files',(Join-Path $Work 'join.obc'),'첫시작','첫누적','첫완료',
        '--read-file',(Join-Path $Work '목록원문.omni'),'--read-file',(Join-Path $pages '묶음조립.omni'),'--write-text',$combined)
    $receipt=(Invoke-OmnisStep $Tool $request) | ConvertFrom-Json
    if ($receipt.files -ne 2 -or $receipt.sha256 -cne (Get-OmnisDigest $combined)) { throw 'E_PAGE_JOIN' }
    New-OmnisObject $Tool $combined $view
    if ((Get-OmnisDigest $view) -cne '5fe6138e121a5eb33e536d84644954eb7a9d8ee5e643863933e58aefbbf5ff00') { throw 'E_PAGE_RULE' }
    Write-OmnisViews $Tool $Work $view '묶음대상' $pagesInputs $pagesOutputs 'pageviews.json'
}
function Write-OmnisViews($Tool,$Work,$view,$entry,$inputs,$outputs,$report) {
    $rows=(Invoke-OmnisStep $Tool @('run',$view,$entry)) | ConvertFrom-Json -NoEnumerate
    if ($rows.Count -ne $outputs.Count) { throw 'E_VIEW_ORDER' }
    $records=for ($i=0; $i -lt $rows.Count; $i++) {
        $row=$rows[$i]
        if ($row.Count -ne 5 -or $row[1] -cne $inputs[$i] -or $row[2] -cne $outputs[$i]) { throw 'E_VIEW_PATH' }
        $src=Join-Path $source $inputs[$i]
        if ($inputs[$i].StartsWith('base/') -or $inputs[$i].StartsWith('prev/') -or $inputs[$i].StartsWith('prior20/')) { $src=Join-Path $Work $inputs[$i] }
        $relative=$outputs[$i]
        if ($entry -in @('조립대상','상태대상') -and $relative -in @('rv64.inc','rv_board.inc','address_vm.c','stage/bootstrap/lower/expr_link.c')) {
            $relative='base/'+$relative
        }
        if ($entry -notin @('목록대상','묶음대상') -and $relative -in @('gates_front.inc','address_vm.c')) {
            $relative='prev/'+$relative
        }
        if ($entry -ceq '목록대상' -and $relative -in $pagesOutputs) {
            $relative='prior20/'+$relative
        }
        $dst=Join-Path $Work $relative
        if ((Get-OmnisDigest $src) -cne $row[3]) { throw "E_VIEW_INPUT $src" }
        $null=[IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dst))
        $receipt=(Invoke-OmnisStep $Tool @('fold-files',$view,$row[0],'누적','완성','--read-file',$src,'--write-text',$dst)) | ConvertFrom-Json
        if ($receipt.files -ne 1 -or $receipt.bytesRead -ne (Get-Item -LiteralPath $src).Length -or
            $receipt.sha256 -cne $row[4] -or $receipt.sha256 -cne (Get-OmnisDigest $dst)) { throw "E_VIEW_RESULT $dst" }
        [ordered]@{source=$inputs[$i];output=$relative;inputHash=$row[3];receipt=$receipt}
    }
    [IO.File]::WriteAllText((Join-Path $Work $report),(ConvertTo-Json -InputObject $records -Depth 4),$utf8)
}
function New-OmnisManifest([string]$Tool,[string]$Work) {
    $check=Join-Path $Work 'doctor.obc'
    New-OmnisObject $Tool (Join-Path $rom '구성검사.omni') $check
    $seal=Get-OmnisDigest $check
    if ($seal -cne 'dd2fa831c5e55fd6adb32ddb8f77a6ee4d224fa06c683e7d7206efc4b4132f07') { throw 'E_COMPONENT_RULE' }
    $names='generator','contracts','profile','spans','quantities','contrast','logic','relocation','doctor'
    $entries='om_builtin_generator','om_builtin_contracts','om_builtin_profile','om_span_code','om_quantity_code','om_contrast_code','om_logic_code','om_address_data','om_doctor_data'
    $rows=(Invoke-OmnisStep $Tool @('run',$check,'구성목록')) | ConvertFrom-Json -NoEnumerate
    if ($rows.Count -ne 8) { throw 'E_COMPONENT_COUNT' }
    $rows+=,@('doctor.obc','구성검사','1462',$seal)
    $lines=for ($i=0; $i -lt $rows.Count; $i++) {
        $row=$rows[$i]
        $file=$names[$i]+'.obc'
        $path=Join-Path $Work $file
        if ($row.Count -ne 4 -or $row[0] -cne $file -or $row[1] -cnotmatch '^[가-힣]+\z' -or
            $row[2] -cne [string](Get-Item -LiteralPath $path).Length -or $row[3] -cne (Get-OmnisDigest $path)) {
            throw "E_COMPONENT_SOURCE $file"
        }
        '{L"'+$file+'","'+$file+'","'+$row[1]+'",'+$row[2]+',"'+$row[3]+'",'+$entries[$i]+'},'
    }
    [IO.File]::WriteAllText((Join-Path $Work 'component_ids.h'),($lines -join [char]10)+[char]10,$utf8)
}

function Get-OmnisDigest([string]$File) {
    (Get-FileHash -Algorithm SHA256 -LiteralPath $File).Hash.ToLowerInvariant()
}
function Invoke-OmnisStep([string]$Tool,[string[]]$Parameters) {
    $result = & $Tool @Parameters
    if ($LASTEXITCODE) { throw "E_BUILD $Tool $($Parameters[0]) ($LASTEXITCODE)" }
    $result
}
function New-OmnisObject([string]$Tool,[string]$File,[string]$Object) {
    $null = Invoke-OmnisStep $Tool @('build',$File,$Object)
    if (!(Test-Path -LiteralPath $Object -PathType Leaf)) { throw "E_OBJECT $Object" }
}
function Get-OmnisTable([string]$Tool,[string]$File,[string]$Name) {
    $raw = Invoke-OmnisStep $Tool @('run',$File,$Name)
    if ($raw -isnot [string] -or $raw -cnotmatch '^\[\[[-0-9, \[\]]+\]\]$') { throw "E_TABLE $Name" }
    $rows = ConvertFrom-Json -InputObject $raw -NoEnumerate
    $lengths = @()
    $entries = foreach ($row in $rows) {
        if ($row -isnot [Array] -or !$row.Count -or $row.Count -gt 33) { throw 'E_TABLE_ROW' }
        foreach ($item in $row) {
            if ($item -isnot [long] -or $item -gt 4095 -or $item -lt -1048576) { throw 'E_TABLE_VALUE' }
        }
        $lengths += $row.Count
        '{' + ($row -join ',') + '}'
    }
    @{sizes=($lengths -join ','); rows=$entries}
}
function New-OmnisHeaders([string]$Tool,[string]$Work) {
    # Freeze the board ABI independently of which executable generated the tables.
    $gateImage = Join-Path $Work 'rules.obc'
    $layoutImage = Join-Path $Work 'fields.obc'
    $g = Get-OmnisTable $Tool $gateImage '주함수'
    $r = Get-OmnisTable $Tool $layoutImage '주함수'
    $l = Get-OmnisTable $Tool $layoutImage '한도표'
    $nl = [string][char]10
    $gate = 'static const char gate_rules_sha[]="' + (Get-OmnisDigest $gateImage) + '";' + $nl
    $gate += 'static const unsigned char gate_widths[]={' + $g.sizes + '};' + $nl
    $gate += 'static const unsigned char gate_words[][28]={' + ($g.rows -join (','+$nl)) + '};' + $nl
    $layout = 'static const char rv_rules_sha[]="' + (Get-OmnisDigest $layoutImage) + '";' + $nl
    $layout += 'static const unsigned rv_length[]={' + $r.sizes + '};' + $nl
    $layout += 'static const unsigned rv_spec[][33]={' + ($r.rows -join ',') + '};' + $nl
    $layout += 'static const int rv_limits[][6]={' + ($l.rows -join ',') + '};' + $nl
    $gPath = Join-Path $Work 'gate_words.h'
    $rPath = Join-Path $Work 'generated_fields.h'
    [IO.File]::WriteAllText($gPath,$gate,$utf8)
    [IO.File]::WriteAllText($rPath,$layout,$utf8)
    if ((Get-OmnisDigest $gPath) -cne '790d5be19aa81ea852250d057387a87be499d9cb2942fd7fa6ef3d54376d9529' -or
        (Get-OmnisDigest $rPath) -cne 'e198e3e8d0fcb041f32938fc0ef5bb551c0dd88e9398c7b6c19a0069a4168696') {
        throw 'E_BOARD_TABLE 회로 또는 명령 배치 규약이 바뀌었습니다.'
    }
    $id = Get-OmnisDigest (Join-Path $Work 'relocation.obc')
    [IO.File]::WriteAllText((Join-Path $Work 'address_id.h'),'#define RV_ADDRESS_ID "'+$id+'"'+$nl,$utf8)
}
function Join-OmnisTarget([string]$Tool,[string]$Work) {
    $folder = Join-Path $source 'targets'
    $list = Join-Path $Work 'order.obc'
    $join = Join-Path $Work 'join.obc'
    New-OmnisObject $Tool (Join-Path $target '대상목록.omni') $list
    New-OmnisObject $Tool (Join-Path $bootstrap 'lower/첫조립.omni') $join
    $names = (Invoke-OmnisStep $Tool @('run',$list,'대상목록')) | ConvertFrom-Json -NoEnumerate
    if ($names -isnot [array] -or $names.Count -ne 10) { throw 'E_BOARD_ORDER' }
    $files = @('fold-files',$join,'첫시작','첫누적','첫완료')
    $seen = @{}
    foreach ($name in $names) {
        if ($name -isnot [string] -or $name -cnotmatch '^[a-z]+/[가-힣]+\.omni$' -or $seen.ContainsKey($name)) {
            throw 'E_BOARD_SOURCE'
        }
        $seen[$name] = $true
        $files += @('--read-file',(Join-Path $folder $name))
    }
    $combined = Join-Path $Work '전체주소.omni'
    $receipt = (Invoke-OmnisStep $Tool ($files + @('--read-file',(Join-Path $states '상태경로.omni'),'--read-file',(Join-Path $rom '글자배치.omni'),'--write-text',$combined))) | ConvertFrom-Json
    if ($receipt.files -ne ($names.Count+2) -or $receipt.sha256 -ne (Get-OmnisDigest $combined)) { throw 'E_BOARD_JOIN' }
    New-OmnisObject $Tool $combined (Join-Path $Work 'relocation.obc')
}
function New-OmnisGeneration([string]$Tool,[string]$Work,[bool]$First) {
    if ($First) {
        $null = New-Item -ItemType Directory -Path $Work
        & (Join-Path $bootstrap 'lower/prepare_stage.ps1') -Directory $Work -Seed $Tool
    } else {
        $receipt = (Invoke-OmnisStep $Tool @('rebuild',$bootstrap,$Work)) | ConvertFrom-Json
        if ($receipt.passes -ne 2) { throw 'E_REBUILD' }
        New-OmnisObject $Tool (Join-Path $bootstrap 'lower/실행규격.omni') (Join-Path $Work 'profile.obc')
    }
    foreach ($entry in 'quantities:tools/수량근거.omni','spans:bootstrap/원문구간.omni','contrast:bootstrap/구별입력.omni',
            'logic:bootstrap/wiring/회로출력.omni','rules:bootstrap/gates/회로규칙.omni','fields:targets/rv64/명령배치.omni') {
        $name,$origin = $entry.Split(':')
        New-OmnisObject $Tool (Join-Path $source $origin) (Join-Path $Work "$name.obc")
    }
    Join-OmnisTarget $Tool $Work
    New-OmnisHeaders $Tool $Work
    New-OmnisView $Tool $Work
    New-OmnisManifest $Tool $Work
    $object = Join-Path $Work 'embedded.o'
    $exe = Join-Path $Work 'omnis.exe'
    $null = Invoke-OmnisStep $zig (@('cc')+$compilerFlags+@('-std=c23',"--embed-dir=$Work","-I$source","-I$portable",'-c',(Join-Path $assembly 'data.c'),'-o',$object))
    $includes = @("-I$Work","-I$pages","-I$dense","-I$rom","-I$states","-I$assembly","-I$target","-I$portable","-I$source/seed","-I$bootstrap/lower","-I$source")
    $units = foreach ($part in 'checker','checker_number','generator_number') { Join-Path $portable "$part.c" }
    # The page host serves build and execution requests only. The standalone
    # seed and the current CLI retain the public reader review commands.
    $null = Invoke-OmnisStep $zig (@('cc')+$compilerFlags+@('-s','-std=c11')+$includes+@('-DOMNIS_PORTABLE=1','-DOMNIS_PAGES_HOST=1',
        (Join-Path $Work 'compiler.c'))+$units+@((Join-Path $Work 'address_vm.c'),(Join-Path $source 'seed/number.c'),
        $object,'-municode','-lnormaliz','-lbcrypt','-o',$exe))
    $meta = (Invoke-OmnisStep $exe @('builtins')) | ConvertFrom-Json
    foreach ($item in 'contracts.obc','generator.obc') {
        if ($meta.$item -ne (Get-OmnisDigest (Join-Path $Work $item))) { throw "E_EMBED $item" }
    }
    $summary=Invoke-OmnisStep $exe @('doctor','--json')
    $internal=$summary | ConvertFrom-Json
    $external=(Invoke-OmnisStep $exe @('doctor','--json','--dir',$Work)) | ConvertFrom-Json
    if (!$internal.ok -or !$external.ok -or $internal.engine -cne 'omnis' -or $external.engine -cne 'omnis' -or
        $external.mode -cne 'folder' -or $internal.mode -cne 'embedded' -or $internal.items.Count -ne 9 -or
        (ConvertTo-Json $internal.items) -cne (ConvertTo-Json $external.items)) { throw 'E_COMPONENT_VERIFY' }
    [IO.File]::WriteAllText((Join-Path $Work 'doctor.json'),$summary,$utf8)
    $sample = Join-Path $Work '호출.bin'
    $null = Invoke-OmnisStep $exe @('build',(Join-Path $source 'targets/frames/전달예제.omni'),$sample,'--rv64','순서')
    if ((Invoke-OmnisStep $exe @('run-rv64',$sample)) -cne '성공(7)') { throw 'E_BOARD_SMOKE' }
    $exe
}

$oldEncoding = [Console]::OutputEncoding
$oldGlobal = $env:ZIG_GLOBAL_CACHE_DIR
$oldLocal = $env:ZIG_LOCAL_CACHE_DIR
try {
    [Console]::OutputEncoding = $utf8
    $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $root '.tools/zig-cache/global'
    $env:ZIG_LOCAL_CACHE_DIR = Join-Path $root '.tools/zig-cache/local'
    $seedExe = Join-Path $dest 'seed.exe'
    $null = Invoke-OmnisStep $zig (@('cc')+$compilerFlags+@('-std=c11','-s',(Join-Path $source 'seed/main.c'),
        (Join-Path $source 'seed/number.c'),'-municode','-lnormaliz','-lbcrypt','-o',$seedExe))
    $first = Join-Path $dest 'first'
    $second = Join-Path $dest 'second'
    $pass1 = New-OmnisGeneration $seedExe $first $true
    $pass2 = New-OmnisGeneration $pass1 $second $false
    $verified = [ordered]@{}
    foreach ($file in 'generator.omni','contracts.omni','전체주소.omni','generator.obc','contracts.obc','profile.obc',
            'spans.obc','quantities.obc','contrast.obc','logic.obc','rules.obc','fields.obc','join.obc','order.obc',
            'relocation.obc','address_id.h','generated_fields.h','gate_words.h','호출.bin','omnis.exe',
            'prev/gates_front.inc','prev/address_vm.c','목록원문.omni','denseview.obc','denseviews.json',
            'dense_main.c','gc.inc','core_execute.inc','dense_tasks.inc','dense_audit.inc','dense_responsibility.inc','result_at.inc','renew.inc','dense_project.inc','dense_probes.inc','spans.inc','contrast.inc','wiring_generator.c','dense_vm.c','word_vm.inc','targets/arithmetic/arithmetic_vm.inc','targets/constants/constant_vm.inc','conversion_vm.inc','targets/elf/header_vm.inc','targets/frames/frames_vm.inc','targets/profile/origin_vm.inc','targets/widths/width_vm.inc','targets/blocks/graph_vm.inc','state_vm.inc','rom_vm.inc',
            '묶음원문.omni','pageview.obc','pageviews.json',
            'flat_list.inc','prior20/gates_front.inc','prior20/dense_main.c','prior20/gc.inc','prior20/dense_vm.c','prior20/wiring_generator.c','prior20/word_vm.inc',
            'base/address_vm.c','base/rv64.inc','base/rv_board.inc','base/stage/bootstrap/lower/expr_link.c',
            'states.inc','state_read.inc','rom_origins.inc','읽기원문.omni','romview.obc','romviews.json',
            '상태원문.omni','stateview.obc','stateviews.json','rv_fixed.inc','rv64.inc','rv_board.inc','address_vm.c',
            'view.obc','doctor.obc','doctor.json','views.json','component_ids.h',$outputs[0],$outputs[1],$outputs[2],$outputs[3],$outputs[4],$outputs[5],$outputs[6],$outputs[7],$outputs[8],$outputs[9]) {
        $hash = Get-OmnisDigest (Join-Path $first $file)
        if ($hash -cne (Get-OmnisDigest (Join-Path $second $file))) { throw "E_REPRODUCE $file" }
        $verified[$file]=$hash
    }
    $report = [ordered]@{format='omnis-source-build/1'; zig=(Invoke-OmnisStep $zig @('version'))
        seed=(Get-OmnisDigest $seedExe); generations=2; verified=$verified}
    $json = ConvertTo-Json -InputObject $report -Depth 4
    [IO.File]::WriteAllText((Join-Path $dest 'rebuild.json'),$json,$utf8)
    [IO.File]::Copy($pass2,(Join-Path $dest 'omnis.exe'),$false)
    $json
} finally {
    $env:ZIG_GLOBAL_CACHE_DIR = $oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR = $oldLocal
    [Console]::OutputEncoding = $oldEncoding
}
