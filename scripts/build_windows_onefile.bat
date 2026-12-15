@echo off
REM Build "YouTube Instrumental" (single .exe) for Windows.
REM Run this on a Windows PC with 64-bit Python 3.10-3.12.
REM An x64 Python gives an x64 exe, which also runs on Windows 11 ARM64 via emulation.
REM
REM Expected layout next to this script:
REM   bin\yt-dlp.exe
REM   bin\deno.exe                      (optional)
REM   bin\ffbin\x64\ffmpeg.exe, ffprobe.exe
REM   bin\ffbin\arm64\ffmpeg.exe, ffprobe.exe
REM   models\UVR-MDX-NET-Inst_HQ_5.onnx (plus the .json files, see README.txt)

setlocal
cd /d "%~dp0.."

call "%~dp0get_tools.bat" || exit /b 1
call "%~dp0get_models.bat" || exit /b 1

for %%F in (
  "bin\yt-dlp.exe"
  "bin\ffmpeg.exe"
  "bin\ffprobe.exe"
  "bin\deno.exe"
) do (
  if not exist %%F ( echo Missing %%F & exit /b 1 )
)
if not exist "models\*.onnx" ( echo Missing .onnx model in models folder & exit /b 1 )

if not exist venv ( python -m venv venv || exit /b 1 )
call venv\Scripts\activate || exit /b 1
python -m pip install --upgrade pip || exit /b 1
pip install -e ".[build]" || exit /b 1

pyinstaller --noconfirm --clean --onefile --windowed ^
  --name "YouTube Instrumental" ^
  --icon "icon.ico" ^
  --splash "splash.png" ^
  --collect-all audio_separator ^
  --collect-all torchvision ^
  --collect-all torch ^
  --collect-binaries onnxruntime ^
  --collect-data onnxruntime ^
  --collect-all librosa ^
  --collect-all audioread ^
  --copy-metadata audio-separator ^
  --add-data "icon.ico;." ^
  --add-data "bin;bin" ^
  --add-data "models;models" ^
  yt_instrumental_tool.py || exit /b 1

if exist "build\" rmdir /s /q "build"
if exist "YouTube Instrumental.spec" del /f /q "YouTube Instrumental.spec"

echo.
echo Done. Output file: dist\YouTube-Instrumental-Windows-x64.exe
echo To use a newer yt-dlp without rebuilding, put it in a "bin" folder next to the exe.
endlocal

pause
