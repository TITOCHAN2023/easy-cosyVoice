import inspect
import os
import platform
import subprocess
import sys
import types
from dataclasses import dataclass
from typing import Optional

import torch
from pydub import AudioSegment
from pydub.silence import detect_nonsilent

from logger import logger

# ── GPU / Device 自动检测 ─────────────────────────────────────

VALID_DEVICES = ("cuda", "mps", "directml", "cpu")

_detected_device: Optional[str] = None


def detect_device() -> str:
    """
    自动检测可用 GPU 类型，返回 'cuda' | 'mps' | 'directml' | 'cpu'。
    可通过环境变量 DEVICE=cuda/mps/directml/cpu 手动覆盖。
    """
    global _detected_device
    if _detected_device is not None:
        return _detected_device

    override = os.getenv("DEVICE", "auto").strip().lower()
    if override in VALID_DEVICES:
        _detected_device = override
        logger.info(f"使用手动指定设备: {override}")
        return _detected_device

    # NVIDIA CUDA
    if torch.cuda.is_available():
        try:
            gpu_name = torch.cuda.get_device_name(0)
            vram_mb = torch.cuda.get_device_properties(0).total_mem // (1024 * 1024)
            logger.info(f"检测到 NVIDIA GPU: {gpu_name} ({vram_mb} MB)")
        except Exception:
            logger.info("检测到 NVIDIA CUDA 可用")
        _detected_device = "cuda"
        return _detected_device

    # Apple MPS (M1/M2/M3/M4)
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        logger.info("检测到 Apple Silicon (MPS)")
        _detected_device = "mps"
        return _detected_device

    # AMD DirectML (Windows)
    if platform.system() == "Windows":
        try:
            import onnxruntime as _ort
            if "DmlExecutionProvider" in _ort.get_available_providers():
                logger.info("检测到 AMD GPU (DirectML)")
                _detected_device = "directml"
                return _detected_device
        except ImportError:
            pass

    logger.info("未检测到 GPU 加速设备，使用 CPU 模式")
    _detected_device = "cpu"
    return _detected_device


def get_torch_device() -> torch.device:
    dev = detect_device()
    if dev == "cuda":
        return torch.device("cuda")
    if dev == "mps":
        return torch.device("mps")
    return torch.device("cpu")


def get_onnx_providers() -> list[str]:
    dev = detect_device()
    if dev == "cuda":
        return ["CUDAExecutionProvider", "CPUExecutionProvider"]
    if dev == "directml":
        return ["DmlExecutionProvider", "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


def _str_to_bool(raw: Optional[str], default: bool = False) -> bool:
    if raw is None:
        return default
    key = str(raw).strip().lower()
    if key in ("1", "true", "yes", "y", "on"):
        return True
    if key in ("0", "false", "no", "n", "off"):
        return False
    return default


def get_backend_name() -> str:
    return "cosyvoice2"


def _parse_speed(speed: Optional[str]) -> float:
    try:
        if speed is None or str(speed).strip() == "":
            return 1.0
        speed_val = float(speed)
    except Exception:
        return 1.0
    return max(0.5, min(2.0, speed_val))


def _parse_int_env(name: str, default: int) -> int:
    try:
        raw = os.getenv(name, str(default)).strip()
        return int(raw)
    except Exception:
        return default


def _change_audio_speed_inplace(wav_path: str, speed: float) -> None:
    if abs(speed - 1.0) < 1e-3:
        return
    audio = AudioSegment.from_wav(wav_path)
    if speed > 1.0:
        audio = audio.speedup(playback_speed=speed)
    else:
        adjusted = audio._spawn(audio.raw_data, overrides={"frame_rate": int(audio.frame_rate * speed)})
        audio = adjusted.set_frame_rate(audio.frame_rate)
    audio.export(wav_path, format="wav")


@dataclass
class GenerateOptions:
    speed: float = 1.0
    style: str = ""
    emotion: str = ""
    prompt_text: str = ""
    seed: int = -1


class CosyVoice2Backend:
    name = "cosyvoice2"

    def __init__(self) -> None:
        self.model = None
        self.sample_rate = 22050

    @staticmethod
    def _is_dir_populated(path: str) -> bool:
        if not os.path.isdir(path):
            return False
        entries = [e for e in os.listdir(path) if e != ".git"]
        return len(entries) > 0

    def _ensure_matcha_tts(self, source_dir: str) -> None:
        """确保 Matcha-TTS 子模块可用；子模块失败时回退到直接 clone。"""
        matcha_dir = os.path.join(source_dir, "third_party", "Matcha-TTS")
        matcha_origin = "https://github.com/shivammehta25/Matcha-TTS.git"
        matcha_mirror = os.getenv("MATCHA_TTS_REPO", "").strip()

        if self._is_dir_populated(matcha_dir):
            return

        logger.info("Matcha-TTS 子模块缺失或为空，尝试修复...")

        # 尝试 git submodule
        try:
            subprocess.run(
                ["git", "submodule", "update", "--init", "--recursive"],
                cwd=source_dir, check=True, capture_output=True, text=True,
            )
        except Exception as e:
            logger.warning(f"git submodule update 失败: {e}")

        if self._is_dir_populated(matcha_dir):
            logger.info("Matcha-TTS 子模块修复成功")
            return

        # submodule 失败，回退：清理后直接 clone
        import shutil
        git_modules_matcha = os.path.join(source_dir, ".git", "modules", "third_party", "Matcha-TTS")
        for cleanup_path in (matcha_dir, git_modules_matcha):
            if os.path.exists(cleanup_path):
                shutil.rmtree(cleanup_path, ignore_errors=True)

        repos_to_try = []
        if matcha_mirror:
            repos_to_try.append(matcha_mirror)
        repos_to_try.append(matcha_origin)
        repos_to_try.append(f"https://ghfast.top/{matcha_origin}")

        last_err = None
        for repo_url in repos_to_try:
            logger.info(f"尝试 clone Matcha-TTS: {repo_url}")
            try:
                subprocess.run(
                    ["git", "clone", "--depth", "1", repo_url, matcha_dir],
                    check=True, capture_output=True, text=True, timeout=60,
                )
                if self._is_dir_populated(matcha_dir):
                    logger.info("Matcha-TTS clone 成功")
                    return
            except Exception as e:
                last_err = e
                logger.warning(f"clone 失败 ({repo_url}): {e}")
                if os.path.exists(matcha_dir):
                    shutil.rmtree(matcha_dir, ignore_errors=True)

        raise RuntimeError(
            f"Matcha-TTS 获取失败。请手动执行:\n"
            f"  git clone {matcha_origin} {matcha_dir}\n"
            f"或设置环境变量 MATCHA_TTS_REPO 指向可访问的镜像地址。\n"
            f"最后一次错误: {last_err}"
        )

    def _resolve_source_path(self) -> str:
        source_dir = os.getenv("COSYVOICE_SOURCE_DIR", os.path.join("third_party", "CosyVoice")).strip()
        auto_clone = _str_to_bool(os.getenv("COSYVOICE_AUTO_CLONE_SOURCE", "true"), default=True)
        source_repo = os.getenv("COSYVOICE_SOURCE_REPO", "https://github.com/FunAudioLLM/CosyVoice.git").strip()

        if os.path.exists(source_dir):
            self._ensure_matcha_tts(source_dir)
            return source_dir

        if not auto_clone:
            raise ValueError(f"未找到 CosyVoice 源码目录: {source_dir}")

        os.makedirs(os.path.dirname(source_dir) or ".", exist_ok=True)
        logger.info(f"开始克隆 CosyVoice 源码: {source_repo}")
        try:
            subprocess.run(["git", "clone", source_repo, source_dir], check=True, capture_output=True, text=True)
        except Exception as e:
            raise RuntimeError(f"克隆 CosyVoice 源码失败: {e}") from e
        logger.info(f"CosyVoice 源码克隆完成: {source_dir}")
        self._ensure_matcha_tts(source_dir)
        return source_dir

    def _resolve_model_path(self) -> str:
        model_path = os.getenv("COSYVOICE_MODEL_PATH", "").strip()
        if model_path:
            return model_path

        auto_download = _str_to_bool(os.getenv("COSYVOICE_AUTO_DOWNLOAD", "true"), default=True)
        if not auto_download:
            raise ValueError("缺少 COSYVOICE_MODEL_PATH，且 COSYVOICE_AUTO_DOWNLOAD=false")

        model_repo = os.getenv("COSYVOICE_MODEL_REPO", "FunAudioLLM/CosyVoice2-0.5B").strip()
        cache_root = os.getenv("COSYVOICE_CACHE_DIR", os.path.join("models", "cosyvoice2")).strip()
        local_dir = os.path.join(cache_root, model_repo.replace("/", "--"))
        os.makedirs(local_dir, exist_ok=True)

        if os.path.exists(local_dir) and len(os.listdir(local_dir)) > 0:
            logger.info(f"命中本地 CosyVoice2 缓存: {local_dir}")
            return local_dir

        try:
            from huggingface_hub import snapshot_download
        except ImportError as e:
            raise ImportError("需要 huggingface_hub 才能自动下载 CosyVoice2 模型") from e

        logger.info(f"开始下载 CosyVoice2 模型: {model_repo}")
        downloaded_dir = snapshot_download(repo_id=model_repo, local_dir=local_dir)
        logger.info(f"CosyVoice2 模型下载完成: {downloaded_dir}")
        return downloaded_dir

    def init(self) -> None:
        device = detect_device()
        if device not in ("cuda",):
            logger.warning(
                f"当前设备: {device} — CosyVoice2 主要针对 NVIDIA CUDA 优化，"
                f"非 CUDA 设备将回退到 CPU 推理，速度可能较慢"
            )

        model_path = self._resolve_model_path()
        source_path = self._resolve_source_path()
        matcha_path = os.path.join(source_path, "third_party", "Matcha-TTS")

        for p in (matcha_path, source_path):
            if os.path.exists(p) and p not in sys.path:
                sys.path.insert(0, p)

        try:
            import pyworld  # noqa: F401
        except Exception as e:
            logger.warning(f"pyworld 不可用，注入兼容占位模块: {e}")
            fallback = types.ModuleType("pyworld")

            def _missing_pyworld(*args, **kwargs):
                raise RuntimeError("pyworld 不可用，请安装与 numpy 匹配的版本。")

            for fn in ("harvest", "cheaptrick", "d4c", "stonemask", "synthesize"):
                setattr(fallback, fn, _missing_pyworld)
            sys.modules["pyworld"] = fallback

        try:
            from cosyvoice.cli.cosyvoice import CosyVoice2
        except ImportError as e:
            self._diagnose_import_error(e, source_path, matcha_path)
            raise

        self.model = CosyVoice2(model_path)
        self.sample_rate = getattr(self.model, "sample_rate", 22050)
        logger.info(f"CosyVoice2 模型加载成功 [device={device}]: {model_path}")

    def _diagnose_import_error(self, error: ImportError, source_path: str, matcha_path: str) -> None:
        """分析 CosyVoice 导入失败的具体原因并给出针对性提示。"""
        hints = []
        err_msg = str(error)

        if not self._is_dir_populated(matcha_path):
            hints.append(
                f"Matcha-TTS 目录为空或不存在: {matcha_path}\n"
                f"  → 手动修复: git clone https://github.com/shivammehta25/Matcha-TTS.git {matcha_path}"
            )

        if source_path not in sys.path:
            hints.append(f"CosyVoice 源码路径未加入 sys.path: {source_path}")

        missing_modules = []
        for mod_name in ("inflect", "onnxruntime", "whisper", "einops", "conformer", "hyperpyyaml", "torchdiffeq"):
            try:
                __import__(mod_name)
            except ImportError:
                missing_modules.append(mod_name)
        if missing_modules:
            hints.append(f"缺少 Python 依赖: {', '.join(missing_modules)}")

        detail = "\n".join(f"  [{i+1}] {h}" for i, h in enumerate(hints)) if hints else f"  原始错误: {err_msg}"
        logger.error(f"CosyVoice 导入失败，诊断结果:\n{detail}")

    def _load_prompt_audio(self, ref_file: str):
        import torchaudio

        speech, sr = torchaudio.load(ref_file)
        if speech.shape[0] > 1:
            speech = torch.mean(speech, dim=0, keepdim=True)
        if sr != 16000:
            speech = torchaudio.functional.resample(speech, sr, 16000)
        return speech

    def _result_iter_to_wav(self, result_iter, file_wave: str) -> None:
        import torchaudio

        tensors = []
        for item in result_iter:
            speech = item.get("tts_speech")
            if speech is None:
                continue
            if isinstance(speech, torch.Tensor):
                tensor = speech.detach().cpu()
            else:
                tensor = torch.tensor(speech)
            if tensor.ndim == 1:
                tensor = tensor.unsqueeze(0)
            tensors.append(tensor)

        if not tensors:
            raise RuntimeError("CosyVoice2 未返回可用音频")
        merged = torch.cat(tensors, dim=1)
        torchaudio.save(file_wave, merged, self.sample_rate)

    def _cleanup_leading_artifact(self, wav_path: str) -> None:
        """清理首段 click/pop 杂音"""
        trim_ms = max(0, _parse_int_env("COSYVOICE_TRIM_LEADING_MS", 80))
        fade_in_ms = max(0, _parse_int_env("COSYVOICE_FADE_IN_MS", 12))
        max_trim_ms = max(trim_ms, _parse_int_env("COSYVOICE_MAX_AUTO_TRIM_MS", 220))
        if trim_ms == 0 and fade_in_ms == 0:
            return

        audio = AudioSegment.from_wav(wav_path)
        if len(audio) == 0:
            return

        auto_trim = 0
        try:
            nonsilent = detect_nonsilent(
                audio, min_silence_len=30,
                silence_thresh=audio.dBFS - 22 if audio.dBFS != float("-inf") else -40,
            )
            if nonsilent:
                auto_trim = max(0, min(nonsilent[0][0], max_trim_ms))
        except Exception as e:
            logger.warning(f"首段静音检测失败，使用固定裁剪: {e}")

        final_trim = max(trim_ms, auto_trim)
        if final_trim > 0 and final_trim < len(audio):
            audio = audio[final_trim:]
        if fade_in_ms > 0:
            audio = audio.fade_in(min(fade_in_ms, len(audio)))
        audio.export(wav_path, format="wav")

    def generate(self, ref_file: str, gen_text: str, file_wave: str, file_spec: str, options: GenerateOptions) -> None:
        if self.model is None:
            self.init()

        prompt_wav = ref_file
        prompt_text = options.prompt_text or os.getenv("COSYVOICE_PROMPT_TEXT_DEFAULT", "")
        instruct_text = " ".join([t for t in [options.style, options.emotion] if t]).strip()
        use_instruct2 = _str_to_bool(os.getenv("COSYVOICE_USE_INSTRUCT2", "false"), default=False)

        def _call_with_supported_kwargs(method, **kwargs):
            sig = inspect.signature(method)
            accepted = {k: v for k, v in kwargs.items() if k in sig.parameters}
            return method(**accepted)

        if instruct_text and use_instruct2 and hasattr(self.model, "inference_instruct2"):
            result = _call_with_supported_kwargs(
                self.model.inference_instruct2,
                tts_text=gen_text, instruct_text=instruct_text,
                prompt_wav=prompt_wav, stream=False, speed=1.0,
            )
            self._result_iter_to_wav(result, file_wave)
        elif prompt_text and hasattr(self.model, "inference_zero_shot"):
            result = _call_with_supported_kwargs(
                self.model.inference_zero_shot,
                tts_text=gen_text, prompt_text=prompt_text,
                prompt_wav=prompt_wav, stream=False, speed=1.0,
            )
            self._result_iter_to_wav(result, file_wave)
        elif hasattr(self.model, "inference_cross_lingual"):
            if instruct_text and not use_instruct2:
                logger.info("检测到 style/emotion，但 COSYVOICE_USE_INSTRUCT2=false，已忽略 instruct2。")
            result = _call_with_supported_kwargs(
                self.model.inference_cross_lingual,
                tts_text=gen_text, prompt_wav=prompt_wav, stream=False, speed=1.0,
            )
            self._result_iter_to_wav(result, file_wave)
        else:
            raise RuntimeError("CosyVoice2 接口与适配层不匹配，请检查版本。")

        self._cleanup_leading_artifact(file_wave)
        _change_audio_speed_inplace(file_wave, options.speed)


def build_tts_backend() -> CosyVoice2Backend:
    model = CosyVoice2Backend()
    model.init()
    return model


def make_generate_options(speed=None, style=None, emotion=None, prompt_text=None) -> GenerateOptions:
    return GenerateOptions(
        speed=_parse_speed(speed),
        style=(style or "").strip(),
        emotion=(emotion or "").strip(),
        prompt_text=(prompt_text or "").strip(),
    )
