"""Modul 2 (Protect): hash SHA-256 dan custody log."""

# Pintu masuk Modul 2. Modul lain cukup menulis: from modules.protect import ...
from .custody_log import CustodyLog, CustodyLogError, LogCheck, verify_log
from .session import EvidenceChangedError, ProtectSession, hash_evidence

__all__ = [
    "CustodyLog",
    "CustodyLogError",
    "EvidenceChangedError",
    "LogCheck",
    "ProtectSession",
    "hash_evidence",
    "verify_log",
]
