@echo off
rem Gets the newest version of Sky Agent from GitHub. Your settings, keys and memory (the folder "data") stay as they are.
cd /d "%~dp0"
set "BRANCH=claude/adoring-ride-f5svqs"
set "ZIP=https://github.com/Hiteshacu/Sky-Agent/archive/refs/heads/%BRANCH%.zip"
set "NEW=%TEMP%\sky-agent-new"
rem All of the rest is one block: it is read as a whole, because this very file is replaced as well.
(
    echo Please quit Sky Agent first, if it is running.
    if exist ".git" (
        git fetch origin %BRANCH% && git checkout %BRANCH% && git merge --ff-only FETCH_HEAD
        if errorlevel 1 (
            echo.
            echo The update did not work. If files were changed by hand here, download the ZIP file instead.
            if not defined SKY_QUIET pause
            exit /b 1
        )
    ) else (
        if exist "%NEW%" rmdir /s /q "%NEW%"
        powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; New-Item -ItemType Directory -Force $env:NEW | Out-Null; Invoke-WebRequest -UseBasicParsing $env:ZIP -OutFile (Join-Path $env:NEW 'sky.zip'); Add-Type -AssemblyName System.IO.Compression.FileSystem; [IO.Compression.ZipFile]::ExtractToDirectory((Join-Path $env:NEW 'sky.zip'), $env:NEW); $from=(Get-ChildItem $env:NEW -Directory | Select-Object -First 1).FullName; if (-not (Test-Path (Join-Path $from 'skyagent\agent.py'))) { throw 'this is not Sky Agent' }; Copy-Item (Join-Path $from '*') . -Recurse -Force"
        if errorlevel 1 (
            echo.
            echo The update did not work. Is this laptop online?
            if not defined SKY_QUIET pause
            exit /b 1
        )
        rmdir /s /q "%NEW%"
    )
    echo.
    echo Sky Agent is up to date now.
    if not defined SKY_QUIET start "" "%~dp0Start Sky Agent.bat"
    exit /b 0
)
