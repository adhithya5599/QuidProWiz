<#
.SYNOPSIS
    Runs one of the editor Python scripts in Tools\Unreal headlessly and prints its QPW_ lines.

.EXAMPLE
    .\Tools\Unreal\RunEditorScript.ps1 -Script ExportRider.py
    .\Tools\Unreal\RunEditorScript.ps1 -Script ImportArt.py -Arguments SM_Quaffle,SM_Bludger

    Close the editor first. The full log is written to Saved\Logs\<Script>.log.
    Fails when the script logs a line containing QPW_FAILED (or never reports at all).
#>
param(
    [Parameter(Mandatory = $true)][string]$Script,
    [string[]]$Arguments = @()
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Project = Join-Path $ProjectRoot "QuidProWiz.uproject"
$EngineVersion = (Get-Content $Project -Raw | ConvertFrom-Json).EngineAssociation

$EngineRoot = $null
try {
    $EngineRoot = (Get-ItemProperty "HKLM:\SOFTWARE\EpicGames\Unreal Engine\$EngineVersion" -ErrorAction Stop).InstalledDirectory
} catch {}
if (-not $EngineRoot) { $EngineRoot = "C:\Program Files\Epic Games\UE_$EngineVersion" }
$EditorCmd = Join-Path $EngineRoot "Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
if (-not (Test-Path $EditorCmd)) { throw "Unreal Engine $EngineVersion not found at $EngineRoot" }

$ScriptPath = (Join-Path $PSScriptRoot $Script).Replace("\", "/")
if (-not (Test-Path $ScriptPath)) { throw "No editor script at $ScriptPath" }
$Log = Join-Path $ProjectRoot ("Saved\Logs\" + [IO.Path]::GetFileNameWithoutExtension($Script) + ".log")
$Names = ($Arguments | ForEach-Object { $_ -split "," } | Where-Object { $_ }) -join " "

Write-Host "Running $Script $Names"
& $EditorCmd $Project -run=pythonscript "-script=$ScriptPath $Names" `
    -Unattended -NoSplash -NoP4 -NoSound "-abslog=$Log" | Out-Null

$Lines = Select-String -Path $Log -Pattern "QPW_|Traceback|Error: " | Where-Object { $_.Line -notmatch "LogShaderCompilers|LogDerivedDataCache" }
$Lines | ForEach-Object { Write-Host ($_.Line -replace "^\[[^\]]*\]\[[^\]]*\]", "") }
if (-not ($Lines | Where-Object { $_.Line -match "QPW_" })) { throw "The script did not report; see $Log" }
if ($Lines | Where-Object { $_.Line -match "QPW_\w*FAILED|Traceback" }) { throw "$Script reported failures; see $Log" }
