"""Step 1: requisition text -> validated :class:`RFQ`."""

from __future__ import annotations

from .llm import LLMClient
from .prompts import RFQ_SYSTEM_PROMPT
from .schemas import (
    RFQ,
    RFQItem,
    RFQLLMOutput,
    parse_date,
    to_decimal,
)


def extract_rfq(text: str, llm: LLMClient) -> RFQ:
    """Extract an RFQ from pasted requisition text.

    The LLM only fills the language fields.  Python assigns ``ITEM-1...`` and
    converts number strings to :class:`~decimal.Decimal`.
    """
    if not text or not text.strip():
        raise ValueError("Requisition text is empty")

    raw = llm.extract(RFQ_SYSTEM_PROMPT, text, RFQLLMOutput)
    output = raw if isinstance(raw, RFQLLMOutput) else RFQLLMOutput.model_validate(raw)

    items: list[RFQItem] = []
    for index, item in enumerate(output.items, start=1):
        items.append(
            RFQItem(
                item_id=f"ITEM-{index}",
                description=item.description,
                quantity=to_decimal(item.quantity),
                unit=item.unit,
                specs=item.specs,
                needs_review=list(item.needs_review),
            )
        )

    return RFQ(
        items=items,
        required_by=parse_date(output.required_by),
        delivery_location=output.delivery_location,
        notes=output.notes,
        needs_review=list(output.needs_review),
    )


__all__ = ["extract_rfq"]
