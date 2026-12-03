param(
    [string]$Version = "1.1.5"
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

Write-Host "== Photo Sorter Windows build $Version =="
python -m pip install --disable-pip-version-check -q -r requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

python -m PyInstaller packaging/photo_sorter.spec --noconfirm --clean
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$dist = Join-Path $Root "dist\PhotoSorter"
if (-not (Test-Path $dist)) { throw "dist folder not found: $dist" }
Copy-Item README.md, LICENSE, CHANGELOG.md, SECURITY.md, CONTRIBUTING.md, CODE_OF_CONDUCT.md -Destination $dist -Force
$release = Join-Path $Root "release"
New-Item -ItemType Directory -Force -Path $release | Out-Null
$zip = Join-Path $release "PhotoSorter-$Version-windows-x64.zip"
Remove-Item $zip -Force -ErrorAction SilentlyContinue
Compress-Archive -Path $dist -DestinationPath $zip -CompressionLevel Optimal
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
"$hash  PhotoSorter-$Version-windows-x64.zip" | Set-Content "$zip.sha256" -Encoding ASCII
Write-Host "Windows release: $zip"
Write-Host "SHA256: $hash"
