. (Join-Path $PSScriptRoot '../assembly/headers.ps1')

# The seed accepts data arguments but cannot load a multi-source .omapp.
# Supply the same rows the current compiler gets from its linked modules.
function New-OmnisManifest([string]$Tool,[string]$Work) {
    $check=Join-Path $Work 'doctor.obc'
    $tables=Join-Path $Work 'headers.obc'
    $components=Join-Path $Work 'components.obc'
    New-OmnisObject $Tool (Join-Path $PSScriptRoot '../assembly/상태판정.omni') $check
    New-OmnisObject $Tool (Join-Path $PSScriptRoot '구성검사.omni') $components
    New-OmnisObject $Tool (Join-Path $PSScriptRoot '../assembly/제작표.omni') $tables
    $handles=[Collections.Generic.List[IO.FileStream]]::new()
    try {
        $gate=Join-Path $Work 'rules.obc'
        $layout=Join-Path $Work 'fields.obc'
        foreach ($path in $check,$components,$tables,$gate,$layout) { $handles.Add([IO.File]::OpenRead($path)) }
        $pins=$omnisTablePins.Bootstrap
        $seal=Get-OmnisDigest $check
        Assert-OmnisTableDigest $pins 'doctor.obc' $seal 'E_COMPONENT_RULE'
        Assert-OmnisTableDigest $pins 'components.obc' (Get-OmnisDigest $components) 'E_COMPONENT_RULE'
        Assert-OmnisTableDigest $pins 'headers.obc' (Get-OmnisDigest $tables) 'E_BOARD_PROGRAM'
        $rows=(Invoke-OmnisStep $Tool @('run',$components,'구성목록')) | ConvertFrom-Json -NoEnumerate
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
