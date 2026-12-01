"""Shared strict input validation & boundary guards for LoomPulse AI HTTP & engine boundaries.

Ensures zero unhandled TypeError/ValueError crashes, strict finite numeric validation,
rejection of null/bool/NaN/Inf, and strict list typing on array fields so every malformed
client payload yields deterministic HTTP 400 or 422 JSON instead of HTTP 500 or socket drop.
"""

from __future__ import annotations

import math
from typing import Any


class InputValidationError(ValueError):
    """Structured client-facing validation error mapped directly to HTTP 400 or 422 JSON."""

    def __init__(self, message: str, status_code: int = 422, code: str = "INVALID_INPUT") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def parse_finite_float(
    value: Any,
    field_name: str,
    *,
    min_value: float | None = None,
    max_value: float | None = None,
    strictly_positive: bool = False,
    status_code: int = 422,
    code: str = "INVALID_NUMBER",
) -> float:
    """Parse a finite real number; reject bool, None, dict/list, NaN, Inf, and out-of-range values."""
    if value is None or isinstance(value, (bool, dict, list, tuple, set)):
        raise InputValidationError(
            f"Field '{field_name}' must be a finite number (got {type(value).__name__}).",
            status_code=status_code,
            code=code,
        )
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            raise InputValidationError(
                f"Field '{field_name}' cannot be empty.",
                status_code=status_code,
                code=code,
            )
        value = stripped
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise InputValidationError(
            f"Field '{field_name}' must be a valid finite number (got {value!r}).",
            status_code=status_code,
            code=code,
        ) from exc
    if not math.isfinite(parsed):
        raise InputValidationError(
            f"Field '{field_name}' must be finite (NaN/Inf rejected).",
            status_code=status_code,
            code="NONFINITE_NUMBER",
        )
    if strictly_positive and parsed <= 0.0:
        raise InputValidationError(
            f"Field '{field_name}' must be strictly greater than 0 (got {parsed}).",
            status_code=status_code,
            code="OUT_OF_RANGE",
        )
    if min_value is not None and parsed < min_value:
        raise InputValidationError(
            f"Field '{field_name}' must be >= {min_value} (got {parsed}).",
            status_code=status_code,
            code="OUT_OF_RANGE",
        )
    if max_value is not None and parsed > max_value:
        raise InputValidationError(
            f"Field '{field_name}' must be <= {max_value} (got {parsed}).",
            status_code=status_code,
            code="OUT_OF_RANGE",
        )
    return parsed


def parse_positive_int(
    value: Any,
    field_name: str,
    *,
    min_value: int = 1,
    max_value: int = 100_000_000,
    status_code: int = 422,
    code: str = "INVALID_INTEGER",
) -> int:
    """Parse a strictly positive integer; reject bool, None, NaN, Inf, non-numeric, and fractional values."""
    if value is None or isinstance(value, (bool, dict, list, tuple, set)):
        raise InputValidationError(
            f"Field '{field_name}' must be a positive integer (got {type(value).__name__}).",
            status_code=status_code,
            code=code,
        )
    if isinstance(value, int):
        parsed = value
    elif isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise InputValidationError(
                f"Field '{field_name}' must be a whole integer (got {value!r}).",
                status_code=status_code,
                code=code,
            )
        parsed = int(value)
    elif isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            raise InputValidationError(
                f"Field '{field_name}' cannot be empty.",
                status_code=status_code,
                code=code,
            )
        try:
            fval = float(stripped)
        except ValueError as exc:
            raise InputValidationError(
                f"Field '{field_name}' must be a valid integer (got {value!r}).",
                status_code=status_code,
                code=code,
            ) from exc
        if not math.isfinite(fval) or not fval.is_integer():
            raise InputValidationError(
                f"Field '{field_name}' must be a finite whole integer (got {value!r}).",
                status_code=status_code,
                code=code,
            )
        parsed = int(fval)
    else:
        raise InputValidationError(
            f"Field '{field_name}' must be an integer (got {type(value).__name__}).",
            status_code=status_code,
            code=code,
        )

    if parsed < min_value or parsed > max_value:
        raise InputValidationError(
            f"Field '{field_name}' must be between {min_value} and {max_value} (got {parsed}).",
            status_code=status_code,
            code="OUT_OF_RANGE",
        )
    return parsed


def parse_str_field(
    payload: dict[str, Any],
    key: str,
    *,
    default: str = "",
    required: bool = False,
    max_len: int = 2000,
    status_code: int = 422,
) -> str:
    """Validate a string field from payload; reject non-string types when key is present."""
    if key not in payload:
        if required and not default:
            raise InputValidationError(f"Field '{key}' is required.", status_code=400, code="MISSING_FIELD")
        return default
    raw = payload[key]
    if raw is None:
        if required:
            raise InputValidationError(f"Field '{key}' cannot be null.", status_code=400, code="MISSING_FIELD")
        return default
    if not isinstance(raw, str):
        raise InputValidationError(
            f"Field '{key}' must be a string (got {type(raw).__name__}).",
            status_code=status_code,
            code="INVALID_STRING",
        )
    cleaned = raw.strip()
    if required and not cleaned:
        raise InputValidationError(f"Field '{key}' cannot be blank.", status_code=400, code="MISSING_FIELD")
    if len(cleaned) > max_len:
        raise InputValidationError(
            f"Field '{key}' exceeds maximum length {max_len}.",
            status_code=422,
            code="FIELD_TOO_LONG",
        )
    return cleaned


def parse_str_list(
    payload: dict[str, Any],
    key: str,
    *,
    default_list: list[str],
    allow_empty: bool = True,
    status_code: int = 422,
) -> list[str]:
    """Validate a strict JSON list of strings; reject int/str/dict/null when key is provided."""
    if key not in payload:
        return list(default_list)
    raw = payload[key]
    if not isinstance(raw, list):
        raise InputValidationError(
            f"Field '{key}' must be a JSON array of strings (got {type(raw).__name__}).",
            status_code=status_code,
            code="INVALID_LIST",
        )
    out: list[str] = []
    for idx, item in enumerate(raw):
        if not isinstance(item, str):
            raise InputValidationError(
                f"Field '{key}[{idx}]' must be a string (got {type(item).__name__}).",
                status_code=status_code,
                code="INVALID_LIST_ITEM",
            )
        cleaned = item.strip()
        if cleaned:
            out.append(cleaned)
    if not allow_empty and not out:
        raise InputValidationError(
            f"Field '{key}' must contain at least one valid entry.",
            status_code=status_code,
            code="EMPTY_LIST",
        )
    return out


def parse_bool_field(payload: dict[str, Any], key: str, *, default: bool = False) -> bool:
    """Validate a strict boolean field when supplied."""
    if key not in payload:
        return default
    raw = payload[key]
    if not isinstance(raw, bool):
        raise InputValidationError(
            f"Field '{key}' must be a boolean (got {type(raw).__name__}).",
            status_code=422,
            code="INVALID_BOOLEAN",
        )
    return raw
