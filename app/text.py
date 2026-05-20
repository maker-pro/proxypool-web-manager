import re
from typing import Any


CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def clean_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    text = str(value)
    text = CONTROL_CHARS_RE.sub("", text)
    text = text.replace("\ufffd", "")
    return text.strip() or default


def clean_obj(value: Any) -> Any:
    if isinstance(value, dict):
        return {clean_text(k): clean_obj(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean_obj(item) for item in value]
    if isinstance(value, str):
        return clean_text(value)
    return value


def has_control_chars(value: Any) -> bool:
    if isinstance(value, dict):
        return any(has_control_chars(k) or has_control_chars(v) for k, v in value.items())
    if isinstance(value, list):
        return any(has_control_chars(item) for item in value)
    if isinstance(value, str):
        return bool(CONTROL_CHARS_RE.search(value))
    return False
