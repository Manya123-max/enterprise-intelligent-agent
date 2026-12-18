"""
PII masking using Microsoft Presidio.
Masks emails, phone numbers, credit cards, names before sending to LLM.
"""
import os
from functools import lru_cache
from typing import Tuple, Optional


@lru_cache(maxsize=1)
def _is_low_memory_container() -> bool:
    """Detect <= 1 GB container RAM limits (e.g. Render 512 MB tier)."""
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = f.read().strip()
            if raw and raw != "max":
                limit_bytes = int(raw)
                # Ignore huge host-unbounded sentinel values (> 64 GB)
                if 0 < limit_bytes <= 1024 * 1024 * 1024:
                    return True
        except Exception:
            continue
    return False


@lru_cache(maxsize=1)
def _get_presidio_engines():
    from presidio_analyzer import AnalyzerEngine
    from presidio_anonymizer import AnonymizerEngine
    return AnalyzerEngine(), AnonymizerEngine()


def mask_pii(text: str) -> Tuple[str, Optional[str]]:
    """
    Returns (masked_text, description_of_what_was_masked | None).
    Falls back to regex if Presidio is disabled, unavailable, or container RAM <= 1 GB.
    """
    raw_flag = os.getenv("PRESIDIO_ENABLED")
    if raw_flag is not None:
        presidio_enabled = raw_flag.lower() not in ("0", "false", "no")
    else:
        presidio_enabled = not _is_low_memory_container()
    if presidio_enabled:
        try:
            analyzer, anonymizer = _get_presidio_engines()
            results = analyzer.analyze(text=text, language="en")
            if not results:
                return text, None

            anonymized = anonymizer.anonymize(text=text, analyzer_results=results)
            detected_types = list({r.entity_type for r in results})
            return anonymized.text, f"Masked: {', '.join(detected_types)}"
        except Exception:
            pass

    # Fallback: basic regex masking
    import re
    masked = text
    pii_found = []

    # Email
    if re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", masked):
        masked = re.sub(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", "[EMAIL]", masked)
        pii_found.append("EMAIL")

    # Phone (Indian + international)
    if re.search(r"(\+91|0)?[6-9]\d{9}", masked):
        masked = re.sub(r"(\+91|0)?[6-9]\d{9}", "[PHONE]", masked)
        pii_found.append("PHONE")

    # Credit card
    if re.search(r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b", masked):
        masked = re.sub(r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b", "[CARD]", masked)
        pii_found.append("CREDIT_CARD")

    return masked, (f"Masked: {', '.join(pii_found)}" if pii_found else None)
