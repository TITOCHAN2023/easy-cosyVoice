#!/bin/bash
set -e

echo "============================================"
echo "  Easy CosyVoice - 自动环境配置"
echo "============================================"

# ── 从 .env 读取配置 ──────────────────────────
STREAMLIT_PORT=16342
DEVICE=auto
if [ -f .env ]; then
    val=$(grep -m1 "^STREAMLIT_PORT=" .env | cut -d= -f2)
    [ -n "$val" ] && STREAMLIT_PORT=$val
    val=$(grep -m1 "^DEVICE=" .env | cut -d= -f2)
    [ -n "$val" ] && DEVICE=$val
fi

# ── GPU 自动检测 ──────────────────────────────
GPU_EXTRA="cpu"

case "$DEVICE" in
    cuda)     GPU_EXTRA="nvidia" ;;
    mps)      GPU_EXTRA="apple" ;;
    directml) GPU_EXTRA="amd" ;;
    cpu)      GPU_EXTRA="cpu" ;;
    *)
        # auto 检测
        if [ "$(uname)" = "Darwin" ]; then
            # macOS: 检测 Apple Silicon
            if sysctl -n machdep.cpu.brand_string 2>/dev/null | grep -qi "Apple"; then
                GPU_EXTRA="apple"
                echo "[检测] 发现 Apple Silicon，使用 MPS 加速"
            else
                GPU_EXTRA="cpu"
                echo "[检测] Intel Mac，使用 CPU 模式"
            fi
        elif command -v nvidia-smi &>/dev/null && nvidia-smi &>/dev/null; then
            GPU_EXTRA="nvidia"
            echo "[检测] 发现 NVIDIA GPU，使用 CUDA 加速"
        elif lspci 2>/dev/null | grep -qi "AMD.*Radeon\|AMD.*GPU"; then
            GPU_EXTRA="amd"
            echo "[检测] 发现 AMD GPU，使用 ROCm/DirectML 加速"
        else
            GPU_EXTRA="cpu"
            echo "[检测] 未发现独立 GPU，使用 CPU 模式"
        fi
        ;;
esac

echo "[配置] GPU 加速方案: $GPU_EXTRA"

# ── 安装依赖 ──────────────────────────────────
echo "[安装] uv sync --extra $GPU_EXTRA ..."
uv sync --extra "$GPU_EXTRA"

# ── 启动应用 ──────────────────────────────────
echo "[启动] Streamlit 端口: $STREAMLIT_PORT"
echo "============================================"
uv run streamlit run app.py --server.port "$STREAMLIT_PORT"
