<#
.SYNOPSIS
    Imports Blender pipeline assets into the project headlessly (Tools\Unreal\ImportArt.py).

.EXAMPLE
    .\Tools\Blender\BuildAsset.ps1 -Asset SM_Quaffle
    .\Tools\Unreal\ImportArt.ps1 -Asset SM_Quaffle,SM_Bludger

    Creates or replaces /Game/Quidditch/Art/<Name>/ (mesh, textures, material instance).
    Close the editor first.
#>
param(
    [Parameter(Mandatory = $true)][string[]]$Asset
)

& (Join-Path $PSScriptRoot "RunEditorScript.ps1") -Script ImportArt.py -Arguments $Asset
