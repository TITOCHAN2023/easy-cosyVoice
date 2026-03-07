# Easy CosyVoice

A ready-to-use CosyVoice2 TTS (Text-to-Speech) web application built with Streamlit.

## Features

- **CosyVoice2 Backend** — Zero-shot / cross-lingual / instruct2 inference modes
- **Voice Management** — Upload reference audio, rename, edit prompt text, replace audio, delete
- **Session Management** — Multi-session isolation with persistent history
- **Voice Migration** — Batch re-generate all records from one session with a different voice
- **Smart Caching** — Automatic cache hit for identical parameters, skip redundant generation
- **Text Preprocessing** — Number-to-Chinese conversion, quoted content extraction, CosyVoice expression tag injection
- **Auto GPU Detection** — Automatically detects NVIDIA CUDA, AMD DirectML, Apple MPS, or CPU fallback
- **Zero-Config Database** — SQLite by default (no setup needed); PostgreSQL also supported

## Quick Start

### 1. Install uv (if not installed)

```bash
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# Linux / macOS
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2. Clone & Run

```bash
git clone https://github.com/TITOCHAN2023/easy-cosyVoice.git
cd easy-cosyVoice
cp .env.example .env

# Windows
run.bat

# Linux / macOS
chmod +x run.sh && ./run.sh
```

The startup script will automatically:
1. Detect your GPU type (NVIDIA / AMD / Apple Silicon / CPU)
2. Install the correct dependencies (`onnxruntime-gpu`, `onnxruntime-directml`, or `onnxruntime`)
3. Launch the Streamlit app on port `16342`

### Manual Setup (Alternative)

```bash
# NVIDIA GPU
uv sync --extra nvidia

# AMD GPU (DirectML)
uv sync --extra amd

# Apple Silicon / CPU
uv sync --extra cpu

# PostgreSQL support
uv sync --extra postgres

# Start the app
uv run streamlit run app.py --server.port 16342
```

### 3. Configure (Optional)

Edit `.env` to customize settings:

```bash
cp .env.example .env
```

Default configuration works out of the box (SQLite + auto model download).

## Project Structure

```
easy-cosyVoice/
├── app.py                  # Streamlit main application
├── tts_backends.py         # CosyVoice2 backend adapter + GPU detection
├── pyproject.toml          # uv project config & dependencies
├── run.bat / run.sh        # One-click startup scripts (auto GPU detection)
├── .env.example            # Environment variable template
├── .streamlit/
│   └── config.toml         # Streamlit theme config
├── logger/
│   ├── __init__.py         # Logger initialization (loguru)
│   └── logger.py           # Log format constants
├── middleware/
│   ├── hash/
│   │   └── hash.py         # SHA256 hash utility
│   └── db/
│       ├── __init__.py     # Database connection (SQLite / PostgreSQL)
│       ├── tts_service.py  # Business logic service layer
│       └── models/
│           ├── base.py     # SQLAlchemy Base
│           ├── voice.py    # Voice table model
│           ├── session.py  # Session table model
│           └── record.py   # Generation record table model
├── third_party/
│   └── CosyVoice/          # CosyVoice source (auto-cloned)
├── upload_audio/            # Uploaded reference audio
├── output_dir/              # Generated audio output
├── data/                    # SQLite database (auto-created)
└── logs/                    # Log files (auto-created)
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `STREAMLIT_PORT` | `16342` | Streamlit server port |
| `DEVICE` | `auto` | Device selection: `auto`, `cuda`, `mps`, `directml`, `cpu` |
| `DATABASE_URL` | `sqlite:///data/tts.db` | Database connection string |
| `COSYVOICE_MODEL_PATH` | _(empty=auto download)_ | Local path to CosyVoice2 model |
| `COSYVOICE_AUTO_DOWNLOAD` | `true` | Auto-download model from HuggingFace |
| `COSYVOICE_MODEL_REPO` | `FunAudioLLM/CosyVoice2-0.5B` | HuggingFace model repo ID |
| `COSYVOICE_SOURCE_DIR` | `third_party/CosyVoice` | CosyVoice source directory |
| `COSYVOICE_USE_INSTRUCT2` | `false` | Enable instruct2 inference mode |
| `COSYVOICE_TRIM_LEADING_MS` | `80` | Trim leading artifact (ms) |
| `COSYVOICE_FADE_IN_MS` | `12` | Fade-in duration (ms) |
| `MATCHA_TTS_REPO` | _(empty)_ | Custom Matcha-TTS repo URL (for mirrors) |

## GPU Support

| GPU | Device | Acceleration | Install Extra |
|-----|--------|-------------|---------------|
| NVIDIA (CUDA) | `cuda` | Full GPU acceleration | `--extra nvidia` |
| AMD (Windows) | `directml` | DirectML acceleration | `--extra amd` |
| Apple Silicon | `mps` | MPS acceleration | `--extra apple` |
| CPU only | `cpu` | No acceleration | `--extra cpu` |

> CosyVoice2 is primarily optimized for NVIDIA CUDA. Non-CUDA devices will fall back to CPU inference with reduced performance.

## Usage

1. **Upload Voice** — Go to the "Voice Management" tab, upload a 5-15s reference audio
2. **Create Session** — Click "+ New Session" in the sidebar
3. **Generate Speech** — In the "TTS Generation" tab, select a voice, enter text, click generate
4. **Voice Migration** — In the "Voice Migration" tab, re-generate all records with a different voice

## Database

- **SQLite (default)** — No setup required, data stored in `data/tts.db`
- **PostgreSQL** — Install with `uv sync --extra postgres`, then set `DATABASE_URL`

## License

MIT
