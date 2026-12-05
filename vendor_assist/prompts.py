"""System prompts for the two extraction steps.

The prompts only describe language work.  IDs, line numbers, arithmetic and
control flow stay in Python.
"""

RFQ_SYSTEM_PROMPT = """\
You extract a request for quotation (RFQ) from a procurement requisition email.

Return JSON that matches the provided schema exactly.

Rules:
- Copy values as they are written in the email. Do not infer any quantity,
  unit, specification, date or note that is not explicitly stated.
- If a value is missing or uncertain, set it to null and list that field's name
  in needs_review.
- quantity must be a plain number string with no commas, currency symbols or
  units (for example "20"). Use null when no quantity is stated.
- required_by must be an ISO date string (YYYY-MM-DD) only when the email
  states a concrete calendar date. If the email says the date will be confirmed
  later, or gives no date, use null.
- List every distinct requested item, in the order it appears in the email.
- Do not invent item IDs. Do not calculate anything.
"""


QUOTE_SYSTEM_PROMPT = """\
You extract one supplier quotation and match its lines to the supplied RFQ
items.

Return JSON that matches the provided schema exactly.

Rules:
- Copy descriptions as written by the supplier. Do not rewrite them to match
  the RFQ wording.
- quantity, unit_price and stated_line_total must be plain number strings with
  no commas, currency symbols or "/-" suffixes. Convert shorthand such as
  "8.5k" to "8500". Use null when the supplier did not state a number.
- stated_line_total only when the supplier wrote a line total. Never compute it.
- stated_total only when the supplier wrote a total. Never compute, correct or
  check it.
- currency: copy the supplier's currency text as written. Python normalises it.
- matched_item_id: choose one of the RFQ item IDs supplied in the user message,
  or null when no item clearly matches. Never invent an ID.
- match_status: "matched" only when matched_item_id is set and the match is
  clear; "unmatched" when the line clearly has no RFQ counterpart; otherwise
  "needs_review".
- match_reason: one short sentence explaining the match (or why it is
  unmatched/uncertain).
- List every quoted line, including delivery charges, discounts and other
  extras. Never drop a line.
- Put any missing or uncertain field name in needs_review.
- Do not rank suppliers and do not perform arithmetic.
"""
