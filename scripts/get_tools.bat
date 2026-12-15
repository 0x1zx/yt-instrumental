@echo off
REM Download yt-dlp.exe, deno.exe, ffmpeg.exe and ffprobe.exe into bin\ (project root).
REM
REM Usage:  scripts\get_tools.bat            download anything that's missing
REM         scripts\get_tools.bat force      re-download everything
REM
REM Pin versions below. Newest-release URLs if you prefer:
REM   https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe
REM   https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip
REM   https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip

setlocal
cd /d "%~dp0.."

set YTDLP_VER=2026.12.12
set DENO_VER=v2.9.9
set FFMPEG_VER=9.0.2

set YTDLP_URL=https://github.com/yt-dlp/yt-dlp/releases/download/%YTDLP_VER%/yt-dlp.exe
set DENO_URL=https://github.com/denoland/deno/releases/download/%DENO_VER%/deno-x86_64-pc-windows-msvc.zip
set FFMPEG_URL=https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest/ffmpeg-n9.1-latest-win64-gpl-9.1.zip

set FORCE=0
if /i "%~1"=="force" set FORCE=1

if not exist "bin\" mkdir "bin"

REM ---------- yt-dlp ----------
if exist "bin\yt-dlp.exe" if %FORCE%==0 (
  echo [skip] bin\yt-dlp.exe already exists
  goto :deno
)
echo Downloading yt-dlp %YTDLP_VER% ...
curl.exe -fL --retry 3 -o "bin\yt-dlp.exe.part" "%YTDLP_URL%" || goto :fail
move /y "bin\yt-dlp.exe.part" "bin\yt-dlp.exe" >nul || goto :fail

:deno
REM ---------- deno ----------
if exist "bin\deno.exe" if %FORCE%==0 (
  echo [skip] bin\deno.exe already exists
  goto :ffmpeg
)
echo Downloading Deno %DENO_VER% ...
set TMPDIR=%TEMP%\deno_dl_%RANDOM%
mkdir "%TMPDIR%" || goto :fail
curl.exe -fL --retry 3 -o "%TMPDIR%\deno.zip" "%DENO_URL%" || goto :fail
powershell -NoProfile -Command "Expand-Archive -LiteralPath '%TMPDIR%\deno.zip' -DestinationPath '%TMPDIR%' -Force" || goto :fail
if not exist "%TMPDIR%\deno.exe" ( echo deno.exe not found inside the zip & goto :fail )
move /y "%TMPDIR%\deno.exe" "bin\deno.exe" >nul || goto :fail
rmdir /s /q "%TMPDIR%"
set TMPDIR=

:ffmpeg
REM ---------- ffmpeg + ffprobe ----------
if exist "bin\ffmpeg.exe" if exist "bin\ffprobe.exe" if %FORCE%==0 (
  echo [skip] bin\ffmpeg.exe and bin\ffprobe.exe already exist
  goto :verify
)
echo Downloading FFmpeg %FFMPEG_VER% (about 100 MB, this takes a moment) ...
set TMPDIR=%TEMP%\ffmpeg_dl_%RANDOM%
mkdir "%TMPDIR%" || goto :fail
curl.exe -fL --retry 3 -o "%TMPDIR%\ffmpeg.zip" "%FFMPEG_URL%" || goto :fail
REM pull only ffmpeg.exe and ffprobe.exe out of the zip (wherever they sit inside it)
powershell -NoProfile -Command "Add-Type -AssemblyName System.IO.Compression.FileSystem; $z=[IO.Compression.ZipFile]::OpenRead('%TMPDIR%\ffmpeg.zip'); try { foreach($e in $z.Entries){ if($e.Name -eq 'ffmpeg.exe' -or $e.Name -eq 'ffprobe.exe'){ [IO.Compression.ZipFileExtensions]::ExtractToFile($e, '%TMPDIR%\' + $e.Name, $true) } } } finally { $z.Dispose() }" || goto :fail
if not exist "%TMPDIR%\ffmpeg.exe"  ( echo ffmpeg.exe not found inside the zip & goto :fail )
if not exist "%TMPDIR%\ffprobe.exe" ( echo ffprobe.exe not found inside the zip & goto :fail )
move /y "%TMPDIR%\ffmpeg.exe"  "bin\ffmpeg.exe"  >nul || goto :fail
move /y "%TMPDIR%\ffprobe.exe" "bin\ffprobe.exe" >nul || goto :fail
rmdir /s /q "%TMPDIR%"
set TMPDIR=

:verify
echo.
echo ---- installed ----
bin\yt-dlp.exe --version || goto :fail
bin\deno.exe --version | findstr /b "deno" || goto :fail
bin\ffmpeg.exe -version | findstr /b "ffmpeg version" || goto :fail
bin\ffprobe.exe -version | findstr /b "ffprobe version" || goto :fail
echo.
echo Done. Tools are in "%CD%\bin".
endlocal
exit /b 0

:fail
echo.
echo FAILED. Check your internet connection and that the version numbers above exist.
if exist "bin\yt-dlp.exe.part" del /f /q "bin\yt-dlp.exe.part"
if defined TMPDIR if exist "%TMPDIR%" rmdir /s /q "%TMPDIR%"
endlocal
exit /b 1