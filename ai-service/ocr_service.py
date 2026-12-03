"""
ocr_service.py — Forward Fact — The Narrative
=============================================

Screenshot / forwarded-image OCR.

Prefers RapidOCR (ONNX Runtime, no separate Windows executable) and falls
back to EasyOCR with English + Hindi when that package is installed.
Model imports run with the process CWD moved to %LOCALAPPDATA% so torch /
onnx DLLs do not hit the OneDrive WinError 389 bug.
"""

from __future__ import annotations

import io
import logging
import os
import re
from typing import List, Optional

log = logging.getLogger("forwardfact.ocr")

_engine = None
_engine_name: Optional[str] = None
_load_error: Optional[str] = None


def _localappdata_guard():
    original = os.getcwd()
    local_tmp = os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
        "forward-fact-aiservice",
    )
    os.makedirs(local_tmp, exist_ok=True)
    try:
        os.chdir(local_tmp)
    except OSError:
        pass
    return original


def _restore_cwd(original: str) -> None:
    try:
        os.chdir(original)
    except OSError:
        pass


def _load_engine():
    global _engine, _engine_name, _load_error
    if _engine is not None or _load_error is not None:
        return

    original = _localappdata_guard()
    try:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _engine = RapidOCR()
            _engine_name = "rapidocr_onnxruntime"
            log.info("OCR engine: rapidocr_onnxruntime (offline ONNX models)")
            return
        except Exception as exc:
            log.info("rapidocr_onnxruntime unavailable (%s) — trying EasyOCR", exc)

        try:
            import easyocr
            # Models are cached under ~/.EasyOCR after the first download.
            _engine = easyocr.Reader(["en", "hi"], gpu=False, verbose=False)
            _engine_name = "easyocr"
            log.info("OCR engine: easyocr ['en', 'hi']")
            return
        except Exception as exc:
            _load_error = str(exc)
            log.error("No OCR engine available: %s", exc)
    finally:
        _restore_cwd(original)


def _lines_from_rapidocr(result) -> List[str]:
    lines: List[str] = []
    if not result:
        return lines
    for item in result:
        # [box, text, score]
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            text = str(item[1]).strip()
            if text:
                lines.append(text)
    return lines


def extract_text(image_bytes: bytes) -> str:
    """
    Read text from an image. Returns a single string (possibly empty).
    """
    if not image_bytes:
        return ""

    _load_engine()
    if _engine is None:
        raise RuntimeError(_load_error or "OCR engine is not installed")

    from PIL import Image
    import numpy as np

    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    array = np.array(image)

    original = _localappdata_guard()
    try:
        if _engine_name == "rapidocr_onnxruntime":
            result, _elapsed = _engine(array)
            lines = _lines_from_rapidocr(result)
        else:
            # EasyOCR returns [box, text, confidence]
            result = _engine.readtext(array)
            lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
    finally:
        _restore_cwd(original)

    text = "\n".join(lines).strip()
    log.info("OCR extracted %d characters via %s", len(text), _engine_name)
    return text


# ──────────────────────────────────────────────────────────────
# Post-OCR Text Cleaner
# ──────────────────────────────────────────────────────────────

# Stray OCR artifacts: isolated garbage tokens, single stray letters
_STRAY_TOKEN_RE = re.compile(r"^(?:[a-zA-Z]|[a-zA-Z]{1,2}|\W+)$")

# Common OCR misspellings of key government terms
_OCR_FIXES = {
    "aadharar": "aadhaar",
    "aadhar": "aadhaar",
    "adhar": "aadhaar",
    "aadhaarcard": "aadhaar card",
    "rcetrv": "retrieve",
    "verfy": "verify",
    "verifv": "verify",
    "govemment": "government",
    "govenment": "government",
    "govtment": "government",
    "sarkar": "government",
    "installlment": "installment",
    "instalment": "installment",
    "scholarshp": "scholarship",
    "scholorship": "scholarship",
    "yojna": "yojana",
    "yojanaa": "yojana",
    "kisan": "kisan",
    "sukanya samridhi": "sukanya samriddhi",
    "pradhanmantri": "pradhan mantri",
    "mantrij": "mantri",
}


def clean_ocr_text(raw: str) -> str:
    """
    Clean OCR output before it enters the embedding + LLM pipeline.

    Fixes, in order:
      1. Collapse duplicate consecutive words ("verify verify", "in in").
      2. Apply common OCR misspelling fixes (Aadhar -> Aadhaar etc.).
      3. Drop stray single letters / non-word fragments on their own lines.
      4. Collapse repeated blank lines and extra whitespace.

    Returns cleaned text; never raises.
    """
    if not raw:
        return ""

    text = raw

    # 1. Collapse consecutive duplicate words (case-insensitive)
    text = re.sub(
        r"\b(\w+)(\s+\1\b)+",
        r"\1",
        text,
        flags=re.IGNORECASE,
    )

    # 2. Apply OCR misspelling fixes
    lines = text.split("\n")
    fixed_lines = []
    for line in lines:
        lower_line = line.lower()
        for wrong, right in _OCR_FIXES.items():
            if wrong in lower_line:
                # Replace case-insensitively but preserve word boundaries
                line = re.sub(
                    re.escape(wrong), right, line, flags=re.IGNORECASE
                )
        fixed_lines.append(line)
    text = "\n".join(fixed_lines)

    # 3. Drop stray tokens (single letters, pure punctuation) on their own
    cleaned_lines = []
    for line in text.split("\n"):
        tokens = line.split()
        keep = [t for t in tokens if not _STRAY_TOKEN_RE.match(t)]
        # If the line had content but everything was stray, drop the line
        if tokens and not keep:
            continue
        cleaned_lines.append(" ".join(keep))
    text = "\n".join(cleaned_lines)

    # 4. Normalize whitespace: collapse 3+ newlines to 2, trim lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = "\n".join(ln.strip() for ln in text.split("\n"))
    text = re.sub(r"[ \t]{2,}", " ", text)

    cleaned = text.strip()
    if cleaned != raw:
        log.info("OCR cleanup: %d -> %d chars", len(raw), len(cleaned))
    return cleaned
