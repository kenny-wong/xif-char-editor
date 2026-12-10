# Builds the desktop app and zips it for sharing:
#   build\dist\XIForeverCharEditor\XIForeverCharEditor.exe   (run it from there)
#   build\XIForeverCharEditor-<version>.zip                  (send this one)
# Needs the project's .venv with pywebview and pyinstaller (see README, "Desktop app").
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $root '.venv\Scripts\python.exe'
Push-Location $root
try {
    & $py -m PyInstaller packaging\xif-char-editor.spec --noconfirm --distpath build\dist --workpath build\work
    if ($LASTEXITCODE) { throw "PyInstaller failed ($LASTEXITCODE)" }
    $version = (& $py -c "import xifedit; print(xifedit.__version__)").Trim()
    $zip = Join-Path $root "build\XIForeverCharEditor-$version.zip"
    if (Test-Path $zip) { Remove-Item $zip }
    # the README without its GitHub-only parts (the Ko-fi badge and Support section)
    $readme = [regex]::Replace([IO.File]::ReadAllText((Join-Path $root 'README.md')), '(?s)<!-- web-only -->.*?<!-- /web-only -->\r?\n?', '')
    if ($readme.Contains('ko-fi.com')) { throw 'README.md has a Ko-fi link outside <!-- web-only --> ... <!-- /web-only -->.' }
    [IO.File]::WriteAllText((Join-Path $root 'build\dist\XIForeverCharEditor\README.md'), $readme, (New-Object Text.UTF8Encoding $false))
    # no screenshots in the zip: docs\ stays out of the app and the in-game files
    Compress-Archive -Path build\dist\XIForeverCharEditor -DestinationPath $zip
    "Built $zip ({0:N1} MB)" -f ((Get-Item $zip).Length / 1MB)
} finally { Pop-Location }
