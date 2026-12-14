#requires -Version 7.3
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$PSNativeCommandArgumentPassing='Standard'
$PSNativeCommandUseErrorActionPreference=$false
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)

$exe=Join-Path $PSScriptRoot 'omnis.exe'
$lib=Join-Path $PSScriptRoot '갈림.obc'
$spec=Join-Path $PSScriptRoot 'alternatives.json'
function Confirm-OmnisEvidenceFile([string]$Path,[string]$Expected) {
    if ((Get-FileHash -LiteralPath $Path).Hash -ne $Expected) {throw "E_EVIDENCE_FILE $Path"}
}
function Invoke-OmnisExampleCheck([string[]]$Arguments) {
    $value=& $exe @Arguments
    if ($LASTEXITCODE -ne 0) {throw "E_EVIDENCE $($Arguments[0])"}
    return $value
}
Confirm-OmnisEvidenceFile $exe '4afc1d8f5a5fb498b9929cd493669942acf3e181782abdb781d641d6857b6636'
Confirm-OmnisEvidenceFile $lib 'aa246a69188f6ab5d0d9046e3829c244a3debacf60f1ee1a427ea5af4257abdc'
Confirm-OmnisEvidenceFile $spec '14ee4cfea210035fe629965b65b2602bc7a1c8579872520a2bb890240cd114bb'
$sets=Get-Content -LiteralPath $spec -Raw | ConvertFrom-Json -AsHashtable
$files=[ordered]@{'요금'='식당요금';'열람실'='열람실';'상태'='검산'}
# Inspect all pinned inputs before issuing a single plan.
foreach ($key in $files.Keys) {
    $d=$sets[$key].report
    $source=Join-Path $PSScriptRoot ($files[$key]+'.ons')
    $inputs=Join-Path $PSScriptRoot ($files[$key]+'.examples')
    Confirm-OmnisEvidenceFile $inputs $d.examplesSha256
    $before=Invoke-OmnisExampleCheck @('run-examples',$source,$d.revision,$inputs,$d.examplesSha256) | ConvertFrom-Json
    if ($before.packageId -cne $d.packageId -or $before.imageSha256 -cne $d.columns[0].image -or
        $before.results.Count -ne $d.rows.Count) {throw 'E_EVIDENCE_ORIGIN'}
}
$folder=Join-Path $PSScriptRoot ('검토-'+[guid]::NewGuid().ToString('N'))
$null=New-Item -ItemType Directory -Path $folder
$total=0
foreach ($key in $files.Keys) {
    $d=$sets[$key].report
    $source=Join-Path $PSScriptRoot ($files[$key]+'.ons')
    $inputs=Join-Path $PSScriptRoot ($files[$key]+'.examples')
    for ($i=1;$i -lt $d.columns.Count;$i++) {
        $entry=$d.columns[$i]
        $target=Join-Path $folder "$key-$i.ons"
        $changes=@()
        foreach ($c in $entry.changes) {$changes+=@($c.statement,[string]$c.ordinal,$c.kind,$c.old,$c.new)}
        $plan=Invoke-OmnisExampleCheck (@('plan-value',$source,$d.revision)+$changes) | ConvertFrom-Json
        $invoke=@($source,$d.revision,$target,$plan.ticket)+$changes
        $revision=Invoke-OmnisExampleCheck (@('edit-value')+$invoke)
        $ok=Invoke-OmnisExampleCheck (@('verify-value')+$invoke) | ConvertFrom-Json
        if (!$ok.verified -or $revision -cne $entry.revision -or $ok.revision -cne $revision) {throw 'E_EVIDENCE_COPY'}
        $paired=Invoke-OmnisExampleCheck @('compare-examples',$source,$d.revision,$target,$revision,$inputs,$d.examplesSha256) | ConvertFrom-Json
        if ($paired.results.Count -ne $d.rows.Count -or $paired.afterImageSha256 -cne $entry.image) {throw 'E_EVIDENCE_IMAGE'}
        for ($j=0;$j -lt $d.rows.Count;$j++) {
            $row=$d.rows[$j]
            $actual=$paired.results[$j]
            if ($actual.id -cne $row.id -or $actual.beforeState -cne $row.states[0] -or
                $actual.afterState -cne $row.states[$i] -or $actual.after -cne $row.outputs[$i]) {throw 'E_EVIDENCE_STATE'}
        }
        $total++
    }
    $matrix=[Collections.Generic.List[object]]::new()
    foreach ($row in $d.rows) {$matrix.Add($row.labels)}
    $argument=ConvertTo-Json -InputObject $matrix -Compress -Depth 5
    $selected=Invoke-OmnisExampleCheck @('run',$lib,'갈림::찾기','--arg',$argument)
    if ($selected -cne ('성공(['+($d.witnesses -join ', ')+'])')) {throw 'E_EVIDENCE_SELECT'}
    Write-Output "$key · $($d.rows.Count)개 예시 중 $($d.witnesses -join ', ')번으로 구별"
}
Write-Output "검산 완료 · 원본 3개, 수정안 $($total)개"
Write-Output $folder
