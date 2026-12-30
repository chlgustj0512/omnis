. (Join-Path $PSScriptRoot '../assembly/headers.ps1')

# The seed accepts data arguments but cannot load a multi-source .omapp.
# Supply the same rows the current compiler gets from its linked modules.
function New-OmnisManifest([string]$Tool,[string]$Work) {
    $check=Join-Path $Work 'doctor.obc'
    $tables=Join-Path $Work 'headers.obc'
    New-OmnisObject $Tool (Join-Path $PSScriptRoot '구성검사.omni') $check
    New-OmnisObject $Tool (Join-Path $PSScriptRoot '../assembly/제작표.omni') $tables
    $handles=[Collections.Generic.List[IO.FileStream]]::new()
    try {
        $gate=Join-Path $Work 'rules.obc'
        $layout=Join-Path $Work 'fields.obc'
        foreach ($path in $check,$tables,$gate,$layout) { $handles.Add([IO.File]::OpenRead($path)) }
        $seal=Get-OmnisDigest $check
        if ($seal -cne '6482c1551e88c8b0f94c28e62fb3bb5c67e5e6c10547ebdc23dfce3a9356fa33') { throw 'E_COMPONENT_RULE' }
        if ((Get-OmnisDigest $tables) -cne 'f4d6dc308d29a795cd188f5762de680cc3ed9444c9f0bd143e7590aafa9f39dd') { throw 'E_BOARD_PROGRAM' }
        $rows=(Invoke-OmnisStep $Tool @('run',$check,'구성목록')) | ConvertFrom-Json -NoEnumerate
        if ($rows.Count -ne 8) { throw 'E_COMPONENT_COUNT' }
        $rows+=,@('doctor.obc','구성검사',[string]$handles[0].Length,$seal)
        $names='generator.obc','contracts.obc','profile.obc','spans.obc','quantities.obc','contrast.obc','logic.obc','relocation.obc','doctor.obc'
        $observed=@(Get-OmnisObservations $Work $names)
        $extra=@(Get-OmnisObservations $Work @('rules.obc','fields.obc'))
        $request=@('run',$tables,'초기제작표',
            '--arg',(ConvertTo-Json -InputObject $observed -Depth 3 -Compress),
            '--arg',(ConvertTo-Json -InputObject $extra -Depth 3 -Compress),
            '--arg',(ConvertTo-Json -InputObject $rows -Depth 3 -Compress),
            '--arg',(Invoke-OmnisStep $Tool @('run',$gate,'주함수')),
            '--arg',(Invoke-OmnisStep $Tool @('run',$layout,'주함수')),
            '--arg',(Invoke-OmnisStep $Tool @('run',$layout,'한도표')))
        $headers=Invoke-OmnisTableData $Tool $request | ConvertFrom-Json -NoEnumerate
        Write-OmnisHeaders $Work $headers -Bootstrap
    } finally {
        foreach ($handle in $handles) { $handle.Dispose() }
    }
}
