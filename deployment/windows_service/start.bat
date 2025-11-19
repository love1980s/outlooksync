@echo off
REM Windows Service 自动化部署解决方案 - 快速启动脚本
REM 版本: 2.0
REM 作者: Windows Service Deployment Team

echo.
echo ╔══════════════════════════════════════════════════════════════╗
echo ║              Windows Service 自动化部署解决方案                ║
echo ║                    版本 2.0                                    ║
echo ╚══════════════════════════════════════════════════════════════╝
echo.

REM 检查管理员权限
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo ❌ 错误: 需要管理员权限运行此脚本
    echo 请右键点击脚本，选择"以管理员身份运行"
    pause
    exit /b 1
)

echo ✅ 管理员权限检查通过
echo.

REM 检查PowerShell
powershell -Command "Write-Host 'PowerShell版本:' $PSVersionTable.PSVersion" >nul 2>&1
if %errorLevel% neq 0 (
    echo ❌ 错误: 系统未安装PowerShell或PowerShell版本过低
    echo 请安装PowerShell 5.0或更高版本
    pause
    exit /b 1
)

echo ✅ PowerShell环境检查通过
echo.

:MENU
echo === 可用操作 ===
echo [1] 交互式安装Windows服务
echo [2] 查看服务状态
echo [3] 服务健康检查
echo [4] 批量部署
echo [5] 配置生成器
echo [6] 查看帮助文档
echo [0] 退出
echo.
set /p choice="请选择操作 (0-6): "

if "%choice%"=="1" goto INSTALL
if "%choice%"=="2" goto STATUS
if "%choice%"=="3" goto HEALTH
if "%choice%"=="4" goto BATCH
if "%choice%"=="5" goto CONFIG
if "%choice%"=="6" goto HELP
if "%choice%"=="0" goto EXIT

echo 无效选择，请重新输入
goto MENU

:INSTALL
echo.
echo 🚀 开始交互式安装...
powershell -ExecutionPolicy Bypass -File "scripts\main_deployer.ps1" -Interactive
pause
goto MENU

:STATUS
echo.
echo 📊 输入服务名称进行状态查询
set /p service_name="服务名称 (默认: WindowsService): "
if "%service_name%"=="" set service_name=WindowsService
powershell -ExecutionPolicy Bypass -File "scripts\main_deployer.ps1" -Action status -ServiceName "%service_name%"
pause
goto MENU

:HEALTH
echo.
echo ❤️ 输入服务名称进行健康检查
set /p service_name="服务名称 (默认: WindowsService): "
if "%service_name%"=="" set service_name=WindowsService
powershell -ExecutionPolicy Bypass -File "scripts\main_deployer.ps1" -Action health -ServiceName "%service_name%"
pause
goto MENU

:BATCH
echo.
echo 🌐 开始批量部署向导...
echo 注意: 确保已准备好计算机列表文件
set /p computers_file="计算机列表文件路径 (示例: config\computers_list.example.txt): "
if "%computers_file%"=="" (
    echo 批量部署需要计算机列表文件
    pause
    goto MENU
)
if not exist "%computers_file%" (
    echo 错误: 计算机列表文件不存在
    pause
    goto MENU
)

set /p service_name="服务名称 (默认: WindowsService): "
if "%service_name%"=="" set service_name=WindowsService

powershell -ExecutionPolicy Bypass -File "scripts\main_deployer.ps1" -Action batch -ComputersFile "%computers_file%" -ServiceName "%service_name%" -Interactive
pause
goto MENU

:CONFIG
echo.
echo ⚙️ 配置生成器
echo 选择配置类型:
echo [1] 默认配置
echo [2] 开发环境
echo [3] 生产环境  
echo [4] 最小配置
echo [5] 企业配置
echo.
set /p config_choice="请选择配置类型 (1-5): "

set config_type=default
if "%config_choice%"=="1" set config_type=default
if "%config_choice%"=="2" set config_type=development
if "%config_choice%"=="3" set config_type=production
if "%config_choice%"=="4" set config_type=minimal
if "%config_choice%"=="5" set config_type=enterprise

echo 正在生成 %config_type% 类型配置...
powershell -ExecutionPolicy Bypass -File "scripts\config_generator.ps1" -ServiceName "WindowsService" -InstallPath "C:\Services\WindowsService" -ConfigType "%config_type%"
pause
goto MENU

:HELP
echo.
echo 📖 显示帮助文档...
start "" "docs\deployment_guide.md"
echo 帮助文档已在新窗口中打开
pause
goto MENU

:EXIT
echo.
echo 👋 感谢使用 Windows Service 自动化部署解决方案！
echo.
pause
exit /b 0