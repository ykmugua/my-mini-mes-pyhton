# generate-manifest.ps1
# Recurse from the script directory, compute SHA-256 for every file, output JSON manifest.

$root = $PSScriptRoot
if (-not $root) {
    $root = Split-Path -Parent $MyInvocation.MyCommand.Path
}

$manifestPath = Join-Path $root "manifest-sha256.json"

$files = Get-ChildItem -Path $root -Recurse -File |
    Where-Object { $_.FullName -ne $manifestPath } |
    ForEach-Object {
        [PSCustomObject]@{
            path   = $_.FullName.Substring($root.Length).TrimStart('\') -replace '\\','/'
            sha256 = (Get-FileHash -Path $_.FullName -Algorithm SHA256).Hash
        }
    } | Sort-Object path

$concat = ($files | ForEach-Object { "$($_.path):$($_.sha256)" }) -join "`n"
$manifestHash = [System.BitConverter]::ToString(
    [System.Security.Cryptography.SHA256]::Create().ComputeHash(
        [System.Text.Encoding]::UTF8.GetBytes($concat)
    )
).Replace("-", "")

$manifest = [PSCustomObject]@{
    fileCount    = @($files).Count
    manifestHash = $manifestHash
    files        = $files
}

$json = $manifest | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText($manifestPath, $json, [System.Text.UTF8Encoding]::new($false))

Write-Host "Manifest generated: $manifestPath"
Write-Host "File count: $($manifest.fileCount)"
Write-Host "Manifest hash: $manifestHash"