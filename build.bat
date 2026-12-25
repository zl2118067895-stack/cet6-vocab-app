@echo off
setlocal enabledelayedexpansion

echo ========================================================
echo   CET-6 Confusable Vocab - Build and Desktop Shortcut
echo ========================================================

cd /d "%~dp0"

set "PYTHON_EXE=python"
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=.venv\Scripts\python.exe"
)

echo [1/4] Using Python: %PYTHON_EXE%
"%PYTHON_EXE%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo [INFO] PyInstaller not found, installing...
    where uv >nul 2>&1
    if not errorlevel 1 (
        uv pip install --python "%PYTHON_EXE%" pyinstaller
    ) else (
        "%PYTHON_EXE%" -m pip install pyinstaller
    )
    if errorlevel 1 (
        echo [ERROR] Failed to install PyInstaller. Run: pip install -r requirements.txt
        exit /b 1
    )
)

if not exist "assets\app_icon.ico" (
    echo [INFO] Generating application icon...
    "%PYTHON_EXE%" scripts\make_app_icon.py
)

echo [2/4] Stopping running app (if any) and selecting clean output directory...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Process -Name CET6Vocab -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 600"
if exist "build" rmdir /s /q "build"
for /f "usebackq delims=" %%D in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "$cands = @('dist', 'dist\release', ('dist\rel_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))); foreach ($d in $cands) { $exe = Join-Path $d 'CET6Vocab.exe'; if (-not (Test-Path $exe)) { Write-Output $d; break }; try { Remove-Item -Force $exe -ErrorAction Stop; Write-Output $d; break } catch {} }"`) do set "DIST_DIR=%%D"
echo [INFO] Output directory: %DIST_DIR%

set "EXTRA_DATA="
if exist "data\cet6_full.json" (
    set "EXTRA_DATA=--add-data data\cet6_full.json;data"
)

set "ICON_ARG="
if exist "assets\app_icon.ico" (
    set "ICON_ARG=--icon assets\app_icon.ico --add-data assets\app_icon.ico;assets"
)

echo [3/4] Building standalone windowless EXE into %DIST_DIR%\CET6Vocab.exe ...
"%PYTHON_EXE%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --noconsole ^
    --onefile ^
    --distpath "%DIST_DIR%" ^
    --name "CET6Vocab" ^
    %ICON_ARG% ^
    --add-data "data\seed_cet6.json;data" ^
    %EXTRA_DATA% ^
    --hidden-import "pyttsx3.drivers" ^
    --hidden-import "pyttsx3.drivers.sapi5" ^
    --hidden-import "win32com.client" ^
    --exclude-module "PySide6.QtWebEngineCore" ^
    --exclude-module "PySide6.QtWebEngineWidgets" ^
    --exclude-module "PySide6.QtWebEngineQuick" ^
    --exclude-module "PySide6.QtPdf" ^
    --exclude-module "PySide6.QtPdfWidgets" ^
    --exclude-module "PySide6.Qt3DCore" ^
    --exclude-module "PySide6.Qt3DRender" ^
    --exclude-module "PySide6.QtQuick" ^
    --exclude-module "PySide6.QtQml" ^
    --exclude-module "PySide6.QtMultimedia" ^
    main.py

if errorlevel 1 (
    echo [ERROR] Build failed. Check the log above.
    exit /b 1
)

echo [4/4] Creating Windows Desktop shortcut...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$exe = (Resolve-Path '%DIST_DIR%\CET6Vocab.exe').Path; $wd = (Resolve-Path '%DIST_DIR%').Path; $desktop = [Environment]::GetFolderPath('Desktop'); $name = 'CET-6 ' + [char]0x6613 + [char]0x6DF7 + [char]0x8BCD + [char]0x8BB0 + [char]0x5FC6 + '.lnk'; $lnk = Join-Path $desktop $name; $ws = New-Object -ComObject WScript.Shell; $sc = $ws.CreateShortcut($lnk); $sc.TargetPath = $exe; $sc.WorkingDirectory = $wd; $sc.IconLocation = $exe + ',0'; $sc.Description = 'CET-6 Confusable Vocabulary Trainer'; $sc.Save(); Write-Host ('[OK] Desktop shortcut created: ' + $lnk + ' -> ' + $exe)"

if errorlevel 1 (
    echo [WARN] EXE built successfully, but Desktop shortcut creation failed.
)

echo.
echo [SUCCESS] Built: %DIST_DIR%\CET6Vocab.exe
echo [NOTE] Place .env next to CET6Vocab.exe or configure Supabase in Settings.
endlocal
