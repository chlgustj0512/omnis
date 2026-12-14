#Requires -Version 7.5
[CmdletBinding(PositionalBinding=$false,DefaultParameterSetName='Read')]
param(
    [Parameter(Mandatory)][Alias('Database')][string]$장부,
    [Parameter(Mandatory,ParameterSetName='Create')][Alias('Init')][switch]$개설,
    [Parameter(ParameterSetName='Read')][Alias('Read')][switch]$조회,
    [Parameter(Mandatory,ParameterSetName='Transfer')][Alias('Id')][ValidatePattern('^[1-9][0-9]{0,63}$')][string]$거래번호,
    [Parameter(Mandatory,ParameterSetName='Transfer')][Alias('From')][ValidateRange(1,3)][int]$출금,
    [Parameter(Mandatory,ParameterSetName='Transfer')][Alias('To')][ValidateRange(1,3)][int]$입금,
    [Parameter(Mandatory,ParameterSetName='Transfer')][Alias('Amount')][ValidatePattern('^[1-9][0-9]{0,63}$')][string]$금액,
    [Alias('Runner')][string]$실행기=(Join-Path $PSScriptRoot '../../build/first/omnis.exe'),
    [Alias('Bin')][string]$도구=(Join-Path $PSScriptRoot '../../build/store')
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false
Set-StrictMode -Version Latest
$encoding=[Text.UTF8Encoding]::new($false,$true)
$oldEncoding=[Console]::OutputEncoding
$path=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($장부)
$store=(Get-Item -LiteralPath (Join-Path $도구 'omnis-store.exe')).FullName
$app=(Get-Item -LiteralPath (Join-Path $도구 '이체.obc')).FullName
$adapter=(Get-Item -LiteralPath (Join-Path $도구 '저장장부.obc')).FullName
$exe=(Get-Item -LiteralPath $실행기).FullName
function Invoke-OmnisLedgerFile([string[]]$Arguments) {
    $result=& $store @Arguments 2>&1
    if ($LASTEXITCODE) { throw "E_STORAGE $result" }
    return $result | ConvertFrom-Json
}
function Invoke-OmnisLedgerProgram([string[]]$Arguments) {
    $answer=& $exe run @Arguments 2>&1
    if ($LASTEXITCODE -or $answer -isnot [string] -or !$answer.StartsWith('성공(') -or !$answer.EndsWith(')')) {
        throw "E_TRANSACTION $answer"
    }
    return $answer
}
# These transient files carry one validated example state and its plan only.
$work=[IO.Directory]::CreateTempSubdirectory('omnis-ledger-').FullName
$statePath=Join-Path $work 'state'
$oldPlan=Join-Path $work 'prior'
$planPath=Join-Path $work 'plan'
try {
    [Console]::OutputEncoding=$encoding
    $initial=Invoke-OmnisLedgerProgram @($app,'첫장부')
    $schema=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($encoding.GetBytes($initial)))
    $replay=$false
    if ($PSCmdlet.ParameterSetName -eq 'Create') {
        [IO.File]::WriteAllText($statePath,$initial,$encoding)
        $view=Invoke-OmnisLedgerProgram @($adapter,'잔액','--arg',$initial)
        $info=Invoke-OmnisLedgerFile @('init',$path,$statePath,'ledger',$statePath)
    } else {
        $info=Invoke-OmnisLedgerFile @('get',$path,'ledger',$statePath)
        if (!$info.found -or $info.schema -ne $schema) { throw 'E_LEDGER_SCHEMA' }
        $state=[IO.File]::ReadAllText($statePath,$encoding)
        if ($state.Length -gt 24000 -or $state.Contains([char]0)) { throw 'E_LEDGER_ARGUMENT' }
        if ($PSCmdlet.ParameterSetName -eq 'Transfer') {
            $plan=Invoke-OmnisLedgerProgram @($app,'이체','--arg',$거래번호,'--arg',"$출금",'--arg',"$입금",'--arg',$금액)
            $key="request/$거래번호"
            $prior=Invoke-OmnisLedgerFile @('get',$path,$key,$oldPlan)
            if ($info.token -cne $prior.token) { throw 'E_STALE 장부가 바뀌었습니다. 같은 거래번호로 다시 조회하세요.' }
            if ($prior.found) {
                if ([IO.File]::ReadAllText($oldPlan,$encoding) -cne $plan) { throw 'E_REUSED_ID' }
                $receipt=Invoke-OmnisLedgerFile @('receipt',$path,$거래번호)
                if (!$receipt.found -or $receipt.token -cne $info.token) { throw 'E_RECEIPT' }
                $replay=$true
            } else {
                $payload=$plan.Substring(3,$plan.Length-4)
                $state=Invoke-OmnisLedgerProgram @($adapter,'보관','--arg',$state,'--arg',$payload)
                if ($state.Length -gt 24000) { throw 'E_LEDGER_ARGUMENT' }
                [IO.File]::WriteAllText($planPath,$plan,$encoding)
            }
        }
        $view=Invoke-OmnisLedgerProgram @($adapter,'잔액','--arg',$state)
        if ($PSCmdlet.ParameterSetName -eq 'Transfer' -and !$replay) {
            [IO.File]::WriteAllText($statePath,$state,$encoding)
            $info=Invoke-OmnisLedgerFile @('put',$path,$info.token,$거래번호,'ledger',$statePath,$key,$planPath)
            $replay=$info.replayed
        }
    }
    [pscustomobject]@{ 저장판=$info.revision; 재접수=$replay; 명세=$view }
} finally {
    [Console]::OutputEncoding=$oldEncoding
    foreach ($p in $statePath,$oldPlan,$planPath,$work) {
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force }
    }
}
