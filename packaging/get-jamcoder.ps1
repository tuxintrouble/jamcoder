# Install JamCoder with Renardo and what they need, in one go (Windows):
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging/get-jamcoder.ps1 | iex"
#
# 1. uv (https://docs.astral.sh/uv/), if it is missing: it brings Python 3.12
# 2. Renardo 0.9.13 with MIDI, unless a Renardo is there
# 3. JamCoder from the latest release ($env:JAMCODER_VERSION = "v0.2.2" for
#    another, $env:JAMCODER_SOURCE = <folder or URL> for a checkout)
# 4. SuperCollider with winget (one question from Windows for the rights)
# 5. `jamcoder --setup`: Renardo's SuperCollider classes, the samples, MIDI,
#    sc3-plugins; then the start menu entry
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

$Source = $env:JAMCODER_SOURCE
if (-not $Source) {
    $Version = $env:JAMCODER_VERSION
    if (-not $Version) {
        try { $Version = @(Invoke-RestMethod "https://api.github.com/repos/$Repo/releases?per_page=1")[0].tag_name }
        catch { $Version = "" }
    }
    if ($Version) { $Source = "https://github.com/$Repo/archive/refs/tags/$Version.zip" }
    else {
        Write-Host "no release found: installing from main"
        $Source = "https://github.com/$Repo/archive/refs/heads/main.zip"
    }
}

if (Test-Path $Source -PathType Container) {
    $Source = "file:///" + ((Resolve-Path $Source).Path -replace "\\", "/")
}

if (Get-Command renardo -ErrorAction SilentlyContinue) {
    Write-Host "Renardo: $((Get-Command renardo).Source)"
} else {
    Write-Host "installing Renardo $Renardo"
    uv tool install --python $Python "renardo==$Renardo" --with "mido[ports-rtmidi]"
}

Write-Host "installing JamCoder from $Source"
uv tool install --force --python $Python "jamcoder[$Extras] @ $Source"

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
