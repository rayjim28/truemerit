"""Syntax validation for single SMTP addresses (no DNS or mailbox checks)."""
import re

_ATOM = r"[A-Za-z0-9!#$%&'*+\-/=?^_`{|}~]+"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_ADDRESS = re.compile(rf"{_ATOM}(?:\.{_ATOM})*@{_LABEL}(?:\.{_LABEL})+")


def valid_email(address: str) -> bool:
    if not isinstance(address, str) or len(address) > 254 or not _ADDRESS.fullmatch(address):
        return False
    return len(address.split('@', 1)[0]) <= 64
