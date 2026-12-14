"""Synchronous Python controls for the three file operations in the selection trial."""
from hashlib import sha256
from pathlib import Path
import re


def 파일지문(원본: Path) -> str:
    return sha256(원본.read_bytes()).hexdigest()


def 실행파일지문검사(원본: Path) -> str:
    data = 원본.read_bytes()
    if len(data) < 72 or not data.startswith(b"OBC1\r\n\x1a\n"):
        raise ValueError("E_OBC_HEADER")
    trailer = data[-64:]
    if not re.fullmatch(b"[0-9a-f]{64}", trailer):
        raise ValueError("E_SHA_DIGIT")
    digest = sha256(data[:-64]).hexdigest()
    if digest.encode() != trailer:
        raise ValueError("E_SHA_MISMATCH")
    return digest


def 파일지문대조(원본: Path, 기대지문: Path) -> str:
    expected = 기대지문.read_bytes()
    if len(expected) != 64:
        raise ValueError("E_SHA_TEXT_LENGTH")
    if not re.fullmatch(b"[0-9a-f]{64}", expected):
        raise ValueError("E_SHA_DIGIT")
    digest = 파일지문(원본)
    if digest.encode() != expected:
        raise ValueError("E_SHA_MISMATCH")
    return digest
