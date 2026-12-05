@echo off
cd /d "%~dp0"
uv sync --directory app
if errorlevel 1 goto :error
uv run --directory app app --server.address 127.0.0.1 --server.port 4173
goto :done
:error
echo Could not prepare the Streamlit environment. Install uv and try again.
:done
pause
