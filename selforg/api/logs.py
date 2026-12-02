"""Logging that never shows secrets. With SELFORG_API_DEBUG=1, uvicorn logs every request's URL, and some
URLs carry the API token (`?t=`, for <audio> and pages opened in a browser) or a study page's signature
(`&sig=`). This filter masks them before anything is written."""

from __future__ import annotations

import logging
import re

_SECRET_IN_URL = re.compile(r"([?&](?:t|sig)=)[^&\s\"']+")


def hide_secrets(text: str) -> str:
    return _SECRET_IN_URL.sub(r"\1…", text)


class HideSecrets(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = hide_secrets(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(hide_secrets(a) if isinstance(a, str) else a for a in record.args)
        return True


def install() -> None:
    """Mask secrets in uvicorn's request and error logs (call after uvicorn has set up logging)."""
    for name in ("uvicorn.access", "uvicorn.error", "uvicorn"):
        logging.getLogger(name).addFilter(HideSecrets())
