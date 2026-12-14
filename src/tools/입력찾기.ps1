#Requires -Version 7.5
[CmdletBinding(PositionalBinding=$false)]
param(
    [Alias('Field')][string[]]$입력,
    [Alias('FunctionName')][string]$함수,
    [Alias('Left')][string]$왼쪽,
    [Alias('Right')][string]$오른쪽,
    [Alias('Count')][string]$개수='1',
    [Alias('CurrentInteger')][string]$현재정수,
    [Alias('BeforeInteger')][string]$이전정수,
    [Alias('CurrentText')][string]$현재글자,
    [Alias('BeforeText')][string]$이전글자,
    [Alias('CurrentBoolean')][string]$현재판정,
    [Alias('BeforeBoolean')][string]$이전판정,
    [Alias('BeforeFile')][string]$이전파일,
    [Alias('BeforeRevision')][string]$이전판본,
    [Alias('CurrentFile')][string]$현재파일,
    [Alias('CurrentRevision')][string]$현재판본,
    [Alias('Save')][switch]$저장
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$PSNativeCommandArgumentPassing='Standard'
$tool=Join-Path $PSScriptRoot 'omnis-build.exe'
$image=Join-Path $PSScriptRoot '조건찾기.obc'
if ((Get-FileHash -LiteralPath $image).Hash -cne '32E643F2B1153549F7308BD53AFB592CB1CA75AA512B57B890179FADCB667A94') {
    throw '조건을 찾는 프로그램이 이 배포본과 다릅니다.'
}
function Invoke-OmnisCommand {
    $message = & $tool @args
    if ($LASTEXITCODE -or @($message).Count -ne 1) { throw '옴니스 검사가 실패했습니다.' }
    return $message
}
function Format-CellValue([object[]]$Node) {
    switch -CaseSensitive ($Node[0]) {
        'integer' { return 'i:'+$Node[1] }
        'unary'   { return 'i:'+$Node[1]+$Node[2][1] }
        'text'    { return 's:'+$Node[1] }
        'boolean' { if ($Node[1]) { return 'b:true' }; return 'b:false' }
        default   { throw '비교할 수 없는 값입니다.' }
    }
}
function Format-DisplayValue([string]$Cell) {
    switch ($Cell.Substring(0,2)) {
        'i:' { return $Cell.Substring(2) }
        's:' { return ConvertTo-Json -InputObject $Cell.Substring(2) -Compress }
        'b:' { if ($Cell -ceq 'b:true') { return '참' }; return '거짓' }
    }
}
function Format-Criterion([string]$Column,[string]$Value) {
    $literal=ConvertTo-Json -InputObject $Value -Compress
    return '일치(열:"'+$Column+'",내용:'+$literal+')'
}
$provided=$PSBoundParameters
$pair=@('이전파일','이전판본','현재파일','현재판본').Where({ $provided.ContainsKey($_) })
if ($pair.Count -eq 0) {
    $basis=@((Join-Path $PSScriptRoot '두주문.ons'),'44b8ac4b8dc953e646195c021c17ed24675b3f8a95f2361f39b19ca05f93c0d5',
             (Join-Path $PSScriptRoot '바꾼주문.ons'),'ccb75a34603535ac4b08555bc79a99990d8e9e1b64e2ced4d699bb780f1f8d7a')
} elseif ($pair.Count -eq 4 -and $이전판본 -cmatch '\A[0-9a-f]{64}\z' -and $현재판본 -cmatch '\A[0-9a-f]{64}\z') {
    $basis=@((Get-Item -LiteralPath $이전파일).FullName,$이전판본,(Get-Item -LiteralPath $현재파일).FullName,$현재판본)
} else { throw '이전파일·이전판본·현재파일·현재판본 네 항목을 함께 지정하세요.' }
$diff=Invoke-OmnisCommand diff-args @basis | ConvertFrom-Json -DateKind String
if ($diff.menu.format -cne 'omnis-argument-diff/1' -or $diff.menu.scope -cne 'all-executions' -or
    $diff.menu.before -cne $basis[1] -or $diff.menu.current -cne $basis[3]) { throw '변경 목록의 기준이 다릅니다.' }
Write-Output "이전   $($basis[0])   $($basis[1])"
Write-Output "현재   $($basis[2])   $($basis[3])"
Write-Output '이 자리를 실행할 때마다 복구한 값이 쓰입니다. 왼쪽과 오른쪽은 같은 문장 안에서 센 호출 순서입니다.'
$rows=[Collections.Generic.List[object]]::new()
foreach ($r in $diff.menu.changes) {
    if ($r.number -ne ($rows.Count+1)) { throw '변경 순서가 맞지 않습니다.' }
    $now=Format-CellValue $r.input.value
    $old=Format-CellValue $r.restore
    $rows.Add(@($r.input.name,$r.target.name,[string]$r.left,[string]$r.right,$r.statement.id,$r.operation,$now,$old))
    Write-Output ("{0}번  문장 {1}  {2} {3}  왼쪽 {4}·오른쪽 {5}  {6}   {7} → {8}" -f
        $r.number,$r.statement.path,$r.operation,$r.target.name,$r.left,$r.right,$r.input.name,(Format-DisplayValue $now),(Format-DisplayValue $old))
}
if (!$provided.ContainsKey('입력')) {
    if ($저장 -or @('개수','함수','왼쪽','오른쪽','현재정수','현재글자','현재판정','이전정수','이전글자','이전판정').Where({$provided.ContainsKey($_)}).Count) {
        throw '찾는 입력을 지정하세요.'
    }
    Write-Output '예제에서 수량 찾기   ./입력찾기.ps1 -입력 수량 -오른쪽 1'
    return
}
if ($개수 -cnotmatch '\A[1-9][0-9]{0,8}\z' -or !$입력.Count) { throw '입력과 입력별 개수를 확인하세요.' }
$terms=@()
foreach ($col in '함수','왼쪽','오른쪽') {
    if (!$provided.ContainsKey($col)) { continue }
    $raw=$provided[$col]
    if (!$raw -or ($col -ne '함수' -and $raw -cnotmatch '\A[1-9][0-9]{0,8}\z')) { throw '호출 위치나 함수 이름이 잘못되었습니다.' }
    $terms+=Format-Criterion $col $raw
}
foreach ($col in '현재','이전') {
    $variants=@('정수','글자','판정').Where({$provided.ContainsKey($col+$_)})
    if (!$variants.Count) { continue }
    if ($variants.Count -gt 1) { throw '같은 시점의 값은 한 종류로 지정하세요.' }
    $raw=$provided[$col+$variants[0]]
    switch ($variants[0]) {
        '정수' {
            if ($raw -cnotmatch '\A[+-]?(0|[1-9][0-9]*)\z') { throw '부호와 정수만 적으세요.' }
            $cell='i:'+$raw
        }
        '글자' { $cell='s:'+$raw }
        '판정' {
            if ($raw -cin '참','true') { $cell='b:true' }
            elseif ($raw -cin '거짓','false') { $cell='b:false' }
            else { throw '판정은 참 또는 거짓으로 적으세요.' }
        }
    }
    $terms+=Format-Criterion $col $cell
}
$groups=foreach ($name in $입력) {
    if (!$name) { throw '입력 이름이 비어 있습니다.' }
    $all=@((Format-Criterion '입력' $name))+$terms
    '정확히(개수:'+$개수+',조건들:['+($all -join ',')+'])'
}
$question='['+($groups -join ',')+']'
$headers='["입력","함수","왼쪽","오른쪽","문장","동작","현재","이전"]'
$table=ConvertTo-Json -InputObject $rows -Depth 5 -Compress
$payload=@('--arg',$headers,'--arg',$table,'--arg',$question)
$wire=$payload -join ' '
if ($wire.Length+([regex]::Matches($wire,'["\\]')).Count -ge 30000) { throw '한 번에 검사할 수 있는 명령 길이를 넘었습니다. 일부만 고르지 않고 중단합니다.' }
Write-Output "적용 조건   $question"
$reply=Invoke-OmnisCommand run $image @payload
if ($reply -ceq '실패("E_QUERY_MANY")') { throw '조건에 맞는 곳이 요청보다 많습니다. 위치나 값을 더 지정하세요.' }
if ($reply -ceq '실패("E_QUERY_FEW")') { throw '조건에 맞는 곳이 요청보다 적습니다. 입력과 값을 확인하세요.' }
if ($reply -ceq '실패("E_QUERY_OVERLAP")') { throw '같은 곳을 두 번 골랐습니다.' }
if ($reply -cnotmatch '\A성공\(\[([1-9][0-9]*(?:, [1-9][0-9]*)*)\]\)\z') { throw "조건 검사 중단   $reply" }
$numbers=@($Matches[1] -split ', ')
$plan=Invoke-OmnisCommand plan-undo @basis $diff.key @numbers | ConvertFrom-Json -DateKind String
if ($plan.plan.key -cne $diff.key -or ($plan.plan.selected -join ' ') -cne ($numbers -join ' ')) { throw '선택 결과가 일치하지 않습니다.' }
foreach ($r in $diff.menu.changes) {
    $chosen=$numbers -contains [string]$r.number
    $status=if ($chosen) {'복구'} else {'유지'}
    $value=if ($chosen) {$rows[$r.number-1][7]} else {$rows[$r.number-1][6]}
    Write-Output ("{0}번  {1}  {2}   {3}" -f $r.number,$status,$r.input.name,(Format-DisplayValue $value))
}
if (!$저장) { Write-Output '미리 보기입니다. 새 파일은 -저장 옵션으로 검토 후 만들 수 있습니다.'; return }
if ((Read-Host '위 결과를 새 폴더에 저장할까요? 1은 저장, 그 밖에는 취소') -cne '1') {
    Write-Output '취소했습니다.'
    return
}
$dir=New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('복구-'+[guid]::NewGuid().ToString('N')))
$target=Join-Path $dir.FullName '복구.ons'
$params=@($diff.key,$target,$plan.ticket)+$numbers
$revision=Invoke-OmnisCommand undo-args @basis @params
$checked=Invoke-OmnisCommand verify-undo @basis @params | ConvertFrom-Json -DateKind String
if (!$checked.verified -or $checked.count -ne $numbers.Count -or $revision -cne $plan.plan.revision -or $revision -cne $checked.revision) {
    throw '복구 파일의 검증에 실패했습니다. 이 파일을 사용하지 마세요.'
}
Write-Output "파일 전체 확인   $target   $revision"
