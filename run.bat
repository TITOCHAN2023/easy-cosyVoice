@echo off
chcp 65001 >nul 2>&1
echo ============================================
echo   Easy CosyVoice - 自动环境配置
echo ============================================

:: ── 从 .env 读取配置 ──────────────────────────
set STREAMLIT_PORT=16342
set DEVICE=auto
if exist .env (
    for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do (
        if /i "%%a"=="STREAMLIT_PORT" set "STREAMLIT_PORT=%%b"
        if /i "%%a"=="DEVICE" set "DEVICE=%%b"
    )
)

:: ── GPU 自动检测 ──────────────────────────────
set GPU_EXTRA=cpu

if /i "%DEVICE%"=="cuda"     ( set GPU_EXTRA=nvidia& goto :detected )
if /i "%DEVICE%"=="mps"      ( set GPU_EXTRA=apple& goto :detected )
if /i "%DEVICE%"=="directml" ( set GPU_EXTRA=amd& goto :detected )
if /i "%DEVICE%"=="cpu"      ( set GPU_EXTRA=cpu& goto :detected )

:: auto 检测
nvidia-smi >nul 2>&1
if %ERRORLEVEL%==0 (
    set GPU_EXTRA=nvidia
    echo [检测] 发现 NVIDIA GPU，使用 CUDA 加速
    goto :detected
)

:: 检测 AMD GPU (Windows)
for /f "tokens=*" %%i in ('wmic path win32_videocontroller get name 2^>nul ^| findstr /i "AMD Radeon"') do (
    set GPU_EXTRA=amd
    echo [检测] 发现 AMD GPU，使用 DirectML 加速
    goto :detected
)

echo [检测] 未发现独立 GPU，使用 CPU 模式
:detected
echo [配置] GPU 加速方案: %GPU_EXTRA%

:: ── 安装依赖 (首次或依赖变更时生效) ────────────
echo [安装] uv sync --extra %GPU_EXTRA% ...
uv sync --extra %GPU_EXTRA%
if %ERRORLEVEL% neq 0 (
    echo [错误] 依赖安装失败，请检查网络或 pyproject.toml 配置
    pause
    exit /b 1
)

:: ── 启动应用 ──────────────────────────────────
echo [启动] Streamlit 端口: %STREAMLIT_PORT%
echo ============================================
uv run streamlit run app.py --server.port %STREAMLIT_PORT%
pause
