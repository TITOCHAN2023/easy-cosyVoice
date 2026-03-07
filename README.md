# Easy CosyVoice

一个开箱即用的 CosyVoice2 TTS（文本转语音）Web 应用，基于 Streamlit 构建。

## 功能特性

- **CosyVoice2 后端**：支持 zero-shot / cross-lingual / instruct2 多种推理模式
- **音色管理**：上传参考音频、重命名、修改 Prompt、替换音频、软删除
- **会话管理**：多会话隔离，历史记录持久化
- **音色迁移**：将一个会话的所有记录用另一个音色批量重新生成
- **智能缓存**：相同参数自动命中缓存，避免重复生成
- **文本预处理**：数字转中文、引号内容提取、CosyVoice 表达标签自动注入
- **零配置数据库**：默认使用 SQLite，无需安装任何数据库；也支持 PostgreSQL

## 快速开始

### 1. 安装 uv（如未安装）

```bash
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# Linux / macOS
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2. 创建环境并安装依赖

```bash
cd easy-cosyVoice

# 创建虚拟环境 + 安装所有依赖（自动解析 CUDA 版 PyTorch）
uv sync

# 如需 PostgreSQL 支持
uv sync --extra postgres
```

### 3. 配置环境变量（可选）

```bash
cp .env.example .env
```

默认无需配置任何环境变量即可运行（SQLite + 自动下载模型）。

### 4. 启动应用

```bash
uv run streamlit run app.py
```

浏览器会自动打开 http://localhost:8501

## 项目结构

```
easy-cosyVoice/
├── app.py                  # Streamlit 主应用入口
├── tts_backends.py         # CosyVoice2 后端适配层
├── pyproject.toml          # uv 项目配置 & 依赖声明
├── .env.example            # 环境变量模板
├── .streamlit/
│   └── config.toml         # Streamlit 主题配置
├── logger/
│   ├── __init__.py         # 日志初始化 (loguru)
│   └── logger.py           # 日志格式常量
├── middleware/
│   ├── hash/
│   │   └── hash.py         # SHA256 哈希工具
│   └── db/
│       ├── __init__.py     # 数据库连接 (SQLite / PostgreSQL)
│       ├── tts_service.py  # 业务逻辑服务层
│       └── models/
│           ├── base.py     # SQLAlchemy Base
│           ├── voice.py    # 音色表模型
│           ├── session.py  # 会话表模型
│           └── record.py   # 生成记录表模型
├── upload_audio/           # 上传的参考音频目录
├── output_dir/             # 生成的音频输出目录
├── data/                   # SQLite 数据库文件目录 (自动创建)
└── logs/                   # 日志文件目录 (自动创建)
```

## 环境变量说明

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `DATABASE_URL` | `sqlite:///data/tts.db` | 数据库连接串，不配置则用 SQLite |
| `COSYVOICE_MODEL_PATH` | _(空=自动下载)_ | CosyVoice2 模型本地路径 |
| `COSYVOICE_AUTO_DOWNLOAD` | `true` | 是否自动下载模型 |
| `COSYVOICE_MODEL_REPO` | `FunAudioLLM/CosyVoice2-0.5B` | HuggingFace 模型仓库 |
| `COSYVOICE_SOURCE_DIR` | `third_party/CosyVoice` | CosyVoice 源码目录 |
| `COSYVOICE_USE_INSTRUCT2` | `false` | 是否使用 instruct2 模式 |
| `COSYVOICE_TRIM_LEADING_MS` | `80` | 裁剪首段杂音毫秒数 |
| `COSYVOICE_FADE_IN_MS` | `12` | 首段淡入毫秒数 |

## 使用流程

1. **上传音色**：在「音色管理」Tab 上传 5-15 秒的参考音频
2. **创建会话**：点击左侧「+ 新建会话」
3. **生成语音**：在「TTS 生成」Tab 选择音色、输入文本、点击生成
4. **音色迁移**：在「音色迁移」Tab 将已有会话的记录迁移到新音色

## 数据库

- **SQLite（默认）**：无需安装，数据存储在 `data/tts.db`
- **PostgreSQL**：安装时加 `uv sync --extra postgres`，然后设置 `DATABASE_URL`

## License

MIT
