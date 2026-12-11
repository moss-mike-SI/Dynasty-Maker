@echo off
REM One-click start for the Dynasty-Maker GM agent on Windows.
REM Keeps the Python environment and the database outside OneDrive (see README).
setlocal
cd /d "%~dp0"
set "UV_PROJECT_ENVIRONMENT=%USERPROFILE%\dynasty-venv"
if not defined DYNASTY_DATA_DIR set "DYNASTY_DATA_DIR=%USERPROFILE%\dynasty-data"
set "LEAGUE_DIR=%~dp0league"
if not exist "%LEAGUE_DIR%\teams.csv" set "LEAGUE_DIR=%USERPROFILE%\dynasty-league"
REM Your team id lives next to your league files (never committed), e.g. league\my_team.txt containing 6
if exist "%LEAGUE_DIR%\my_team.txt" set /p DYNASTY_MY_TEAM_ID=<"%LEAGUE_DIR%\my_team.txt"

where uv >nul 2>nul
if errorlevel 1 (
  echo Installing uv, the Python project tool this repo uses...
  powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
  set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)

echo.
echo [1/5] Installing Python packages (first run takes a minute)...
uv sync || goto :err

set "DEMO="
if not exist "%LEAGUE_DIR%\teams.csv" set "DEMO=1"
if defined DEMO (
  echo.
  echo No league folder at %LEAGUE_DIR% yet, so this run uses the made-up DEMO league.
  echo To use your real league: copy config\league_template to %LEAGUE_DIR%, fill it in, run this again.
  set "DYNASTY_DATA_DIR=%USERPROFILE%\dynasty-data-demo"
  if not defined DYNASTY_MY_TEAM_ID set "DYNASTY_MY_TEAM_ID=7"
)

if defined DEMO (
  echo [2/5] Loading demo projections...
  uv run dynasty ingest projections tests\fixtures\projections_synthetic.csv || goto :err
  echo [3/5] Loading demo injuries...
  uv run dynasty ingest injuries tests\fixtures\injuries_synthetic.csv || goto :err
  echo [4/5] Loading the demo league...
  uv run dynasty ingest league tests\fixtures\league || goto :err
) else (
  echo [2/5] Loading the CSG projections...
  uv run dynasty ingest projections fantasy_hockey_projections_2026-27.csv || goto :err
  echo [3/5] Loading the injury report...
  uv run dynasty refresh injuries || for %%F in (nhl_injuries_*.csv) do uv run dynasty ingest injuries "%%F"
  echo [4/5] Loading your league from %LEAGUE_DIR%...
  uv run dynasty ingest league "%LEAGUE_DIR%" || goto :err
)

echo [5/5] Checking Ollama...
where ollama >nul 2>nul
if errorlevel 1 (
  echo     Ollama not found: the GM chat page will not work, everything else will.
) else (
  ollama list | findstr /i "qwen3:8b" >nul
  if errorlevel 1 (
    echo     Downloading qwen3:8b, a model that can call tools - about 5 GB, one time...
    ollama pull qwen3:8b
  )
)

echo.
echo Starting the app at http://127.0.0.1:8000  (close this window to stop it)
start "" http://127.0.0.1:8000
uv run dynasty serve
goto :eof

:err
echo.
echo Something failed above. Scroll up for the message.
pause
