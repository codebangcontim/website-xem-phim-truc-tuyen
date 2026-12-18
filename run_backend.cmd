@echo off
rem Chay backend CineMatch (FastAPI + SQLAdmin) tren http://127.0.0.1:8000
rem Mo /admin de vao khu quan tri, /docs de thu API. Bam Ctrl+C de dung.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m uvicorn backend.main:app --reload
echo.
echo Server da dung. Bam phim bat ky de dong cua so.
pause >nul
