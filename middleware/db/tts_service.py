from typing import List, Optional, Dict, Any
from datetime import datetime

from sqlalchemy import desc

from . import session
from .models import SessionSchema, RecordSchema, VoiceSchema
from logger import logger


class TtsService:

    def __init__(self):
        self.session_factory = session

    # ── 音色管理 ──────────────────────────────────────────────

    def create_voice(self, name: str, position: str, prompt_text: str = None) -> bool:
        try:
            with self.session_factory() as db_session:
                existing = db_session.query(VoiceSchema).filter(VoiceSchema.name == name).first()
                if existing:
                    logger.warning(f"Voice already exists: {name}")
                    return False
                voice = VoiceSchema(name=name, position=position, prompt_text=prompt_text)
                db_session.add(voice)
                db_session.commit()
                logger.info(f"Created voice: {name}")
                return True
        except Exception as e:
            logger.error(f"Error creating voice: {e}")
            return False

    def get_all_voices(self) -> List[Dict[str, Any]]:
        try:
            with self.session_factory() as db_session:
                voices = (
                    db_session.query(VoiceSchema)
                    .filter(VoiceSchema.is_deleted != True)
                    .order_by(desc(VoiceSchema.create_at))
                    .all()
                )
                return [
                    {
                        "voice_id": v.voice_id,
                        "name": v.name,
                        "position": v.position,
                        "prompt_text": v.prompt_text or "",
                        "create_at": v.create_at,
                    }
                    for v in voices
                ]
        except Exception as e:
            logger.error(f"Error listing voices: {e}")
            return []

    def get_voice_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        try:
            with self.session_factory() as db_session:
                v = (
                    db_session.query(VoiceSchema)
                    .filter(VoiceSchema.name == name, VoiceSchema.is_deleted != True)
                    .first()
                )
                if v:
                    return {
                        "voice_id": v.voice_id,
                        "name": v.name,
                        "position": v.position,
                        "prompt_text": v.prompt_text or "",
                        "create_at": v.create_at,
                    }
                return None
        except Exception as e:
            logger.error(f"Error getting voice by name: {e}")
            return None

    def update_voice(self, voice_id: int, **kwargs) -> bool:
        try:
            with self.session_factory() as db_session:
                v = db_session.query(VoiceSchema).filter(VoiceSchema.voice_id == voice_id).first()
                if v:
                    for key, value in kwargs.items():
                        if hasattr(v, key):
                            setattr(v, key, value)
                    db_session.commit()
                    logger.info(f"Updated voice: {voice_id}")
                    return True
                return False
        except Exception as e:
            logger.error(f"Error updating voice: {e}")
            return False

    def delete_voice(self, name: str) -> bool:
        try:
            with self.session_factory() as db_session:
                v = db_session.query(VoiceSchema).filter(VoiceSchema.name == name).first()
                if v:
                    v.is_deleted = True
                    db_session.commit()
                    logger.info(f"Soft deleted voice: {name}")
                    return True
                return False
        except Exception as e:
            logger.error(f"Error deleting voice: {e}")
            return False

    # ── 会话管理 ──────────────────────────────────────────────

    def create_session(self, session_id: str, session_name: str, user_id: str = None, description: str = None) -> bool:
        try:
            with self.session_factory() as db_session:
                new_session = SessionSchema(
                    session_id=session_id,
                    session_name=session_name,
                    user_id=user_id,
                    description=description,
                )
                db_session.add(new_session)
                db_session.commit()
                logger.info(f"Created session: {session_id}")
                return True
        except Exception as e:
            logger.error(f"Error creating session: {e}")
            return False

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        try:
            with self.session_factory() as db_session:
                s = db_session.query(SessionSchema).filter(SessionSchema.session_id == session_id).first()
                if s:
                    return {
                        "session_id": s.session_id,
                        "session_name": s.session_name,
                        "user_id": s.user_id,
                        "create_at": s.create_at,
                        "update_at": s.update_at,
                        "is_active": s.is_active,
                        "description": s.description,
                    }
                return None
        except Exception as e:
            logger.error(f"Error getting session: {e}")
            return None

    def get_user_sessions(self, user_id: str = None, limit: int = 50) -> List[Dict[str, Any]]:
        try:
            with self.session_factory() as db_session:
                query = db_session.query(SessionSchema)
                if user_id:
                    query = query.filter(SessionSchema.user_id == user_id)
                sessions = (
                    query.filter(SessionSchema.is_active == True)
                    .order_by(desc(SessionSchema.update_at))
                    .limit(limit)
                    .all()
                )
                return [
                    {
                        "session_id": s.session_id,
                        "session_name": s.session_name,
                        "user_id": s.user_id,
                        "create_at": s.create_at,
                        "update_at": s.update_at,
                        "is_active": s.is_active,
                        "description": s.description,
                    }
                    for s in sessions
                ]
        except Exception as e:
            logger.error(f"Error getting user sessions: {e}")
            return []

    def update_session(self, session_id: str, **kwargs) -> bool:
        try:
            with self.session_factory() as db_session:
                s = db_session.query(SessionSchema).filter(SessionSchema.session_id == session_id).first()
                if s:
                    for key, value in kwargs.items():
                        if hasattr(s, key):
                            setattr(s, key, value)
                    s.update_at = datetime.now()
                    db_session.commit()
                    return True
                return False
        except Exception as e:
            logger.error(f"Error updating session: {e}")
            return False

    def delete_session(self, session_id: str) -> bool:
        try:
            with self.session_factory() as db_session:
                s = db_session.query(SessionSchema).filter(SessionSchema.session_id == session_id).first()
                if s:
                    s.is_active = False
                    s.update_at = datetime.now()
                    db_session.commit()
                    return True
                return False
        except Exception as e:
            logger.error(f"Error deleting session: {e}")
            return False

    # ── 记录管理 ──────────────────────────────────────────────

    def create_record(self, session_id: str, voice_name: str, input_text: str,
                      audio_file_path: str = None, generate_status: str = "pending", **kwargs) -> Optional[int]:
        try:
            with self.session_factory() as db_session:
                new_record = RecordSchema(
                    session_id=session_id,
                    voice_name=voice_name,
                    input_text=input_text,
                    audio_file_path=audio_file_path,
                    generate_status=generate_status,
                    **kwargs,
                )
                db_session.add(new_record)
                db_session.commit()
                db_session.refresh(new_record)
                self.update_session(session_id, update_at=datetime.now())
                logger.info(f"Created record: {new_record.record_id}")
                return new_record.record_id
        except Exception as e:
            logger.error(f"Error creating record: {e}")
            return None

    def get_session_records(self, session_id: str, limit: int = 100, include_deleted: bool = False) -> List[Dict[str, Any]]:
        try:
            with self.session_factory() as db_session:
                query = db_session.query(RecordSchema).filter(RecordSchema.session_id == session_id)
                if not include_deleted:
                    query = query.filter(RecordSchema.is_deleted != True)
                records = query.order_by(desc(RecordSchema.create_at)).limit(limit).all()
                return [
                    {
                        "record_id": r.record_id,
                        "session_id": r.session_id,
                        "voice_name": r.voice_name,
                        "input_text": r.input_text,
                        "audio_file_path": r.audio_file_path,
                        "generate_status": r.generate_status,
                        "error_message": r.error_message,
                        "create_at": r.create_at,
                        "generate_time": r.generate_time,
                        "file_size": r.file_size,
                        "speed": r.speed,
                        "style": r.style,
                        "emotion": r.emotion,
                        "prompt_text": r.prompt_text,
                        "quote_only": r.quote_only,
                        "backend_name": r.backend_name,
                        "content_hash": r.content_hash,
                    }
                    for r in records
                ]
        except Exception as e:
            logger.error(f"Error getting session records: {e}")
            return []

    def update_record(self, record_id: int, **kwargs) -> bool:
        try:
            with self.session_factory() as db_session:
                r = db_session.query(RecordSchema).filter(RecordSchema.record_id == record_id).first()
                if r:
                    for key, value in kwargs.items():
                        if hasattr(r, key):
                            setattr(r, key, value)
                    db_session.commit()
                    return True
                return False
        except Exception as e:
            logger.error(f"Error updating record: {e}")
            return False

    def find_cached_record(self, content_hash: str) -> Optional[Dict[str, Any]]:
        try:
            with self.session_factory() as db_session:
                r = (
                    db_session.query(RecordSchema)
                    .filter(
                        RecordSchema.content_hash == content_hash,
                        RecordSchema.generate_status == "success",
                        RecordSchema.audio_file_path.isnot(None),
                        RecordSchema.is_deleted != True,
                    )
                    .order_by(desc(RecordSchema.create_at))
                    .first()
                )
                if r:
                    return {
                        "record_id": r.record_id,
                        "audio_file_path": r.audio_file_path,
                        "generate_time": r.generate_time,
                    }
                return None
        except Exception as e:
            logger.error(f"Error finding cached record: {e}")
            return None

    def soft_delete_record(self, record_id: int) -> bool:
        try:
            with self.session_factory() as db_session:
                r = db_session.query(RecordSchema).filter(RecordSchema.record_id == record_id).first()
                if r:
                    r.is_deleted = True
                    db_session.commit()
                    logger.info(f"Soft deleted record: {record_id}")
                    return True
                return False
        except Exception as e:
            logger.error(f"Error soft deleting record: {e}")
            return False

    def get_record_stats(self, session_id: str = None) -> Dict[str, Any]:
        try:
            with self.session_factory() as db_session:
                query = db_session.query(RecordSchema).filter(RecordSchema.is_deleted != True)
                if session_id:
                    query = query.filter(RecordSchema.session_id == session_id)
                total_records = query.count()
                success_records = query.filter(RecordSchema.generate_status == "success").count()
                failed_records = query.filter(RecordSchema.generate_status == "failed").count()
                return {
                    "total_records": total_records,
                    "success_records": success_records,
                    "failed_records": failed_records,
                    "success_rate": round((success_records / total_records * 100) if total_records > 0 else 0, 2),
                }
        except Exception as e:
            logger.error(f"Error getting record stats: {e}")
            return {"total_records": 0, "success_records": 0, "failed_records": 0, "success_rate": 0}


tts_service = TtsService()
