"""
PII masking using Microsoft Presidio.
Masks emails, phone numbers, credit cards, names before sending to LLM.
"""
from typing import Tuple, Optional


def mask_pii(text: str) -> Tuple[str, Optional[str]]:
    """
    Returns (masked_text, description_of_what_was_masked | None).
    Falls back to regex if Presidio not installed.
    """
    try:
        from presidio_analyzer import AnalyzerEngine
        from presidio_anonymizer import AnonymizerEngine

        analyzer = AnalyzerEngine()
        anonymizer = AnonymizerEngine()

        results = analyzer.analyze(text=text, language="en")
        if not results:
            return text, None

        anonymized = anonymizer.anonymize(text=text, analyzer_results=results)
        detected_types = list({r.entity_type for r in results})
        return anonymized.text, f"Masked: {', '.join(detected_types)}"

    except ImportError:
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
