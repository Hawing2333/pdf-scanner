@echo off
chcp 65001 >nul 2>&1
echo ============================================
echo  PDF 图片文字搜索工具 - 打包为EXE
echo ============================================
echo.

REM 自动查找 Python 路径
set "PY="
for /f "tokens=*" %%i in ('where python 2^>nul') do (
    echo %%i | findstr /i "WindowsApps" >nul 2>&1
    if errorlevel 1 (
        set "PY=%%i"
        goto :found
    )
)
REM 常见安装路径
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
    set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    goto :found
)
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    goto :found
)
if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    goto :found
)

echo 未找到 Python，请先安装 Python 3.8~3.13
echo 下载地址: https://www.python.org/downloads/
pause
exit /b 1

:found
echo 使用 Python: %PY%
echo.

echo 正在安装 PyInstaller...
"%PY%" -m pip install pyinstaller -q

echo.
echo 正在打包（约3~5分钟，请耐心等待）...
"%PY%" -m pyinstaller ^
    --onefile ^
    --windowed ^
    --name "PDF图片文字搜索工具" ^
    --hidden-import "rapidocr_onnxruntime" ^
    --hidden-import "easyocr" ^
    --hidden-import "onnxruntime" ^
    --collect-all "rapidocr_onnxruntime" ^
    --collect-all "onnxruntime" ^
    --collect-all "easyocr" ^
    pdf_search.py

echo.
if exist "dist\PDF图片文字搜索工具.exe" (
    echo ============================================
    echo  打包成功！
    echo  文件: dist\PDF图片文字搜索工具.exe
    echo  对方双击即可运行，无需安装任何东西。
    echo ============================================
) else (
    echo 打包失败，请检查上方的错误信息。
)

pause
