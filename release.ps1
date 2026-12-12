$ErrorActionPreference = "Stop"
$dir = "$env:USERPROFILE\Desktop\ryustream"
$addonDir = "$dir\plugin.video.ryustream"
$kodiAddon = "$env:APPDATA\Kodi\addons\plugin.video.ryustream"
$zipBak = "$env:USERPROFILE\Desktop\RyuStream_Old_Zips_Backup"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

$addonXml = [System.IO.File]::ReadAllText("$addonDir\addon.xml")
$curVer = [regex]::Match($addonXml, 'id="plugin\.video\.ryustream"[^>]*version="([^"]+)"').Groups[1].Value
Write-Host "Current Version: $curVer" -ForegroundColor Cyan

$newVer = Read-Host "Enter New Version (e.g. 3.4.90)"
if ([string]::IsNullOrWhiteSpace($newVer)) { exit }
$newVer = $newVer.Trim().TrimStart('v','V')

$note = Read-Host "Changelog Note (Enter for default)"
if ([string]::IsNullOrWhiteSpace($note)) { $note = "Bug fixes and performance improvements" }
$today = Get-Date -Format "yyyy-MM-dd"

$snapDir = "C:\RyuStream_AutoBackups\Snapshot_$(Get-Date -Format 'yyyyMMdd_HHmmss')_v$newVer"
if (Test-Path $kodiAddon) {
    New-Item -ItemType Directory -Path $snapDir -Force | Out-Null
    Copy-Item "$kodiAddon\*" -Destination $snapDir -Recurse -Force
    Write-Host "[BACKUP] Saved full code snapshot to $snapDir" -ForegroundColor Yellow
}
if (Test-Path $kodiAddon) {
    Get-ChildItem $kodiAddon -Exclude "__pycache__","*.bak","*.pyc","*.zip" | ForEach-Object { Copy-Item $_.FullName -Destination $addonDir -Recurse -Force }
}

$entryTxt = "v$newVer ($today)`r`n- $note`r`n`r`n"
foreach ($cf in @("$addonDir\CHANGELOG.txt", "$dir\CHANGELOG.txt")) {
    $old = if (Test-Path $cf) { [System.IO.File]::ReadAllText($cf).TrimStart([char]0xFEFF) } else { "" }
    [System.IO.File]::WriteAllText($cf, ($entryTxt + $old), $utf8NoBom)
}
$mdFile = "$dir\CHANGELOG.md"
if (Test-Path $mdFile) {
    $md = [System.IO.File]::ReadAllText($mdFile).TrimStart([char]0xFEFF)
    $entryMd = "## v$newVer ($today)`r`n- $note`r`n`r`n"
    [System.IO.File]::WriteAllText($mdFile, ($entryMd + $md), $utf8NoBom)
}

foreach ($rf in @("default.py", "addon.xml", "CHANGELOG.txt")) {
    if (Test-Path "$addonDir\$rf") { Copy-Item "$addonDir\$rf" "$dir\$rf" -Force }
}

foreach ($xf in @("$addonDir\addon.xml", "$dir\addon.xml", "$dir\addons.xml", "$dir\index.html")) {
    if (Test-Path $xf) {
        $t = [System.IO.File]::ReadAllText($xf).TrimStart([char]0xFEFF)
        $t = $t -replace '<\?xml version="[^"]+"', '<?xml version="1.0"'
        $t = [regex]::Replace($t, '(<addon\b[^>]*\bid="plugin\.video\.ryustream"[^>]*\bversion=")[^"]+(")', "`${1}$newVer`${2}")
        $t = [regex]::Replace($t, '(<import addon="xbmc\.python" version=")[^"]+(")', '${1}3.0.0${2}')
        $t = [regex]::Replace($t, '(<import addon="script\.module\.cocoscrapers" version=")[^"]+(")', '${1}1.0.0${2}')
        $t = [regex]::Replace($t, '(plugin\.video\.ryustream-)3\.\d+\.\d+', "`${1}$newVer")
        $t = [regex]::Replace($t, '(>v?)3\.\d+\.\d+(<)', "`${1}$newVer`${2}")
        if ($xf -like "*addon*.xml") { $t = [regex]::Replace($t, '(?s)<news>.*?</news>', "<news>v$newVer ($today)`n- $note</news>") }
        [System.IO.File]::WriteAllText($xf, $t, $utf8NoBom)
    }
}

$md5 = (Get-FileHash "$dir\addons.xml" -Algorithm MD5).Hash.ToLower()
[System.IO.File]::WriteAllText("$dir\addons.xml.md5", $md5, $utf8NoBom)

New-Item -ItemType Directory -Path $zipBak -Force | Out-Null
Get-ChildItem $dir -Filter "plugin.video.ryustream-*.zip" | Move-Item -Destination $zipBak -Force
Get-ChildItem $addonDir -Filter "plugin.video.ryustream-*.zip" | Remove-Item -Force

Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip1 = "$dir\plugin.video.ryustream-$newVer.zip"
$zip2 = "$addonDir\plugin.video.ryustream-$newVer.zip"
$zf = [System.IO.Compression.ZipFile]::Open($zip1, 'Create')
Get-ChildItem $addonDir -Recurse -File | Where-Object { $_.Extension -notin '.zip','.bak','.pyc' -and $_.FullName -notmatch '__pycache__' } | ForEach-Object {
    $rel = "plugin.video.ryustream/" + $_.FullName.Substring($addonDir.Length + 1).Replace('\','/')
    [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zf, $_.FullName, $rel) | Out-Null
}
$zf.Dispose()
Copy-Item $zip1 $zip2 -Force

git -C $dir add -A
git -C $dir commit -m "Release v$newVer - $note"
git -C $dir push origin main
Write-Host "DONE! v$newVer pushed cleanly!" -ForegroundColor Green
Read-Host "Press Enter"