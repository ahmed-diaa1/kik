"""الإعدادات كلها من .env. مفيش أي مفتاح مكتوب جوه الكود."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "stub"


class ConfigError(RuntimeError):
    """إعداد ناقص أو غلط في .env."""


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _env_bool(name: str, default: bool = True) -> bool:
    raw = _env(name)
    if not raw:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_ids(name: str) -> tuple[int, ...]:
    raw = _env(name).replace(";", ",").replace(" ", "")
    ids: list[int] = []
    for chunk in raw.split(","):
        if chunk.isdigit():
            ids.append(int(chunk))
    return tuple(ids)


@dataclass(frozen=True)
class Settings:
    model: str
    telegram_token: str
    owner_ids: tuple[int, ...]
    timezone: str
    data_dir: Path
    repo_root: Path
    ollama_base_url: str
    allow_web: bool
    max_history_messages: int
    owner_name: str
    # --- جوجل (اختياري) ---
    google_client_id: str = ""
    google_client_secret: str = ""
    # --- الصوت ---
    voice_replies: bool = False
    voice_backend: str = "edge"
    voice_name: str = "ar-EG-SalmaNeural"
    ffmpeg_path: str = "ffmpeg"
    # --- الصور ---
    image_model: str = "none"
    # ملف توزيع الموديلات على المهام
    routes_file: str = "routes.json"
    # --- الشراء (مقفول افتراضيًا) ---
    enable_purchases: bool = False
    # --- ملاحقة الوعود + المراجعة الأسبوعية ---
    promise_chase_minutes: int = 15
    review_cron: str = "0 21 * * 5"
    # --- الراوتر: مقفول افتراضيًا، موديل واحد ---
    router_enabled: bool = False
    # --- الحاجات المحلية (كاميرا/ميك/فيديو) ---
    camera_index: int = 0
    vision_model: str = ""
    stt_backend: str = "auto"
    stt_language: str = "ar"
    video_model: str = "none"
    # --- فحص الشكل قبل التسليم ---
    quality_gate: bool = True
    # --- اللغة وطريقة الرد ---
    reply_language: str = "auto"
    fast_model: str = ""
    reply_mode: str = "auto"
    # --- كشّاف المكتبات على GitHub ---
    github_token: str = ""
    scout_cron: str = "0 10 * * 1"
    # --- الموديل المحلي والوضع الأوفلاين ---
    local_model: str = "ollama:qwen2.5:3b"
    local_model_small: str = "ollama:qwen2.5:1.5b"
    weak_laptop: bool = False
    model_preference: str = "auto"  # auto | local | cloud
    show_model: bool = True
    net_timeout_seconds: float = 0.6
    # --- التفريغ المحلي (faster-whisper) ---
    whisper_model: str = "small"
    whisper_model_small: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_beam_size: int = 1
    whisper_idle_unload_minutes: float = 10.0
    # موديل لهجة عربي (فاين تيون) — أي مستودع CTranslate2 أو مسار محلي. فاضي = مقفول
    whisper_dialect_model: str = ""
    readback_mode: str = "auto"  # auto | always | off
    # كام تسجيل حقيقي نحفظه عشان مقارنة الموديلات (0 = مفيش حفظ)
    stt_sample_keep: int = 8
    # --- تفريغ الصوت بمزود الموديل (Gemini Transcribe) ---
    # فاضي = موديل التفريغ بتاع جوجل لو فيه مفتاح
    stt_model: str = ""
    # سقف طول التسجيل الواحد بالثواني (أطول منه بيتقسم أجزاء)
    stt_max_seconds: float = 600.0
    # طول الجزء الواحد لما التسجيل يبقى طويل
    stt_chunk_seconds: float = 300.0
    # سقف حجم الملف الواحد بالميجا (سقف طلب المزود 20 ميجا)
    stt_max_mb: float = 14.0
    # يوريني تكلفة كل تفريغ في الرد؟
    stt_show_cost: bool = True
    # أسعار المزود (دولار لكل مليون توكِن) — من صفحة أسعار Gemini API
    stt_price_audio_per_mtok: float = 1.25
    stt_price_text_per_mtok: float = 7.50
    # الصوت بيتحسب كام توكِن لكل ثانية عند المزود
    stt_audio_tokens_per_second: float = 25.0
    # صوت Piper المحلي (يشتغل أوفلاين بعد أول تنزيل)
    piper_voice: str = "ar_JO-kareem-low"
    # موجز الصبح (cron). فاضي = مقفول
    brief_cron: str = "0 8 * * *"
    # حلقة المذاكرة (cron). فاضي = مقفول
    study_cron: str = "0 19 * * *"
    # سقف الصرف اليومي (0 = مفيش صرف مسموح)
    daily_spend_limit: float = 0.0
    spend_currency: str = "EGP"
    # عمق الإجابة: deep (الافتراضي) | brief | auto
    answer_depth: str = "deep"
    # فحص صفحات المنافسين (cron). فاضي = مقفول
    competitor_cron: str = "0 9 * * 1"
    # أكثر من مستخدم على نفس النسخة (افتراضيًا: صاحب الحساب بس)
    multiuser: bool = False
    allowed_users: tuple[int, ...] = ()

    # --- مسارات مشتقة ---
    @property
    def workspace_dir(self) -> Path:
        return self.data_dir / "workspace"

    @property
    def memory_dir(self) -> Path:
        return self.data_dir / "memory"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "agent.sqlite"

    @property
    def self_dir(self) -> Path:
        return self.data_dir / "self"

    @property
    def selfdev_dir(self) -> Path:
        return self.data_dir / "selfdev"

    @property
    def images_dir(self) -> Path:
        return self.workspace_dir / "images"

    @property
    def docs_dir(self) -> Path:
        """الملفات اللي صاحب الحساب بعتها عشان يسأل عليها."""
        return self.data_dir / "docs"

    @property
    def docs_index_path(self) -> Path:
        """فهرس الملفات جنب ملف الذاكرة، زي ما هو مطلوب."""
        return self.memory_dir / "docs.sqlite"

    @property
    def routes_path(self) -> Path:
        raw = Path(self.routes_file or "routes.json").expanduser()
        return raw if raw.is_absolute() else Path(self.repo_root) / raw

    @property
    def google_token_path(self) -> Path:
        return self.data_dir / "google_token.json"

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    def ensure_dirs(self) -> None:
        for path in (
            self.data_dir,
            self.workspace_dir,
            self.memory_dir,
            self.self_dir,
            self.selfdev_dir,
            self.images_dir,
            self.docs_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def require_telegram(self) -> None:
        if not self.telegram_token:
            raise ConfigError(
                "TELEGRAM_BOT_TOKEN فاضي في .env. هاته من BotFather على تليجرام وحطه."
            )
        if not self.owner_ids:
            raise ConfigError(
                "OWNER_TELEGRAM_ID فاضي في .env. هات الآي دي بتاعك من بوت @userinfobot."
            )


def env_values(path: Path) -> dict[str, str]:
    """بيقرا .env بأي ترميز Notepad ممكن يكتبه (UTF-8 بـBOM أو UTF-16)."""
    if not path.exists():
        return {}
    for encoding in ("utf-8-sig", "utf-16", "utf-8"):
        try:
            pairs = dotenv_values(path, encoding=encoding)
        except (UnicodeDecodeError, UnicodeError, OSError):
            continue
        if pairs:
            return {key: value for key, value in pairs.items() if value is not None}
    return {}


def load_settings(repo_root: Path | None = None, load_env: bool = True) -> Settings:
    root = Path(repo_root or REPO_ROOT).resolve()
    if load_env:
        env_file = root / ".env"
        try:
            # Notepad على ويندوز بيحفظ .env بـBOM، وده كان بيخلي أول مفتاح مش مقروء
            load_dotenv(env_file, override=False, encoding="utf-8-sig")
        except (UnicodeDecodeError, OSError):
            for name, value in env_values(env_file).items():
                if value:
                    os.environ.setdefault(name, value)

    raw_data = _env("AD_AGENT_DATA_DIR")
    data_dir = Path(raw_data).expanduser() if raw_data else root / "data"

    return Settings(
        model=_env("AGENT_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL,
        telegram_token=_env("TELEGRAM_BOT_TOKEN"),
        owner_ids=_env_ids("OWNER_TELEGRAM_ID"),
        timezone=_env("TIMEZONE", "Africa/Cairo") or "Africa/Cairo",
        data_dir=data_dir,
        repo_root=root,
        ollama_base_url=_env("OLLAMA_BASE_URL", "http://localhost:11434/v1")
        or "http://localhost:11434/v1",
        allow_web=_env_bool("ALLOW_WEB", True),
        max_history_messages=_env_int("MAX_HISTORY_MESSAGES", 30),
        owner_name=_env("OWNER_NAME", "صاحب اللابتوب") or "صاحب اللابتوب",
        google_client_id=_env("GOOGLE_CLIENT_ID"),
        google_client_secret=_env("GOOGLE_CLIENT_SECRET"),
        voice_replies=_env_bool("VOICE_REPLIES", False),
        voice_backend=_env("VOICE_BACKEND", "edge") or "edge",
        voice_name=_env("VOICE_NAME", "ar-EG-SalmaNeural") or "ar-EG-SalmaNeural",
        ffmpeg_path=_env("FFMPEG_PATH", "ffmpeg") or "ffmpeg",
        image_model=_env("IMAGE_MODEL", "none") or "none",
        routes_file=_env("ROUTES_FILE", "routes.json") or "routes.json",
        enable_purchases=_env_bool("ENABLE_PURCHASES", False),
        promise_chase_minutes=_env_int("PROMISE_CHASE_MINUTES", 15),
        review_cron=_env("REVIEW_CRON", "0 21 * * 5"),
        router_enabled=_env_bool("ROUTER_ENABLED", False),
        camera_index=_env_int("CAMERA_INDEX", 0),
        vision_model=_env("VISION_MODEL"),
        stt_backend=_env("STT_BACKEND", "auto") or "auto",
        stt_language=_env("STT_LANGUAGE", "ar") or "ar",
        video_model=_env("VIDEO_MODEL", "none") or "none",
        quality_gate=_env_bool("QUALITY_GATE", True),
        reply_language=_env("REPLY_LANGUAGE", "auto") or "auto",
        fast_model=_env("FAST_MODEL", ""),
        reply_mode=_env("REPLY_MODE", "auto") or "auto",
        github_token=_env("GITHUB_TOKEN"),
        scout_cron=_env("SCOUT_CRON", "0 10 * * 1"),
        local_model=_env("LOCAL_MODEL", "ollama:qwen2.5:3b") or "ollama:qwen2.5:3b",
        local_model_small=_env("LOCAL_MODEL_SMALL", "ollama:qwen2.5:1.5b")
        or "ollama:qwen2.5:1.5b",
        weak_laptop=_env_bool("WEAK_LAPTOP", False),
        model_preference=_env("MODEL_PREFERENCE", "auto") or "auto",
        show_model=_env_bool("SHOW_MODEL", True),
        net_timeout_seconds=float(_env("NET_TIMEOUT_SECONDS", "0.6") or 0.6),
        whisper_model=_env("WHISPER_MODEL", "small") or "small",
        whisper_model_small=_env("WHISPER_MODEL_SMALL", "base") or "base",
        whisper_device=_env("WHISPER_DEVICE", "cpu") or "cpu",
        whisper_compute_type=_env("WHISPER_COMPUTE_TYPE", "int8") or "int8",
        whisper_beam_size=_env_int("WHISPER_BEAM_SIZE", 1),
        whisper_idle_unload_minutes=float(_env("WHISPER_IDLE_UNLOAD_MINUTES", "10") or 10),
        whisper_dialect_model=_env("WHISPER_DIALECT_MODEL"),
        readback_mode=_env("READBACK_MODE", "auto") or "auto",
        stt_sample_keep=_env_int("STT_SAMPLE_KEEP", 8),
        stt_model=_env("STT_MODEL"),
        stt_max_seconds=float(_env("STT_MAX_SECONDS", "600") or 600),
        stt_chunk_seconds=float(_env("STT_CHUNK_SECONDS", "300") or 300),
        stt_max_mb=float(_env("STT_MAX_MB", "14") or 14),
        stt_show_cost=_env_bool("STT_SHOW_COST", True),
        stt_price_audio_per_mtok=float(_env("STT_PRICE_AUDIO_PER_MTOK", "1.25") or 1.25),
        stt_price_text_per_mtok=float(_env("STT_PRICE_TEXT_PER_MTOK", "7.5") or 7.5),
        stt_audio_tokens_per_second=float(_env("STT_AUDIO_TOKENS_PER_SECOND", "25") or 25),
        piper_voice=_env("PIPER_VOICE", "ar_JO-kareem-low") or "ar_JO-kareem-low",
        brief_cron=_env("BRIEF_CRON", "0 8 * * *"),
        study_cron=_env("STUDY_CRON", "0 19 * * *"),
        daily_spend_limit=float(_env("DAILY_SPEND_LIMIT", "0") or 0),
        spend_currency=_env("SPEND_CURRENCY", "EGP") or "EGP",
        answer_depth=_env("ANSWER_DEPTH", "deep") or "deep",
        competitor_cron=_env("COMPETITOR_CRON", "0 9 * * 1"),
        multiuser=_env_bool("MULTIUSER", False),
        allowed_users=_env_ids("ALLOWED_USERS"),
    )
