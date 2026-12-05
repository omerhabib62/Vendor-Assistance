"""Human-in-the-loop helpers.

``list_review_fields`` turns the nested ``needs_review`` lists into dotted
paths an officer can address.  ``apply_corrections`` applies those paths and
re-validates the model.
"""

from __future__ import annotations

import re
from typing import Any

from .schemas import (
    Quote,
    RFQ,
    RFQItem,
    parse_date,
    to_decimal,
)


_ITEM_PATH = re.compile(r"^items\[(\d+)\]\.(\w+)$")

_MONEY_FIELDS = {"quantity", "unit_price", "stated_line_total", "stated_total"}


def list_review_fields(obj: RFQ | Quote) -> list[str]:
    """Return dotted paths for every field needing review."""
    paths: list[str] = []
    if isinstance(obj, RFQ):
        for index, item in enumerate(obj.items):
            for field in item.needs_review:
                paths.append(f"items[{index}].{field}")
        paths.extend(obj.needs_review)
    elif isinstance(obj, Quote):
        for index, line in enumerate(obj.lines):
            for field in line.needs_review:
                paths.append(f"lines[{index}].{field}")
        paths.extend(obj.needs_review)
    return paths


def unresolved_rfq_fields(rfq: RFQ) -> list[str]:
    """Dotted paths for item quantity/description fields still under review."""
    paths: list[str] = []
    for index, item in enumerate(rfq.items):
        for field in ("quantity", "description"):
            if field in item.needs_review:
                paths.append(f"items[{index}].{field}")
    return paths


def _coerce(field: str, value: Any) -> Any:
    if field in _MONEY_FIELDS:
        return to_decimal(value)
    if field == "required_by":
        return parse_date(value)
    return value


def _without(needs_review: list[str], field: str) -> list[str]:
    return [name for name in needs_review if name != field]


def apply_corrections(rfq: RFQ, corrections: dict[str, Any]) -> RFQ:
    """Apply dotted-path corrections and re-validate.

    Example::

        apply_corrections(rfq, {"items[0].quantity": "20",
                                "required_by": "2026-11-30"})

    The corrected field is cleared from ``needs_review``.  Any field still
    ``None`` after the correction is automatically re-flagged.
    """
    updated = rfq.model_copy(deep=True)

    for path, value in corrections.items():
        item_match = _ITEM_PATH.match(path)
        if item_match:
            index = int(item_match.group(1))
            field = item_match.group(2)
            if index >= len(updated.items):
                raise KeyError(f"No item at path {path!r}")
            item: RFQItem = updated.items[index]
            if field not in RFQItem.model_fields:
                raise KeyError(f"Unknown RFQItem field {field!r}")
            setattr(item, field, _coerce(field, value))
            item.needs_review = _without(item.needs_review, field)
            continue

        if path not in RFQ.model_fields:
            raise KeyError(f"Unknown RFQ field or path {path!r}")
        setattr(updated, path, _coerce(path, value))
        updated.needs_review = _without(updated.needs_review, path)

    return RFQ.model_validate(updated.model_dump())


__all__ = [
    "list_review_fields",
    "unresolved_rfq_fields",
    "apply_corrections",
]
