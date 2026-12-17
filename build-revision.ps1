#requires -Version 7.0
[CmdletBinding()]
param([string]$Destination, [string]$Prepared,
    [string]$ZigPath = (Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'))
$ErrorActionPreference='Stop'
& (Join-Path $PSScriptRoot 'src/assembly/build-variant.ps1') -Variant 'revision' -Destination $Destination -Prepared $Prepared -ZigPath $ZigPath
