"""Közös naplózási beállítás titokszűréssel."""

import logging
import re

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"

_DB_CREDENTIALS = re.compile(r"(postgres(?:ql)?(?:\+\w+)?://)[^@\s]+@")
_RENDER_KEY = re.compile(r"rnd_[A-Za-z0-9]+")


def mask_secrets(text: str) -> str:
    """A szövegben az adatbázis-jelszavakat és API-kulcsokat ``***``-ra cseréli."""
    text = _DB_CREDENTIALS.sub(r"\1***@", text)
    return _RENDER_KEY.sub("rnd_***", text)


class SecretMaskingFilter(logging.Filter):
    """Naplószűrő, amely minden naplóüzenetből eltávolítja a titkokat."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Kitakarja a titkokat a kész üzenetben; egyetlen bejegyzést sem dob el."""
        record.msg = mask_secrets(record.getMessage())
        record.args = None
        return True


def setup_logging(level: str = "INFO") -> None:
    """Egyszer beállítja a fő naplózót: egy konzolkimenet a titokszűrővel."""
    root = logging.getLogger()
    if any(isinstance(f, SecretMaskingFilter) for h in root.handlers for f in h.filters):
        return

    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.addFilter(SecretMaskingFilter())
    root.addHandler(handler)
    root.setLevel(level.upper())
