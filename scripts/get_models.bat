@echo off
setlocal

set "DEFAULT_MODEL=UVR-MDX-NET-Inst_HQ_5.onnx"
set "BASE_URL=https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models"
set "OUT_DIR=%~dp0..\models"

if not "%~1"=="" (
    set "MODEL_NAME=%~1"
) else (
    set "MODEL_NAME=%DEFAULT_MODEL%"
)

:: Ensure models directory exists one level above the script
if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"

set "OUT_FILE=%OUT_DIR%\%MODEL_NAME%"

:: Dependency check: exit successfully if already present and non-empty
if exist "%OUT_FILE%" (
    for %%A in ("%OUT_FILE%") do if %%~zA gtr 0 (
        echo [OK] Model already exists: "%OUT_FILE%"
        exit /b 0
    )
)

echo Downloading "%MODEL_NAME%" to "%OUT_DIR%\"...
curl -L -f -# "%BASE_URL%/%MODEL_NAME%" -o "%OUT_FILE%"

if %errorlevel% neq 0 (
    echo [ERROR] Failed to download "%MODEL_NAME%".
    if exist "%OUT_FILE%" del "%OUT_FILE%"
    exit /b 1
)

echo [OK] Saved "%OUT_FILE%"
exit /b 0