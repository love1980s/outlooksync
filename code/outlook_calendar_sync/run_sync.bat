@echo off
echo ===============================================
echo  Outlook日历同步工具
echo ===============================================
echo.

REM 检查Python是否安装
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到Python，请先安装Python 3.7+
    echo 下载地址: https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [信息] Python环境检查通过
echo.

REM 检查是否在项目目录
if not exist "outlook_connector.py" (
    echo [错误] 请在项目根目录运行此脚本
    echo 当前目录: %CD%
    pause
    exit /b 1
)

echo [信息] 项目目录检查通过
echo.

echo [信息] 正在启动Outlook同步工具...
echo.

REM 运行主程序
python outlook_connector.py

if errorlevel 1 (
    echo.
    echo [错误] 程序执行失败
    echo 请检查:
    echo   1. Microsoft Outlook是否已安装
    echo   2. Outlook是否正在运行
    echo   3. 是否有可访问的邮件配置文件
    echo.
    echo 如需帮助，请查看README.md或运行 python examples.py
) else (
    echo.
    echo [信息] 程序执行完成
)

echo.
pause