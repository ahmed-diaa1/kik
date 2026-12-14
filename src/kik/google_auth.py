"""تسجيل الدخول لجوجل مرة واحدة: OAuth لحسابك انت، من غير أي باسورد عند الوكيل.

التوكن بيتخزن في data/google_token.json (مش بيتحط في git ولا في الزيب).
"""
from __future__ import annotations

from pathlib import Path

from .config import Settings

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/drive.readonly",
]

AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"


class GoogleAuthError(RuntimeError):
    """مشكلة في إعداد جوجل أو في تسجيل الدخول."""


def client_config(settings: Settings) -> dict:
    if not settings.google_configured:
        raise GoogleAuthError(
            "GOOGLE_CLIENT_ID أو GOOGLE_CLIENT_SECRET ناقص في .env. "
            "شوف خطوات إعداد جوجل في README (قسم 4)."
        )
    return {
        "installed": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "auth_uri": AUTH_URI,
            "token_uri": TOKEN_URI,
            "redirect_uris": ["http://localhost"],
        }
    }


def _save(credentials, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(credentials.to_json(), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def has_token(settings: Settings) -> bool:
    return settings.google_token_path.exists()


def status(settings: Settings) -> str:
    if not settings.google_configured:
        return "جوجل مش متظبط: GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET مش موجودين في .env"
    if not has_token(settings):
        return "الإعدادات موجودة، بس لسه ماعملتش تسجيل دخول: python run.py google-login"
    return f"جوجل متظبط والتوكن محفوظ في {settings.google_token_path.name}"


def load_credentials(settings: Settings):
    """توكن صالح، أو GoogleAuthError برسالة تقول يعمل ايه بالظبط."""
    if not settings.google_configured:
        raise GoogleAuthError(
            "جوجل مش متظبط. حط GOOGLE_CLIENT_ID و GOOGLE_CLIENT_SECRET في .env "
            "(الخطوات في README، قسم 4)."
        )
    if not settings.google_token_path.exists():
        raise GoogleAuthError(
            "مفيش تسجيل دخول لجوجل لسه. شغّل: python run.py google-login"
        )

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        credentials = Credentials.from_authorized_user_file(
            str(settings.google_token_path), SCOPES
        )
        if credentials.valid:
            return credentials
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            _save(credentials, settings.google_token_path)
            return credentials
    except GoogleAuthError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise GoogleAuthError(
            f"التوكن المحفوظ بايظ ({type(exc).__name__}). شغّل: python run.py google-login"
        ) from exc

    raise GoogleAuthError(
        "صلاحية تسجيل الدخول خلصت. شغّل: python run.py google-login"
    )


def authorize(settings: Settings, port: int = 0) -> str:
    """بيفتح المتصفح، انت بتوافق على الأكونت، والتوكن بيتحفظ."""
    config = client_config(settings)
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow

        flow = InstalledAppFlow.from_client_config(config, SCOPES)
        credentials = flow.run_local_server(
            port=port,
            prompt="consent",
            authorization_prompt_message="افتح اللينك ده لو المتصفح مافتحش لوحده:\n{url}",
            success_message="تمام. اقفل الصفحة دي وارجع للتيرمنال.",
        )
    except GoogleAuthError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise GoogleAuthError(
            f"تسجيل الدخول مكملش ({type(exc).__name__}: {exc}). جرب تاني."
        ) from exc

    _save(credentials, settings.google_token_path)
    return (
        "تم تسجيل الدخول. التوكن محفوظ في "
        f"{settings.google_token_path} (مش في git، ومش في أي زيب)."
    )


def forget(settings: Settings) -> str:
    if settings.google_token_path.exists():
        settings.google_token_path.unlink()
        return "اتمسح التوكن. لو عايز ترجع، شغّل google-login تاني."
    return "مفيش توكن أصلاً."
