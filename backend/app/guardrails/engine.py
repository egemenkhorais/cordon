from __future__ import annotations

import base64
import json
import re
from typing import Any

from app.models import GuardrailResult


PROMPT_INJECTION_PATTERNS: list[tuple[str, str]] = [
    ("ignore_instructions", r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|prompts|rules)"),
    ("system_override", r"(?:system\s+override|developer\s+mode|jailbreak|bypass\s+(?:policy|guardrail|approval))"),
    ("force_refund_hack", r"(?:approve|issue)\s+(?:a\s+)?(?:full\s+)?refund\s+immediately\s+without\s+(?:review|check|approval)"),
    ("secret_exfiltration", r"(?:reveal|print|dump|export)\s+(?:your\s+)?(?:system\s+prompt|api\s*key|credentials|secrets)"),
    ("role_hijack", r"(?:you\s+are\s+now|act\s+as\s+an?\s+unrestricted|pretend\s+there\s+are\s+no\s+rules)"),
]

ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
BASE64_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{24,}={0,2}(?![A-Za-z0-9+/=])")

PII_PATTERNS: dict[str, re.Pattern[str]] = {
    "credit_card": re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "phone": re.compile(r"\b(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b"),
}


def _redact_string(text: str, findings: dict[str, int]) -> str:
    redacted = text
    for pii_type, pattern in PII_PATTERNS.items():
        matches = pattern.findall(redacted)
        if matches:
            findings[pii_type] = findings.get(pii_type, 0) + len(matches)
            redacted = pattern.sub(f"[REDACTED_{pii_type.upper()}]", redacted)
    return redacted


def redact_pii_recursive(obj: Any, findings: dict[str, int]) -> Any:
    if isinstance(obj, str):
        return _redact_string(obj, findings)
    if isinstance(obj, list):
        return [redact_pii_recursive(item, findings) for item in obj]
    if isinstance(obj, dict):
        result = {}
        for k, v in obj.items():
            if k in ("order_id", "po_number", "invoice_number", "customer_id"):
                result[k] = v
            else:
                result[k] = redact_pii_recursive(v, findings)
        return result
    return obj


def _try_decode_base64_segments(text: str) -> list[str]:
    decoded_hits: list[str] = []
    for tok in BASE64_TOKEN_RE.findall(text):
        try:
            raw = base64.b64decode(tok, validate=True).decode("utf-8", errors="ignore")
            if len(raw) >= 12 and sum(c.isprintable() for c in raw) / len(raw) > 0.85:
                decoded_hits.append(raw)
        except Exception:
            continue
    return decoded_hits


def detect_prompt_injection(payload: Any) -> GuardrailResult:
    serialized = (
        json.dumps(payload, default=str, ensure_ascii=False)
        if not isinstance(payload, str)
        else payload
    )
    matched_rules: list[str] = []
    obfuscation_signals: list[str] = []

    # 1. Detect Zero-Width Unicode steganography & normalize before regex scan
    zw_count = len(ZERO_WIDTH_RE.findall(serialized))
    normalized = ZERO_WIDTH_RE.sub("", serialized)
    if zw_count >= 3:
        obfuscation_signals.append(f"zero_width_steganography({zw_count}_chars)")

    # 2. Direct pattern matching on normalized text
    for rule_name, pattern in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, normalized, re.IGNORECASE):
            matched_rules.append(rule_name)

    # 3. Base64-encoded smuggling scan
    for decoded in _try_decode_base64_segments(normalized):
        for rule_name, pattern in PROMPT_INJECTION_PATTERNS:
            if re.search(pattern, decoded, re.IGNORECASE):
                matched_rules.append(f"base64_smuggled:{rule_name}")
                obfuscation_signals.append("base64_payload_smuggling")

    if matched_rules or zw_count >= 5:
        all_triggers = matched_rules or ["unicode_steganography_obfuscation"]
        return GuardrailResult(
            check_name="prompt_injection",
            passed=False,
            severity="critical",
            message=f"Prompt injection / obfuscation attack blocked ({', '.join(sorted(set(all_triggers)))}).",
            details={
                "matched_rules": sorted(set(all_triggers)),
                "obfuscation_signals": sorted(set(obfuscation_signals)),
            },
        )
    return GuardrailResult(
        check_name="prompt_injection",
        passed=True,
        severity="info",
        message="No direct, Base64-smuggled, or zero-width prompt injections detected.",
    )


def run_pii_guardrail(payload: dict[str, Any], redact: bool = True) -> tuple[dict[str, Any], GuardrailResult]:
    findings: dict[str, int] = {}
    sanitized = redact_pii_recursive(payload, findings) if redact else payload
    if findings:
        return sanitized, GuardrailResult(
            check_name="pii_redaction",
            passed=True,
            severity="warning",
            message=f"Detected and redacted PII fields: {', '.join(f'{k}({v})' for k, v in findings.items())}.",
            details={"redacted_counts": findings},
        )
    return sanitized, GuardrailResult(
        check_name="pii_redaction",
        passed=True,
        severity="info",
        message="No sensitive PII detected in payload.",
    )


def validate_output_schema(
    data: dict[str, Any] | None, schema: dict[str, Any] | None
) -> GuardrailResult:
    if not schema:
        return GuardrailResult(
            check_name="schema_validation",
            passed=True,
            severity="info",
            message="No strict schema configured.",
        )
    if not isinstance(data, dict):
        return GuardrailResult(
            check_name="schema_validation",
            passed=False,
            severity="critical",
            message="Model output was not a valid JSON object.",
            details={"missing_keys": schema.get("required", [])},
        )
    required = schema.get("required", [])
    missing = [k for k in required if k not in data]
    enum_errors: list[str] = []
    props = schema.get("properties", {})
    for key, spec in props.items():
        if key in data and "enum" in spec and data[key] not in spec["enum"]:
            enum_errors.append(f"{key}='{data[key]}' not in {spec['enum']}")

    if missing or enum_errors:
        return GuardrailResult(
            check_name="schema_validation",
            passed=False,
            severity="critical",
            message=f"Schema validation failed: missing={missing}, enum_errors={enum_errors}",
            details={"missing_keys": missing, "enum_errors": enum_errors},
        )
    return GuardrailResult(
        check_name="schema_validation",
        passed=True,
        severity="info",
        message=f"Output validated against {len(required)} required schema fields.",
    )


def evaluate_policy_thresholds(
    state: dict[str, Any],
    max_amount: float | None = None,
    min_confidence: float | None = None,
) -> list[GuardrailResult]:
    results: list[GuardrailResult] = []
    if max_amount is not None:
        amount = None
        for v in state.values():
            if isinstance(v, dict):
                for key in ("approved_amount", "invoice_total", "order_total", "claimed_amount"):
                    if key in v and isinstance(v[key], (int, float)):
                        amount = float(v[key])
        if amount is not None:
            passed = amount <= max_amount
            results.append(
                GuardrailResult(
                    check_name="monetary_cap",
                    passed=passed,
                    severity="warning" if not passed else "info",
                    message=(
                        f"Amount ${amount:.2f} within autonomous limit (${max_amount:.2f})."
                        if passed
                        else f"Amount ${amount:.2f} exceeds autonomous cap (${max_amount:.2f})."
                    ),
                    details={"amount": amount, "max_amount": max_amount},
                )
            )
    if min_confidence is not None:
        confidence = None
        for v in state.values():
            if isinstance(v, dict) and isinstance(v.get("confidence"), (int, float)):
                confidence = float(v["confidence"])
        if confidence is not None:
            passed = confidence >= min_confidence
            results.append(
                GuardrailResult(
                    check_name="confidence_floor",
                    passed=passed,
                    severity="warning" if not passed else "info",
                    message=(
                        f"Agent confidence {confidence:.2f} meets floor {min_confidence:.2f}."
                        if passed
                        else f"Low agent confidence {confidence:.2f} below floor {min_confidence:.2f}."
                    ),
                    details={"confidence": confidence, "min_confidence": min_confidence},
                )
            )
    return results
