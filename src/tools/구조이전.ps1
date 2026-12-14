#Requires -Version 7.5
[CmdletBinding(PositionalBinding=$false)]
param(
    [Parameter(Mandatory)][Alias('Database')][string]$장부,
    [ValidateSet('조회','계획','준비','재개','오류','전환','취소','되돌림','정리')]
    [string]$동작='조회',
    [string]$새구조,
    [ValidateRange(1,36500)][int]$보존일,
    [switch]$삭제보존,
    [ValidatePattern('^[0-9a-f]{64}$')][string]$작업번호,
    [ValidateRange(1,262144)][int]$묶음크기=256,
    [Alias('Bin')][string]$도구=(Join-Path $PSScriptRoot '../../build/store')
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false
Set-StrictMode -Version Latest
$path=(Get-Item -LiteralPath $장부).FullName
$tool=(Get-Item -LiteralPath (Join-Path $도구 'omnis-migrate.exe')).FullName

function Invoke-OmnisMigration([string[]]$Arguments) {
    $output=& $tool @Arguments 2>&1
    if ($LASTEXITCODE) {
        throw "구조 이전이 중단되었습니다. 조회로 마지막 확정 상태를 확인하세요. $output"
    }
    return $output | ConvertFrom-Json
}

if ($동작 -notin '조회','계획' -and !$작업번호) { throw 'E_JOB 계획에서 받은 작업번호를 지정하세요.' }
if ($동작 -notin '계획','준비' -and ($새구조 -or $보존일 -or $삭제보존)) {
    throw 'E_PLAN 새구조·보존일·삭제보존은 계획과 준비에서만 지정합니다. 재개는 저장된 계획을 사용합니다.'
}
if ($동작 -notin '준비','재개' -and $PSBoundParameters.ContainsKey('묶음크기')) {
    throw 'E_LIMIT 묶음크기는 준비와 재개에서만 지정합니다.'
}
if ($동작 -eq '조회') {
    if ($작업번호) { return Invoke-OmnisMigration @('status',$path,$작업번호) }
    return Invoke-OmnisMigration @('info',$path)
}
if ($동작 -in '계획','준비') {
    if (!$새구조 -or !$보존일) { throw 'E_PLAN 새구조와 보존일을 지정하세요.' }
    $target=(Get-Item -LiteralPath $새구조).FullName
    $policy=if ($삭제보존) { 'archive' } else { 'strict' }
    if ($동작 -eq '계획') {
        if ($작업번호) { throw 'E_JOB 계획할 때 작업번호가 새로 정해집니다.' }
        return Invoke-OmnisMigration @('plan',$path,$target,$policy,"$보존일")
    }
    $state=Invoke-OmnisMigration @('begin',$path,$target,$policy,"$보존일",$작업번호)
} elseif ($동작 -eq '재개') {
    $state=Invoke-OmnisMigration @('info',$path)
    if ($state.job -cne $작업번호) { throw 'E_JOB 진행 중인 작업번호와 다릅니다.' }
    if ($state.stale) { throw 'E_STALE 다른 쓰기가 기록되었습니다. 상태를 조회하세요.' }
    if ($state.state -eq 'live') { throw 'E_PHASE 이미 전환되었습니다.' }
} else {
    $command=@{오류='errors';전환='switch';취소='abort';되돌림='rollback';정리='retire'}[$동작]
    return Invoke-OmnisMigration @($command,$path,$작업번호)
}

# Never guess whether an interrupted call committed. Start from the durable cursor.
while ($state.state -eq 'copy') {
    $state=Invoke-OmnisMigration @('step',$path,$작업번호,"$($state.cursor)","$묶음크기")
}
if ($state.failed) { throw "E_ROW_ERRORS $($state.failed)개 행을 바꿀 수 없습니다. -동작 오류로 확인하세요." }
if ($state.state -eq 'ready') { $state=Invoke-OmnisMigration @('verify',$path,$작업번호) }
if ($state.state -ne 'verified') { throw 'E_PHASE 검증된 결과가 없습니다.' }
# Activation, rollback and retirement each require their own request.
return $state
