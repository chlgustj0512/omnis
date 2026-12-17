# Shared by the five reproducible bootstrap builds. Paths are selected
# here, never supplied by a generated program or read from its receipt.
$hostRules=Import-PowerShellDataFile -LiteralPath (Join-Path $PSScriptRoot 'host.psd1')

function New-OmnisView([string]$Tool,[string]$Work,[ValidateSet('host','dense','pages')][string]$Through) {
    $front=Join-Path $PSScriptRoot '호스트조립.omni'
    $view=Join-Path $Work 'view.obc'
    New-OmnisObject $Tool $front $view
    if ((Get-OmnisDigest $view) -cne $hostRules.Images['view.obc']) { throw 'E_VIEW_RULE' }
    $paths=$hostRules.Paths
    $targets=@($paths.Output)
    if ($Through -ne 'host') {
        $targets=@($targets | ForEach-Object { if ($_ -ceq 'gates_front.inc') { 'prev/'+$_ } else { $_ } })
    }
    Write-OmnisViews $Tool $Work $view '조립대상' $paths.Input $paths.Output $targets 'views.json'
    if ($Through -eq 'host') { return }

    $denseInputs=@('prev/gates_front.inc','seed/main.c')
    $outputs=@('gates_front.inc','dense_main.c')
    $targets=$outputs
    if ($Through -eq 'pages') { $targets=@($outputs | ForEach-Object { 'prior20/'+$_ }) }
    $combined=Join-Path $Work '목록원문.omni'
    $view=Join-Path $Work 'denseview.obc'
    Join-OmnisViews $Tool $Work $front (Join-Path $source 'dense/목록조립.omni') $combined $view
    Write-OmnisViews $Tool $Work $view '목록대상' $denseInputs $outputs $targets 'denseviews.json'
    if ($Through -eq 'dense') { return }

    $pages=Join-Path $Work '묶음원문.omni'
    $view=Join-Path $Work 'pageview.obc'
    Join-OmnisViews $Tool $Work $combined (Join-Path $source 'pages/묶음조립.omni') $pages $view
    Write-OmnisViews $Tool $Work $view '묶음대상' $targets $outputs $outputs 'pageviews.json'
}

function Join-OmnisViews($Tool,$Work,$left,$right,$combined,$view) {
    $request=@('fold-files',(Join-Path $Work 'join.obc'),'첫시작','첫누적','첫완료',
        '--read-file',$left,'--read-file',$right,'--write-text',$combined)
    $receipt=(Invoke-OmnisStep $Tool $request) | ConvertFrom-Json
    if ($receipt.files -ne 2 -or $receipt.sha256 -cne (Get-OmnisDigest $combined)) { throw 'E_VIEW_JOIN' }
    New-OmnisObject $Tool $combined $view
    $name=[IO.Path]::GetFileName($view)
    if ((Get-OmnisDigest $view) -cne $hostRules.Images[$name]) { throw "E_VIEW_RULE $name" }
}

function Write-OmnisViews($Tool,$Work,$view,$entry,$inputs,$outputs,$targets,$report) {
    $rows=(Invoke-OmnisStep $Tool @('run',$view,$entry)) | ConvertFrom-Json -NoEnumerate
    if ($rows.Count -ne $outputs.Count -or $rows.Count -ne $inputs.Count -or $rows.Count -ne $targets.Count) {
        throw 'E_VIEW_ORDER'
    }
    $records=for ($i=0; $i -lt $rows.Count; $i++) {
        $row=$rows[$i]
        if ($row.Count -ne 5 -or $row[1] -cne $inputs[$i] -or $row[2] -cne $outputs[$i]) { throw 'E_VIEW_PATH' }
        $origin=if ($inputs[$i].StartsWith('prev/') -or $inputs[$i].StartsWith('prior20/')) { $Work } else { $source }
        $src=Join-Path $origin $inputs[$i]
        $relative=$targets[$i]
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
