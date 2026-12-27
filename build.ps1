param([string]$Python = '.\.venv\Scripts\python.exe')

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
& $Python -m PyInstaller --noconfirm --clean --distpath 'build\backend' --workpath '.build\python-build' 'packaging\backend.spec'
if ($LASTEXITCODE -ne 0) { throw 'Database backend build failed.' }
& $Python 'packaging\build_browser.py'
if ($LASTEXITCODE -ne 0) { throw 'Browser connection build failed.' }
& $Python 'packaging\build_skill.py'
if ($LASTEXITCODE -ne 0) { throw 'Skill package build failed.' }
& npm.cmd run package
if ($LASTEXITCODE -ne 0) { throw 'Electron application build failed.' }
