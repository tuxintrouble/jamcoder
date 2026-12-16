# Install JamCoder with Renardo and what they need, in one go (Windows):
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging/get-jamcoder.ps1 | iex"
#
# 1. uv (https://docs.astral.sh/uv/), if it is missing: it brings Python 3.12
# 2. Renardo 0.9.13 with MIDI, unless a Renardo is there
# 3. JamCoder from PyPI, the newest ($env:JAMCODER_VERSION = "0.2.4" for
#    another, $env:JAMCODER_SOURCE = <folder or URL> for a checkout); GitHub
#    if PyPI fails
# 4. SuperCollider with winget (one question from Windows for the rights)
# 5. `jamcoder --setup`: Renardo's SuperCollider classes, the samples, MIDI,
#    sc3-plugins, the DX7 sounds from hexter (its license notice shown);
#    then the start menu entry
# Run it again to update.
$ErrorActionPreference = "Stop"

$Repo = "tuxintrouble/jamcoder"
$Renardo = "0.9.13"
$Python = "3.12"
$Extras = "collab,images,banners"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    if (-not (Test-Path "$HOME\.local\bin\uv.exe")) {
        Write-Host "installing uv"
        powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    }
    $env:Path = "$HOME\.local\bin;$env:Path"
}
$Bin = (uv tool dir --bin)
$env:Path = "$Bin;$env:Path"

# GitHub's newest release as a source zip: the way when PyPI cannot be reached
function GitHubSource {
    try { $Tag = @(Invoke-RestMethod "https://api.github.com/repos/$Repo/releases?per_page=1")[0].tag_name }
    catch { $Tag = "" }
    if ($Tag) { return "https://github.com/$Repo/archive/refs/tags/$Tag.zip" }
    return "https://github.com/$Repo/archive/refs/heads/main.zip"
}

$Source = $env:JAMCODER_SOURCE
$Version = "$env:JAMCODER_VERSION".TrimStart("v")
if ($Source -and (Test-Path $Source -PathType Container)) {
    $Source = "file:///" + ((Resolve-Path $Source).Path -replace "\\", "/")
}

if (Get-Command renardo -ErrorAction SilentlyContinue) {
    Write-Host "Renardo: $((Get-Command renardo).Source)"
} else {
    Write-Host "installing Renardo $Renardo"
    uv tool install --python $Python "renardo==$Renardo" --with "mido[ports-rtmidi]"
}

if ($Source) {
    Write-Host "installing JamCoder from $Source"
    uv tool install --force --python $Python "jamcoder[$Extras] @ $Source"
} else {
    $Wanted = "jamcoder[$Extras]"
    if ($Version) { $Wanted += "==$Version" }
    Write-Host "installing JamCoder $(if ($Version) { $Version } else { '(newest)' }) from PyPI"
    uv tool install --force --upgrade-package jamcoder --python $Python $Wanted
    if ($LASTEXITCODE -ne 0) {
        $Source = GitHubSource
        Write-Host "PyPI did not answer: installing JamCoder from $Source"
        uv tool install --force --python $Python "jamcoder[$Extras] @ $Source"
    }
}

$sclang = (Get-Command sclang -ErrorAction SilentlyContinue) -or
    (Test-Path "$env:ProgramFiles\SuperCollider*\sclang.exe")
if (-not $sclang) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "installing SuperCollider"
        winget install -e --id SuperCollider.SuperCollider --accept-package-agreements --accept-source-agreements
    } else {
        Write-Host "SuperCollider: https://supercollider.github.io/downloads"
    }
}

Write-Host ""
& "$Bin\jamcoder.exe" --setup
& "$Bin\jamcoder.exe" --install-starter
Write-Host ""
Write-Host "done: JamCoder is in the start menu"
