@echo off
rem Bien dich Markdown sang DOCX tren Windows. Chi can Python 3.10 tro len, khong can LibreOffice.
rem Thong bao viet khong dau de hien thi dung tren moi bang ma cua Command Prompt.
setlocal
set "DIR=%~dp0"
set "PYTHON=%DIR%.venv\Scripts\python.exe"
set "STAMP=%DIR%.venv\.requirements"
set "PYTHONPATH=%DIR%"
rem Giu nguyen chu tieng Viet khi ghi thong bao ra tep: build.bat single > log.txt
set "PYTHONUTF8=1"
set "MODE=%~1"
if "%MODE%"=="" set "MODE=all"

for %%A in (%*) do if /i "%%~A"=="--pdf" goto no_pdf
for %%A in (help -h --help /?) do if /i "%MODE%"=="%%A" goto usage
if /i "%MODE%"=="clean" goto clean
if /i "%MODE%"=="all" goto prepare
if /i "%MODE%"=="single" goto prepare
if /i "%MODE%"=="multi" goto prepare
if exist "%MODE%" goto prepare
echo [LOI] "%MODE%" khong phai la lenh, cung khong phai duong dan ton tai.
call :print_usage
exit /b 1

:prepare
rem Tao moi truong ao neu chua co, bi cai do, hoac requirements.txt da thay doi
if not exist "%PYTHON%" goto install
"%PYTHON%" -c "import filecmp, sys; sys.exit(not filecmp.cmp(sys.argv[1], sys.argv[2], False))" "%DIR%requirements.txt" "%STAMP%" 2>nul
if not errorlevel 1 goto run

:install
echo [*] Dang chuan bi moi truong ao Python...
if exist "%PYTHON%" goto pip
set "BASE=py -3"
%BASE% -c "import sys; sys.exit(sys.version_info[:2] in ((3, y) for y in range(10)))" >nul 2>nul
if not errorlevel 1 goto venv
set "BASE=python"
%BASE% -c "import sys; sys.exit(sys.version_info[:2] in ((3, y) for y in range(10)))" >nul 2>nul
if not errorlevel 1 goto venv
echo [LOI] Can Python 3.10 tro len. Tai tai https://www.python.org/downloads/
exit /b 1
:venv
%BASE% -m venv "%DIR%.venv"
if errorlevel 1 exit /b 1
:pip
"%PYTHON%" -m pip install --quiet --disable-pip-version-check -r "%DIR%requirements.txt"
if errorlevel 1 exit /b 1
copy /y "%DIR%requirements.txt" "%STAMP%" >nul

:run
set "STATUS=0"
if /i "%MODE%"=="all" goto run_all
if /i "%MODE%"=="single" goto run_single
if /i "%MODE%"=="multi" goto run_multi
set "OUTPUT=%~2"
if "%OUTPUT%"=="" set "OUTPUT=%DIR%out\output.docx"
if "%~3"=="" goto run_path
"%PYTHON%" -m md2docx.cli build "%~1" -o "%OUTPUT%" -c "%~3"
exit /b %ERRORLEVEL%
:run_path
"%PYTHON%" -m md2docx.cli build "%~1" -o "%OUTPUT%"
exit /b %ERRORLEVEL%
:run_all
call :template single_file
call :template multi_chapter
exit /b %STATUS%
:run_single
call :template single_file
exit /b %STATUS%
:run_multi
call :template multi_chapter
exit /b %STATUS%

:template
"%PYTHON%" -m md2docx.cli build "%DIR%templates\%1" -o "%DIR%out\%1\output.docx"
if errorlevel 1 set "STATUS=1"
exit /b 0

:clean
if exist "%DIR%out" rmdir /s /q "%DIR%out"
echo [THANH CONG] Da xoa thu muc out\
exit /b 0

:no_pdf
echo [LOI] build.bat chi tao DOCX. De co PDF, mo file DOCX bang Word roi chon File, Save As, PDF.
exit /b 1

:usage
call :print_usage
exit /b 0

:print_usage
echo Su dung:
echo   build.bat [all]       Bien dich ca 2 giai phap mau
echo   build.bat single      Bien dich giai phap File don
echo   build.bat multi       Bien dich giai phap Da chuong
echo   build.bat duong_dan [output.docx] [config.yaml]
echo                         Bien dich file .md hoac thu muc bat ky
echo   build.bat clean       Xoa thu muc out\
exit /b 0
