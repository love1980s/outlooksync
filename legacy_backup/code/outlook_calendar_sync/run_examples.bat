@echo off
echo ===============================================
echo  Outlook日历同步工具 - 示例演示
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

echo [信息] 正在启动示例程序...
echo [提示] 将显示交互式菜单，可选择不同示例
echo.

REM 运行示例程序
python examples.py

if errorlevel 1 (
    echo.
    echo [错误] 示例程序执行失败
    echo 请检查依赖是否正确安装:
    echo   pip install -r requirements.txt
) else (
    echo.
    echo [信息] 示例演示完成
)

echo.
pause