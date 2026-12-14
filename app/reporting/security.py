import re
from ipaddress import ip_address
from urllib.parse import parse_qsl, quote, urlsplit

from pydantic import HttpUrl, TypeAdapter, ValidationError

from app.core.config import Settings

_TOKEN = re.compile(r"\b(?:gsk_[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{12,})\b")
_KEY_ASSIGNMENT = re.compile(
    r"(?i)\b((?:api[_ -]?key|access[_ -]?token|authorization)\s*[:=]\s*(?:bearer\s+)?)[A-Za-z0-9._~+/-]{8,}"
)
_KEY_PATH = re.compile(r"(?i)(https?://(?:[a-z0-9-]+\.)?jooble\.org/api/)[a-z0-9_-]+")
_LOCAL_PATH = re.compile(r"""(?i)(?:\b[A-Z]:[\\/]|file://|(?<!\w)/(?:home|mnt|tmp|Users)/|\\\\)[^\r\n"'<>|]+""")
_CREDENTIAL_FIELDS = {
    "api_key", "apikey", "key", "access_token", "auth_token", "authorization", "password", "secret", "token",
}
_HTTP_URL = TypeAdapter(HttpUrl)


def configured_secrets(settings: Settings) -> tuple[str, ...]:
    return tuple(sorted({
        value.get_secret_value() for value in (
            settings.groq_api_key, settings.jooble_api_key, settings.jooble_in_api_key, settings.jooble_us_api_key,
        ) if value and len(value.get_secret_value()) >= 8
    }, key=len, reverse=True))


def redact(value, secrets: tuple[str, ...]):
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, "[redacted]")
        value = _KEY_ASSIGNMENT.sub(r"\1[redacted]", _KEY_PATH.sub(r"\1[redacted]", _TOKEN.sub("[redacted]", value)))
        return _LOCAL_PATH.sub("[local path omitted]", value)
    if isinstance(value, dict):
        return {redact(key, secrets): redact(item, secrets) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item, secrets) for item in value]
    return value


def safe_source_url(value: str | None) -> str | None:
    if not value or any(char.isspace() or ord(char) < 32 for char in value):
        return None
    try:
        source = _HTTP_URL.validate_python(value)
        host = (source.host or "").strip("[]").rstrip(".").lower()
        if not host or source.username is not None or source.password is not None:
            return None
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            return None
        try:
            if not ip_address(host).is_global:
                return None
        except ValueError:
            if "." not in host:
                return None
        if any(key.casefold().replace("-", "_") in _CREDENTIAL_FIELDS for key, _ in parse_qsl(
            source.query or "", keep_blank_values=True,
        )):
            return None
        if (host == "jooble.org" or host.endswith(".jooble.org")) and (source.path or "").startswith("/api/"):
            return None
        if redact(value, ()) != value:
            return None
        # Escape Markdown link delimiters without double-encoding existing URL escapes.
        return quote(str(source), safe=":/?#[]@!$&'*+,;=%-._~")
    except (ValidationError, ValueError):
        return None
