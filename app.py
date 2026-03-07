import streamlit as st
import streamlit.components.v1 as components
import os
import re
import cn2an
import time
import uuid
from datetime import datetime
from pydub import AudioSegment
from dotenv import load_dotenv

from logger import logger
from middleware.hash.hash import hash_string
from tts_backends import build_tts_backend, get_backend_name, make_generate_options

load_dotenv()

TTS_BACKEND = "cosyvoice2"
UPLOAD_DIR = "upload_audio"
ORIGIN_AUDIO_DIR = "origin_audio"
OUTPUT_DIR = "output_dir"

EMOTION_OPTIONS = [
    "开心", "严肃", "温柔", "激动", "自信", "鄙视", "鄙夷", "嘲讽", "疑惑", "惊恐", "平静", 
    "悲伤", "愤怒", "傲娇", "妩媚", "冷淡", "紧张", "自定义...",
]
STYLE_OPTIONS = [
    "对话感", "旁白", "讲故事", "角色扮演",
    "新闻播报", "轻声细语", "正式演讲", "自定义...",
]

try:
    from middleware.db.tts_service import tts_service
    DB_AVAILABLE = True
except ImportError as e:
    st.error(f"数据库服务不可用: {e}")
    DB_AVAILABLE = False


# ── TTS 后端 ───────────────────────────────────────────────────

@st.cache_resource
def get_tts_backend():
    logger.info("正在初始化 TTS 后端...")
    backend = build_tts_backend()
    logger.info(f"TTS 后端初始化完成: {get_backend_name()}")
    return backend


# ── 文本预处理 ─────────────────────────────────────────────────

def preprocess_text(text: str, extract_quote_only: bool = False, preserve_punctuation: bool = False) -> str:
    if extract_quote_only:
        quote_pattern = r'[""""]([^""""]*?)[""""]'
        quote_matches = re.findall(quote_pattern, text)
        if quote_matches:
            text = "。".join(quote_matches)
            logger.info(f"提取引号内容: {text}")
    text = re.sub(r'\(.*?\)', '', text)
    if not preserve_punctuation:
        text = re.sub(r'[^\u4e00-\u9fff0-9a-zA-Z？！。,,?!\s]', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    try:
        text = cn2an.transform(text, "an2cn")
    except Exception as e:
        logger.warning(f"数字转中文失败: {e}")
    return text.strip()


def smart_split_text(text: str, limit: int = 100) -> list:
    if len(text) <= limit:
        return [text]
    tokens = re.split(r'(\s+|[。？！?!,，；;])', text)
    chunks, current = [], ""
    for token in tokens:
        if not token:
            continue
        candidate = f"{current}{token}"
        if len(candidate) <= limit:
            current = candidate
            continue
        if current.strip():
            chunks.append(current.strip())
            current = token.strip()
        else:
            current = token.strip()
        while len(current) > limit:
            chunks.append(current[:limit])
            current = current[limit:]
    if current.strip():
        chunks.append(current.strip())
    return [c for c in chunks if c]


def apply_cosyvoice_expression_tags(text: str) -> str:
    if not text:
        return text
    text = re.sub(r'(\.\.\.+|……+|…+|——+|--+|—+)', '<breath></breath>', text)
    laughter_pattern = re.compile(r'(哈哈+|呵呵+|嘻嘻+|haha+|hehe+|lol+)', re.IGNORECASE)
    text = laughter_pattern.sub(lambda m: f"<laughter>{m.group(1)}</laughter>", text)
    parts = re.split(r'([。.!！？])', text)
    rebuilt, idx = [], 0
    while idx < len(parts):
        sentence = parts[idx]
        punct = parts[idx + 1] if idx + 1 < len(parts) else ""
        if punct:
            s = f"{sentence}{punct}"
            if punct in ("!", "！"):
                s = f"<strong>{s}</strong>"
            if punct in (".", "。"):
                s = f"{s}<breath></breath>"
            rebuilt.append(s)
            idx += 2
        else:
            rebuilt.append(sentence)
            idx += 1
    return "".join(rebuilt)


# ── 音频生成 ───────────────────────────────────────────────────

def generate_audio_direct(voice_name, content, speed, style, emotion, prompt_text, quote_only, force_regen=False):
    backend_name = get_backend_name()
    voice = tts_service.get_voice_by_name(voice_name)
    if not voice:
        return False, None, "音色不存在", 0, ""
    ref_file = voice["position"]
    if not os.path.isabs(ref_file):
        ref_file = os.path.abspath(ref_file)
    if not os.path.exists(ref_file):
        return False, None, f"参考音频文件不存在: {ref_file}", 0, ""

    preserve_punctuation = backend_name == "cosyvoice2"
    processed = preprocess_text(content, extract_quote_only=quote_only, preserve_punctuation=preserve_punctuation)
    if backend_name == "cosyvoice2":
        processed = apply_cosyvoice_expression_tags(processed)

    cache_key = f"{voice_name}|{processed}|{speed}|{style}|{emotion}|{prompt_text}|{backend_name}"
    cache_hash = hash_string(cache_key)
    if not force_regen:
        cached = tts_service.find_cached_record(cache_hash)
        if cached and cached.get("audio_file_path") and os.path.exists(cached["audio_file_path"]):
            logger.info(f"命中缓存: {cached['audio_file_path']}")
            return True, cached["audio_file_path"], "", 0, cache_hash

    content_chunks = [processed]
    start_time = time.time()
    out_dir = os.path.join(OUTPUT_DIR, voice_name)
    os.makedirs(out_dir, exist_ok=True)
    tts_backend = get_tts_backend()
    gen_options = make_generate_options(speed=speed, style=style, emotion=emotion, prompt_text=prompt_text)
    segment_files = []
    for idx, chunk in enumerate(content_chunks):
        name = f"{voice_name}_{int(time.time())}_{idx}"
        wav_path = os.path.join(out_dir, f"{name}.wav")
        spec_path = os.path.join(out_dir, f"{name}.png")
        tts_backend.generate(ref_file=ref_file, gen_text=chunk, file_wave=wav_path, file_spec=spec_path, options=gen_options)
        logger.info(f"分段音频生成完成: {wav_path}")
        segment_files.append(wav_path)
    merged_audio = AudioSegment.empty()
    for fp in segment_files:
        merged_audio += AudioSegment.from_wav(fp)
    merged_name = f"{voice_name}_{int(time.time())}_merged"
    merged_path = os.path.abspath(os.path.join(out_dir, f"{merged_name}.wav"))
    merged_audio.export(merged_path, format="wav")
    logger.info(f"合并音频完成: {merged_path}")
    for fp in segment_files:
        try:
            os.remove(fp)
            spec_fp = fp.replace(".wav", ".png")
            if os.path.exists(spec_fp):
                os.remove(spec_fp)
        except OSError:
            pass
    generate_time = time.time() - start_time
    return True, merged_path, "", generate_time, cache_hash


def run_tts_and_update_record(record_id, voice_name, content, speed, style, emotion, prompt_text, quote_only, force_regen=False):
    ok, file_path, error_msg, gen_time, content_hash = generate_audio_direct(
        voice_name=voice_name, content=content, speed=speed, style=style,
        emotion=emotion, prompt_text=prompt_text, quote_only=quote_only, force_regen=force_regen,
    )
    if ok:
        file_size = os.path.getsize(file_path) if file_path and os.path.exists(file_path) else None
        if record_id:
            tts_service.update_record(record_id=record_id, audio_file_path=file_path, generate_status="success",
                                      generate_time=round(gen_time, 2), content_hash=content_hash, file_size=file_size)
        return True, file_path, "", gen_time
    if record_id:
        tts_service.update_record(record_id=record_id, generate_status="failed", error_message=error_msg, generate_time=round(gen_time, 2))
    return False, None, error_msg, gen_time


# ── 会话状态 ───────────────────────────────────────────────────

def init_session_state():
    defaults = {
        "current_session_id": None,
        "user_id": "anonymous",
        "text_input_counter": 0,
        "should_clear_text": False,
        "migration_in_progress": False,
        "migration_source_session": None,
        "migration_new_voice": None,
        "migration_quote_only": False,
        "migration_keep_original_params": True,
        "migration_speed": 1.0,
        "migration_style": "",
        "migration_emotion": "",
        "migration_prompt_text": "",
        "sequential_play_mode": False,
        "current_play_index": 0,
        "prompt_text_source_voice": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


# ── 会话管理 ───────────────────────────────────────────────────

def create_new_session():
    if not DB_AVAILABLE:
        st.error("数据库不可用")
        return None
    session_id = str(uuid.uuid4())
    session_name = f"TTS会话 {datetime.now().strftime('%m-%d %H:%M')}"
    if tts_service.create_session(session_id=session_id, session_name=session_name, user_id=st.session_state.user_id):
        st.session_state.current_session_id = session_id
        return session_id
    st.error("创建会话失败")
    return None


def normalize_migration_session_base_name(session_name: str) -> str:
    if not session_name:
        return "TTS会话"
    base = session_name.strip()
    pattern = re.compile(r'\s*-\s*[^-]+?音色迁移\s*$')
    while True:
        new_base = pattern.sub("", base).strip()
        if new_base == base:
            break
        base = new_base
    return base or "TTS会话"


def create_voice_migration_session(source_session_id, new_voice_name):
    if not DB_AVAILABLE:
        st.error("数据库不可用")
        return None
    source_session = tts_service.get_session(source_session_id)
    if not source_session:
        st.error("源会话不存在")
        return None
    migration_session_id = str(uuid.uuid4())
    base_name = normalize_migration_session_base_name(source_session["session_name"])
    migration_name = f"{base_name} - {new_voice_name}音色迁移"
    if tts_service.create_session(
        session_id=migration_session_id, session_name=migration_name,
        user_id=st.session_state.user_id,
        description=f"从会话{source_session['session_name']}迁移到{new_voice_name}音色",
    ):
        return migration_session_id
    st.error("创建迁移会话失败")
    return None


# ── 重生成 ─────────────────────────────────────────────────────

def regenerate_history_record(record: dict, rerun_on_success=True, show_success=True, use_spinner=True) -> bool:
    if not DB_AVAILABLE or not st.session_state.current_session_id:
        st.error("数据库/会话不可用")
        return False
    voice_name = record.get("voice_name", "")
    input_text = record.get("input_text", "")
    quote_only = bool(record.get("quote_only", False))
    speed = str(record.get("speed") or "1.0")
    style = record.get("style") or ""
    emotion = record.get("emotion") or ""
    prompt_text = record.get("prompt_text") or ""
    new_record_id = tts_service.create_record(
        session_id=st.session_state.current_session_id, voice_name=voice_name, input_text=input_text,
        generate_status="pending", speed=speed, style=style, emotion=emotion,
        prompt_text=prompt_text, quote_only=quote_only, backend_name=TTS_BACKEND,
    )
    if not new_record_id:
        st.error("创建重生成记录失败")
        return False

    def _run():
        try:
            ok, _, error_msg, _ = run_tts_and_update_record(
                record_id=new_record_id, voice_name=voice_name, content=input_text,
                speed=speed, style=style, emotion=emotion, prompt_text=prompt_text,
                quote_only=quote_only, force_regen=True,
            )
            if ok:
                if show_success:
                    st.success("重生成成功（已忽略缓存）")
                if rerun_on_success:
                    st.rerun()
                return True
            st.error(f"重生成失败: {error_msg}")
            return False
        except Exception as e:
            tts_service.update_record(record_id=new_record_id, generate_status="failed", error_message=str(e))
            st.error(f"重生成异常: {e}")
            return False

    if use_spinner:
        with st.spinner("正在重生成..."):
            return _run()
    return _run()


def regenerate_history_records_batch(records: list):
    if not records:
        st.warning("请选择至少一条记录")
        return
    progress_bar = st.progress(0)
    status_text = st.empty()
    success_count, failed_count = 0, 0
    total = len(records)
    for idx, record in enumerate(records):
        status_text.text(f"批量重生成中：{idx + 1}/{total}")
        ok = regenerate_history_record(record, rerun_on_success=False, show_success=False, use_spinner=False)
        if ok:
            success_count += 1
        else:
            failed_count += 1
        progress_bar.progress((idx + 1) / total)
    status_text.text(f"批量重生成完成：成功 {success_count}，失败 {failed_count}")
    st.success(f"批量重生成完成：成功 {success_count}，失败 {failed_count}")
    st.rerun()


# ── 辅助控件 ───────────────────────────────────────────────────

def _selectbox_with_custom(label, options, key_prefix, default_value="", use_sidebar=False):
    widget = st.sidebar if use_sidebar else st
    idx = 0
    if default_value:
        try:
            idx = options.index(default_value)
        except ValueError:
            idx = options.index("自定义...") if "自定义..." in options else 0
    choice = widget.selectbox(label, options, index=idx, key=f"{key_prefix}_sel")
    if choice == "自定义...":
        return widget.text_input(f"自定义{label}", key=f"{key_prefix}_custom", value=default_value if default_value not in options else "")
    if choice == "（不设置）":
        return ""
    return choice


def _play_audio_from_path(file_path: str, autoplay: bool = False):
    if file_path and os.path.exists(file_path):
        st.audio(file_path, autoplay=autoplay)
    elif file_path:
        st.warning(f"音频文件不存在: {file_path}")


TARGET_DBFS = -20.0


def normalize_audio_loudness(file_path: str, target_dbfs: float = TARGET_DBFS) -> None:
    audio = AudioSegment.from_file(file_path)
    current_dbfs = audio.dBFS
    if current_dbfs == float('-inf'):
        logger.warning(f"音频文件为静音，跳过响度归一化: {file_path}")
        return
    gain = target_dbfs - current_dbfs
    normalized = audio.apply_gain(gain)
    normalized.export(file_path, format=os.path.splitext(file_path)[1].lstrip('.'))
    logger.info(f"响度归一化完成: {file_path} ({current_dbfs:.1f} dBFS -> {target_dbfs:.1f} dBFS, gain: {gain:+.1f} dB)")


def _scroll_to_bottom():
    components.html(
        """<script>
        const main = window.parent.document.querySelector('section.main');
        if (main) { main.scrollTop = main.scrollHeight; }
        </script>""",
        height=0,
    )


# ── 侧栏：会话管理 ────────────────────────────────────────────

_SESSION_PAGE_SIZE = 10


def sidebar():
    st.sidebar.title("Easy TTS")

    if st.sidebar.button("+ 新建会话", key="new_session", use_container_width=True):
        create_new_session()
        st.rerun()

    if "sidebar_session_show_count" not in st.session_state:
        st.session_state.sidebar_session_show_count = _SESSION_PAGE_SIZE

    if DB_AVAILABLE:
        sessions = tts_service.get_user_sessions(user_id=st.session_state.user_id, limit=200)
        if sessions:
            show_count = st.session_state.sidebar_session_show_count
            visible = sessions[:show_count]

            for s in visible:
                sid = s["session_id"]
                is_current = sid == st.session_state.current_session_id
                label = s["session_name"]
                time_str = s["create_at"].strftime("%m-%d %H:%M")
                btn_type = "primary" if is_current else "secondary"
                btn_label = f"{label}  ({time_str})"

                if st.sidebar.button(btn_label, key=f"sess_{sid}", use_container_width=True, type=btn_type):
                    if not is_current:
                        st.session_state.current_session_id = sid
                        st.rerun()

            if len(sessions) > show_count:
                remaining = len(sessions) - show_count
                if st.sidebar.button(f"... 展开更多 ({remaining} 条)", key="sess_show_more", use_container_width=True):
                    st.session_state.sidebar_session_show_count = show_count + _SESSION_PAGE_SIZE
                    st.rerun()

        st.sidebar.markdown("---")

        if st.session_state.current_session_id:
            info = tts_service.get_session(st.session_state.current_session_id)
            if info:
                stats = tts_service.get_record_stats(session_id=st.session_state.current_session_id)
                st.sidebar.caption(f"记录 {stats['total_records']} 条 | 成功率 {stats['success_rate']}%")
                if st.sidebar.button("删除当前会话", key="del_current_sess"):
                    tts_service.delete_session(st.session_state.current_session_id)
                    st.session_state.current_session_id = None
                    st.rerun()


# ═══════════════════════════════════════════════════════════════
# Tab 1: TTS 生成
# ═══════════════════════════════════════════════════════════════

def page_tts_generate():
    if not st.session_state.current_session_id and DB_AVAILABLE:
        sessions = tts_service.get_user_sessions(user_id=st.session_state.user_id, limit=1)
        if sessions:
            st.session_state.current_session_id = sessions[0]["session_id"]
        else:
            create_new_session()

    _display_history_section()

    st.markdown("---")
    _generation_form()

    _scroll_to_bottom()


def _display_history_section():
    if not DB_AVAILABLE or not st.session_state.current_session_id:
        return

    records = tts_service.get_session_records(st.session_state.current_session_id)
    if not records:
        st.info("暂无历史记录，请在下方生成音频")
        return

    records.sort(key=lambda x: x["create_at"])

    success_records = [r for r in records if r["generate_status"] == "success" and r.get("audio_file_path")]

    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        st.markdown("### 历史记录")
    with col2:
        if success_records and len(success_records) > 1:
            label = "顺序播放" if not st.session_state.sequential_play_mode else "普通模式"
            if st.button(label):
                st.session_state.sequential_play_mode = not st.session_state.sequential_play_mode
                st.session_state.current_play_index = 0
                st.rerun()
    with col3:
        if st.session_state.sequential_play_mode and success_records:
            st.markdown(f"**{st.session_state.current_play_index + 1}/{len(success_records)}**")

    if success_records:
        with st.expander("批量重生成", expanded=True):
            batch_options = {
                f"#{r['record_id']} | {r['voice_name']} | {r['create_at'].strftime('%m-%d %H:%M:%S')} | {r['input_text'][:24]}{'...' if len(r['input_text']) > 24 else ''}": r
                for r in success_records
            }
            selected_labels = st.multiselect("选择要重生成的记录", options=list(batch_options.keys()), key="batch_regen_selector")
            if st.button("批量重生成所选记录", key="batch_regen_submit"):
                regenerate_history_records_batch([batch_options[l] for l in selected_labels])

    if st.session_state.sequential_play_mode and success_records:
        _display_sequential_play(success_records)
    else:
        _display_normal_history(records)


def _display_sequential_play(success_records):
    if not success_records:
        return
    if st.session_state.current_play_index >= len(success_records):
        st.session_state.current_play_index = len(success_records) - 1
    elif st.session_state.current_play_index < 0:
        st.session_state.current_play_index = 0

    current_record = success_records[st.session_state.current_play_index]
    total_count = len(success_records)
    ci = st.session_state.current_play_index

    st.markdown("---")
    col1, col2, col3, col4, col5 = st.columns([1, 1, 1, 1, 2])
    with col1:
        if st.button("第一个"):
            st.session_state.current_play_index = 0; st.rerun()
    with col2:
        if st.button("上一个") and ci > 0:
            st.session_state.current_play_index = ci - 1; st.rerun()
    with col3:
        if st.button("下一个") and ci < total_count - 1:
            st.session_state.current_play_index = ci + 1; st.rerun()
    with col4:
        if st.button("最后一个"):
            st.session_state.current_play_index = total_count - 1; st.rerun()
    with col5:
        st.markdown(f"**{ci + 1} / {total_count}**")

    st.markdown(f"**正在播放: {current_record['voice_name']}** — {current_record['input_text'][:80]}")
    _play_audio_from_path(current_record.get("audio_file_path"), autoplay=True)

    st.markdown("---")
    for i, record in enumerate(success_records):
        is_current = i == ci
        prefix = ">>> " if is_current else ""
        with st.expander(f"{prefix}{i + 1}. {record['voice_name']} - {record['create_at'].strftime('%m-%d %H:%M:%S')}", expanded=is_current):
            st.markdown(f"{record['input_text'][:120]}{'...' if len(record['input_text']) > 120 else ''}")
            if not is_current:
                _play_audio_from_path(record.get("audio_file_path"))
            else:
                st.caption("(正在上方播放)")
            c1, c2, c3 = st.columns(3)
            with c1:
                if not is_current and st.button("跳转播放", key=f"jump_{record['record_id']}"):
                    st.session_state.current_play_index = i; st.rerun()
            with c2:
                if st.button("重生成", key=f"regen_seq_{record['record_id']}"):
                    regenerate_history_record(record)
            with c3:
                if st.button("删除", key=f"del_seq_{record['record_id']}"):
                    tts_service.soft_delete_record(record["record_id"]); st.rerun()


def _display_normal_history(records):
    for i, record in enumerate(records):
        is_last = i == len(records) - 1
        status_icon = "OK" if record["generate_status"] == "success" else "FAIL" if record["generate_status"] == "failed" else "..."
        with st.expander(f"[{status_icon}] {record['voice_name']} - {record['create_at'].strftime('%m-%d %H:%M:%S')}", expanded=True):
            if record.get("audio_file_path") and record["generate_status"] == "success":
                _play_audio_from_path(record["audio_file_path"], autoplay=is_last)
            elif record["generate_status"] == "failed":
                st.error("音频生成失败")

            col1, col2 = st.columns([3, 1])
            with col1:
                st.markdown(f"**语音：** {record['voice_name']}  &nbsp; **语速：** {record.get('speed') or ''}")
                st.markdown(f"**文本：** {record['input_text']}")
                emo = record.get("emotion") or ""
                sty = record.get("style") or ""
                if emo or sty:
                    st.markdown(f"**情绪：** {emo}  &nbsp; **风格：** {sty}")
                if record["generate_time"]:
                    st.caption(f"生成耗时 {record['generate_time']}s  |  后端 {record.get('backend_name') or ''}")
                if record["error_message"]:
                    st.error(f"错误：{record['error_message']}")
            with col2:
                st.caption(f"ID {record['record_id']}")
                if st.button("重生成", key=f"regen_{record['record_id']}"):
                    regenerate_history_record(record)
                if st.button("删除", key=f"del_{record['record_id']}"):
                    tts_service.soft_delete_record(record["record_id"]); st.rerun()


def _generation_form():
    st.markdown("### 生成新音频")

    voices = tts_service.get_all_voices() if DB_AVAILABLE else []
    voice_map = {v["name"]: v for v in voices}
    voice_names = list(voice_map.keys())

    if voice_names:
        default_index = 0
        if st.session_state.get("voice") in voice_names:
            default_index = voice_names.index(st.session_state.get("voice"))
        voice_1 = st.selectbox("选择音色", options=voice_names, index=default_index, key="voice")
        selected_prompt_default = voice_map.get(voice_1, {}).get("prompt_text") or ""
    else:
        voice_1 = st.text_input("音色名称", key="voice", placeholder="请先在「音色管理」中上传音色")
        selected_prompt_default = ""

    row1_c1, row1_c2 = st.columns(2)
    with row1_c1:
        emotion = _selectbox_with_custom("情绪", EMOTION_OPTIONS, "body_emo")
    with row1_c2:
        style = _selectbox_with_custom("风格", STYLE_OPTIONS, "body_sty")

    speed_presets = {
        "极慢 (0.7x)": 0.70, "慢速 (0.85x)": 0.85, "正常 (1.0x)": 1.0,
        "稍快 (1.1x)": 1.10, "快速 (1.2x)": 1.2, "极快 (1.5x)": 1.5,
    }
    row2_c1, row2_c2 = st.columns([2, 1])
    with row2_c1:
        selected_speed_label = st.select_slider("语速", options=list(speed_presets.keys()), value="正常 (1.0x)")
        speed = speed_presets[selected_speed_label]
    with row2_c2:
        use_fine = st.checkbox("精细调节", value=False, key="fine_speed")
        if use_fine:
            speed = st.slider("精细语速", 0.5, 2.0, speed, 0.05, key="fine_speed_val")
        quote_only = st.checkbox("仅朗读引号内容", value=False)

    if st.session_state.get("prompt_text_source_voice") != voice_1:
        st.session_state["prompt_text"] = selected_prompt_default
        st.session_state["prompt_text_source_voice"] = voice_1
    prompt_text = st.text_input("参考音频文本（CosyVoice建议填写）", key="prompt_text", placeholder="填写参考音频对应的真实文本")

    if st.session_state.should_clear_text:
        st.session_state.text_input_counter += 1
        st.session_state.should_clear_text = False
    text_key = f"user_text_input_{st.session_state.text_input_counter}"
    text = st.text_area("输入文本", key=text_key, placeholder="请输入要转换的文本...", height=120)

    ac1, ac2 = st.columns(2)
    generate_clicked = ac1.button("生成音频", type="primary")
    regen_clicked = ac2.button("重生成（忽略缓存）")

    if generate_clicked or regen_clicked:
        if text and voice_1:
            if not st.session_state.current_session_id:
                st.error("请先创建会话"); return
            record_id = None
            if DB_AVAILABLE:
                record_id = tts_service.create_record(
                    session_id=st.session_state.current_session_id, voice_name=voice_1,
                    input_text=text, generate_status="pending", speed=str(speed),
                    style=style, emotion=emotion, prompt_text=prompt_text,
                    quote_only=quote_only, backend_name=TTS_BACKEND,
                )
            with st.spinner("正在生成音频..."):
                try:
                    ok, file_path, error_msg, gen_time = run_tts_and_update_record(
                        record_id=record_id, voice_name=voice_1, content=text,
                        speed=str(speed), style=style, emotion=emotion,
                        prompt_text=prompt_text, quote_only=quote_only, force_regen=regen_clicked,
                    )
                    if ok:
                        st.success(f"{'重生成' if regen_clicked else '生成'}成功！耗时 {round(gen_time, 2)}s")
                        _play_audio_from_path(file_path)
                        st.session_state.should_clear_text = True
                        st.rerun()
                    else:
                        st.error(f"生成失败: {error_msg}")
                except Exception as e:
                    if DB_AVAILABLE and record_id:
                        tts_service.update_record(record_id=record_id, generate_status="failed", error_message=str(e), generate_time=0)
                    st.error(f"生成出错: {e}")
        else:
            st.warning("请选择音色并输入文本")


# ═══════════════════════════════════════════════════════════════
# Tab 2: 音色管理
# ═══════════════════════════════════════════════════════════════

def page_voice_management():
    st.markdown("### 上传新音色")

    vc1, vc2 = st.columns(2)
    with vc1:
        uploaded_file = st.file_uploader("参考音频 (5s-15s)", type=[".mp3", ".wav"], key="vm_upload")
    with vc2:
        new_voice_name = st.text_input("音色名称", key="vm_name", placeholder="给音色起个名字")
        new_voice_prompt = st.text_input("Prompt Text（可选）", key="vm_prompt", placeholder="参考音频对应的文字内容")

    if st.button("上传音色", type="primary", key="vm_submit"):
        if uploaded_file and new_voice_name:
            ext = os.path.splitext(uploaded_file.name)[1]
            audio_bytes = uploaded_file.getbuffer()

            origin_dir = os.path.join(ORIGIN_AUDIO_DIR, new_voice_name)
            os.makedirs(origin_dir, exist_ok=True)
            origin_path = os.path.abspath(os.path.join(origin_dir, f"{new_voice_name}{ext}"))
            with open(origin_path, "wb") as f:
                f.write(audio_bytes)

            upload_dir = os.path.join(UPLOAD_DIR, new_voice_name)
            os.makedirs(upload_dir, exist_ok=True)
            file_path = os.path.abspath(os.path.join(upload_dir, f"{new_voice_name}{ext}"))
            with open(file_path, "wb") as f:
                f.write(audio_bytes)
            normalize_audio_loudness(file_path)
            if tts_service.create_voice(name=new_voice_name, position=file_path, prompt_text=new_voice_prompt.strip() or None):
                st.success(f"音色「{new_voice_name}」上传成功")
                st.rerun()
            else:
                st.error("上传失败，名称可能已存在")
        else:
            st.warning("请选择文件并填写音色名称")

    st.markdown("---")
    st.markdown("### 已有音色")

    voices = tts_service.get_all_voices() if DB_AVAILABLE else []
    if not voices:
        st.info("暂无音色，请先上传")
        return

    for v in voices:
        vid = v["voice_id"]
        with st.expander(f"{v['name']}  —  {v['create_at'].strftime('%Y-%m-%d %H:%M') if v.get('create_at') else ''}", expanded=False):
            st.markdown(f"**文件路径：** `{v['position']}`")
            file_exists = os.path.exists(v["position"])
            if file_exists:
                st.audio(v["position"])
            else:
                st.warning("音频文件不存在")

            st.markdown(f"**当前 Prompt Text：** {v['prompt_text'] or '（空）'}")

            ec1, ec2 = st.columns(2)
            with ec1:
                new_name = st.text_input("重命名", value=v["name"], key=f"vm_rename_{vid}")
            with ec2:
                new_prompt = st.text_input("修改 Prompt", value=v["prompt_text"] or "", key=f"vm_editprompt_{vid}")

            bc1, bc2, bc3 = st.columns(3)
            with bc1:
                if st.button("保存修改", key=f"vm_save_{vid}"):
                    updates = {}
                    if new_name != v["name"]:
                        updates["name"] = new_name
                    if new_prompt != (v["prompt_text"] or ""):
                        updates["prompt_text"] = new_prompt or None
                    if updates:
                        if tts_service.update_voice(vid, **updates):
                            st.success("已保存"); st.rerun()
                        else:
                            st.error("保存失败")
                    else:
                        st.info("未做修改")
            with bc2:
                new_file = st.file_uploader("替换音频", type=[".mp3", ".wav"], key=f"vm_replace_{vid}")
                if new_file and st.button("确认替换", key=f"vm_replace_btn_{vid}"):
                    ext = os.path.splitext(new_file.name)[1]
                    audio_bytes = new_file.getbuffer()

                    origin_dir = os.path.join(ORIGIN_AUDIO_DIR, v["name"])
                    os.makedirs(origin_dir, exist_ok=True)
                    origin_path = os.path.abspath(os.path.join(origin_dir, f"{v['name']}{ext}"))
                    with open(origin_path, "wb") as f:
                        f.write(audio_bytes)

                    upload_dir = os.path.join(UPLOAD_DIR, v["name"])
                    os.makedirs(upload_dir, exist_ok=True)
                    fp = os.path.abspath(os.path.join(upload_dir, f"{v['name']}{ext}"))
                    with open(fp, "wb") as f:
                        f.write(audio_bytes)
                    normalize_audio_loudness(fp)
                    if tts_service.update_voice(vid, position=fp):
                        st.success("音频已替换"); st.rerun()
            with bc3:
                if st.button("删除此音色", key=f"vm_del_{vid}"):
                    if tts_service.delete_voice(v["name"]):
                        st.success("已删除"); st.rerun()
                    else:
                        st.error("删除失败")


# ═══════════════════════════════════════════════════════════════
# Tab 3: 音色迁移
# ═══════════════════════════════════════════════════════════════

def page_voice_migration():
    st.markdown("### 音色迁移")
    st.caption("将当前会话中的所有成功记录用另一个音色重新生成")

    if not DB_AVAILABLE or not st.session_state.current_session_id:
        st.info("请先在侧栏选择一个会话")
        return

    if getattr(st.session_state, "migration_in_progress", False):
        st.markdown("---")
        st.warning("正在执行迁移...")
        migration_session_id = create_voice_migration_session(
            st.session_state.migration_source_session, st.session_state.migration_new_voice,
        )
        if migration_session_id:
            success, message = perform_voice_migration(
                st.session_state.migration_source_session, st.session_state.migration_new_voice,
                migration_session_id,
                quote_only=st.session_state.get("migration_quote_only", False),
                keep_original_params=st.session_state.get("migration_keep_original_params", True),
                speed_override=st.session_state.get("migration_speed", 1.0),
                style_override=st.session_state.get("migration_style", ""),
                emotion_override=st.session_state.get("migration_emotion", ""),
                prompt_text_override=st.session_state.get("migration_prompt_text", ""),
            )
            if success:
                st.success(message)
                st.session_state.current_session_id = migration_session_id
            else:
                st.error(f"迁移失败：{message}")
        else:
            st.error("创建迁移会话失败")
        st.session_state.migration_in_progress = False
        return

    current_records = tts_service.get_session_records(st.session_state.current_session_id)
    success_count = len([r for r in current_records if r["generate_status"] == "success"])

    if success_count == 0:
        st.info("当前会话没有成功的语音记录，无法迁移")
        return

    st.markdown(f"当前会话有 **{success_count}** 条成功记录可迁移")

    all_voices = tts_service.get_all_voices() if DB_AVAILABLE else []
    voice_map = {v["name"]: v for v in all_voices}
    voice_names = list(voice_map.keys())

    if voice_names:
        new_voice = st.selectbox("迁移目标音色", voice_names, key="mig_voice")
        selected_voice_prompt = voice_map.get(new_voice, {}).get("prompt_text") or ""
    else:
        new_voice = st.text_input("迁移目标音色", key="mig_voice_text", placeholder="请先上传音色")
        selected_voice_prompt = ""

    mc1, mc2 = st.columns(2)
    with mc1:
        mig_quote = st.checkbox("仅朗读引号内容", value=st.session_state.migration_quote_only, key="mig_quote")
        mig_keep = st.checkbox("保留原记录参数", value=st.session_state.migration_keep_original_params, key="mig_keep")
    with mc2:
        mig_speed = st.slider("统一语速", 0.5, 2.0, float(st.session_state.migration_speed), 0.05, key="mig_speed")

    if not mig_keep:
        pc1, pc2 = st.columns(2)
        with pc1:
            mig_emotion = _selectbox_with_custom("统一情绪", EMOTION_OPTIONS, "mig_emo")
        with pc2:
            mig_style = _selectbox_with_custom("统一风格", STYLE_OPTIONS, "mig_sty")
        default_prompt = selected_voice_prompt or st.session_state.migration_prompt_text
        mig_prompt = st.text_input("统一参考音频文本", value=default_prompt, key="mig_prompt")
    else:
        mig_emotion, mig_style, mig_prompt = "", "", ""
        st.caption('保留原记录参数模式：统一覆盖参数不生效')

    if st.button("开始迁移", type="primary", key="mig_start"):
        if new_voice:
            st.session_state.migration_in_progress = True
            st.session_state.migration_source_session = st.session_state.current_session_id
            st.session_state.migration_new_voice = new_voice
            st.session_state.migration_quote_only = mig_quote
            st.session_state.migration_keep_original_params = mig_keep
            st.session_state.migration_speed = mig_speed
            st.session_state.migration_emotion = mig_emotion
            st.session_state.migration_style = mig_style
            st.session_state.migration_prompt_text = mig_prompt
            st.rerun()
        else:
            st.warning("请选择目标音色")


def perform_voice_migration(source_session_id, new_voice_name, migration_session_id,
                            quote_only=False, keep_original_params=True, speed_override=1.0,
                            style_override="", emotion_override="", prompt_text_override=""):
    if not DB_AVAILABLE:
        return False, "数据库不可用"
    source_records = tts_service.get_session_records(source_session_id)
    success_records = [r for r in source_records if r["generate_status"] == "success"]
    if not success_records:
        return False, "源会话中没有成功的语音记录"
    total = len(success_records)
    success_count, failed_count = 0, 0
    progress_bar = st.progress(0)
    status_text = st.empty()
    for i, record in enumerate(success_records):
        status_text.text(f"正在处理 {i + 1}/{total}")
        progress_bar.progress(i / total)
        r_quote = bool(record.get("quote_only", quote_only))
        r_speed = str(record.get("speed") or "1.0")
        r_style = record.get("style") or ""
        r_emotion = record.get("emotion") or ""
        r_prompt = record.get("prompt_text") or ""
        if not keep_original_params:
            r_quote, r_speed = quote_only, str(speed_override)
            r_style, r_emotion, r_prompt = style_override, emotion_override, prompt_text_override
        new_id = tts_service.create_record(
            session_id=migration_session_id, voice_name=new_voice_name,
            input_text=record["input_text"], generate_status="pending",
            speed=r_speed, style=r_style, emotion=r_emotion, prompt_text=r_prompt,
            quote_only=r_quote, backend_name=TTS_BACKEND, create_at=record["create_at"],
        )
        if not new_id:
            failed_count += 1; continue
        try:
            ok, _, err, _ = run_tts_and_update_record(
                record_id=new_id, voice_name=new_voice_name, content=record["input_text"],
                speed=r_speed, style=r_style, emotion=r_emotion, prompt_text=r_prompt,
                quote_only=r_quote, force_regen=True,
            )
            if ok:
                success_count += 1
            else:
                failed_count += 1
        except Exception as e:
            tts_service.update_record(record_id=new_id, generate_status="failed", error_message=str(e))
            failed_count += 1
        time.sleep(0.5)
    progress_bar.progress(1.0)
    msg = f"迁移完成：总共 {total} 条，成功 {success_count}，失败 {failed_count}"
    status_text.text(msg)
    return True, msg


# ── 入口 ───────────────────────────────────────────────────────

def main():
    st.set_page_config(
        page_title="Easy TTS",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        "<style>section.main > div.block-container { max-width: 80%; }</style>",
        unsafe_allow_html=True,
    )
    init_session_state()

    st.title("Easy TTS - Text to Speech")
    sidebar()

    tab_tts, tab_voice, tab_migrate = st.tabs(["TTS 生成", "音色管理", "音色迁移"])

    with tab_tts:
        page_tts_generate()
    with tab_voice:
        page_voice_management()
    with tab_migrate:
        page_voice_migration()


if __name__ == "__main__":
    main()
