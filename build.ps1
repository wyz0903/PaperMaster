$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
& '.\.venv\Scripts\python.exe' -m PyInstaller --noconfirm --clean --distpath 'build\backend' --workpath '.build\python-build' 'packaging\backend.spec'
if ($LASTEXITCODE -ne 0) { throw 'Database backend build failed.' }
& npm.cmd run package
if ($LASTEXITCODE -ne 0) { throw 'Electron application build failed.' }
