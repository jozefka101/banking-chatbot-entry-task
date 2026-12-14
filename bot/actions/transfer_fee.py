"""Deterministic transfer fee for an amount mentioned in the user's message.

The small LLM got fee arithmetic wrong (for example "0.5 % of 1,000 EUR = 5 EUR",
although the minimum fee is 10 EUR). Calculations belong in an action, so this
action finds an amount in the message and passes exact fees to the LLM as
authoritative llm_context. Without an amount it adds nothing, except for a question
whether a payment is SEPA, which always gets the fixed answer described below.

The payment type is classified conservatively, from explicit words only:
  non_sepa       "non-SEPA", "SWIFT", "outside the SEPA area", or a non-euro currency
                 -> the international fee is calculated
  sepa           "SEPA" or "instant payment" -> only the SEPA fees are given
  mixed          both kinds named ("SEPA ... in HUF", "compare SEPA and SWIFT")
  sepa_question  the user asks whether a payment is SEPA ("Is a transfer to the USA
                 a SEPA payment?", "Does it count as SEPA?"), so no type is assumed
  unknown        anything else
For mixed, sepa_question and unknown, a fixed answer (assistant_message_override)
states both fee rules and asks which type is meant. Fixed, because the LLM did the
international calculation itself when it was only given the rules.
A country name alone never decides the type: many foreign countries are in SEPA.

Fees are defined in EUR. An amount in another currency ("1,000 USD", "USD 1,000",
"$500") is never converted, because the action has no exchange rate: a fixed answer gives the
rules and asks for the amount in EUR.

The fee values come from routes.yaml and must match corpus/payments_transfers.md.
"""

import re

from core.actions_sdk import ActionInput, ActionResult, run_action

# An amount with a currency: "1,000 EUR", "1.000 eura", "2500 €", "€ 300", "EUR 750.50".
AMOUNT = re.compile(
    r"(?:(?:eur|€)\s*(?P<before>\d[\d.,\s]*\d|\d))"
    r"|(?:(?P<after>\d[\d.,\s]*\d|\d)\s*(?:eur|euros?|eura|€))",
    re.IGNORECASE,
)


def parse_amount(text: str) -> float | None:
    """Return the first amount in euro found in the text, or None."""
    match = AMOUNT.search(text)
    if not match:
        return None
    raw = (match.group("before") or match.group("after")).replace(" ", "")

    # A separator followed by exactly three digits is a thousands separator
    # ("1,000" and "1.000"); otherwise it is the decimal separator ("750.50").
    parts = re.split(r"[.,]", raw)
    if len(parts) > 1 and len(parts[-1]) != 3:
        whole, decimals = "".join(parts[:-1]), parts[-1]
    else:
        whole, decimals = "".join(parts), "0"
    return float(f"{whole}.{decimals}")


# Currencies other than the euro, as codes and names. TRY and RON are left out on
# purpose: they are also ordinary words ("try", "Ron").
FOREIGN_CODES = r"usd|gbp|chf|rsd|bam|huf|pln|czk|sek|nok|dkk|bgn|mkd|isk|jpy|cny|cad|aud"
FOREIGN_CURRENCY = (
    FOREIGN_CODES
    + r"|us dollars?|dollars?|pounds?(?: sterling)?|swiss francs?|francs?|dinars?|forints?"
    r"|zlotys?|korunas?|kronas?|kronor|kroner|krone|lei|leu|lev|lira|yen|yuan|convertible marks?"
)

# An amount in a currency other than the euro: "1,000 USD", "500 dinars", "$500", "£300",
# and a code before the amount: "USD 1,000", "GBP 300". Only codes, not names, are
# accepted before the amount, so ordinary words are not read as a currency.
FOREIGN_AMOUNT = re.compile(
    rf"[$£¥]\s*\d|\b(?:{FOREIGN_CODES})\s?\d"
    rf"|(?:\d[\d.,\s]*\d|\d)\s*(?:{FOREIGN_CURRENCY})\b",
    re.IGNORECASE,
)

# Checked first: "non-SEPA" and "outside the SEPA area" also contain the word "SEPA".
NON_SEPA = re.compile(
    r"\bnon[- ]?sepa\b|\bswift\b|\boutside (?:of )?(?:the )?sepa\b|\bnot (?:a )?sepa\b"
    r"|\bnon[- ]?euro\b|\bforeign currency\b|\bother currency\b|\bdifferent currency\b"
    rf"|\b(?:{FOREIGN_CURRENCY})\b|[$£¥]",
    re.IGNORECASE,
)
SEPA = re.compile(r"\bsepa\b|\binstant payments?\b", re.IGNORECASE)

# The user asks whether a payment is SEPA, rather than for the fee of a SEPA payment.
# A question word alone ("Can you tell me the fee for a SEPA transfer?") is not
# enough: SEPA itself has to be what is asked about. Five forms are recognised:
SEPA_KIND = r"sepa(?:\s+(?:payments?|transfers?|credit transfers?|instant payments?))?"
CLAUSE = r"(?:[^.!?]|\.(?=\d))*"  # rest of the sentence; "1.000" does not end it
EUR_TAIL = r"(?:\s+(?:of|for)\s+(?:eur\s*|€\s*)?\d[\d.,\s]*?(?:\s*(?:eur|euros?|eura|€))?)?"
SEPA_QUESTION = re.compile(
    # "count as SEPA", "qualify as a SEPA payment", "qualify for SEPA", "considered SEPA"
    rf"\b(?:counts?|counted|qualif(?:y|ies|ied)|considered|classed|classified|treated)"
    rf"\s+(?:as\s+|for\s+)?(?:an?\s+)?sepa\b"
    # "... is SEPA?", "whether it is a SEPA payment or not"
    rf"|\b(?:is|are|be|was|were)\s+(?:it\s+|this\s+|that\s+)?(?:an?\s+)?{SEPA_KIND}"
    rf"\s*(?:\?|$|or\s+not\b)"
    # "Is a transfer of 1,000 EUR to the USA a SEPA payment?" ("Is there a fee for a
    # SEPA payment?" asks for the fee, not whether it is SEPA)
    rf"|(?:^|[.!?,])\s*(?:is|are|was|would|will)\b(?!\s+there\b){CLAUSE}\ban?\s+{SEPA_KIND}\s*\?"
    # "Is this a SEPA transfer of 1,000 EUR?", "Is this transfer of 1,000 EUR SEPA?":
    # the payment itself is the subject and SEPA is what is asked about. "Is a SEPA
    # transfer of 1,000 EUR free?" asks about the fee, so it is not matched.
    rf"|(?:^|[.!?,])\s*(?:is|are|was|would|will)\s+(?:this|that|these|those|my|our|the)\b"
    rf"{CLAUSE}?\s(?:an?\s+)?{SEPA_KIND}{EUR_TAIL}\s*\?"
    # "Is Serbia part of SEPA?", "Does Serbia belong to the SEPA area?"
    rf"|(?:^|[.!?,])\s*(?:is|are|does|do)\b{CLAUSE}\b(?:in|inside|within|part of|a member of"
    rf"|members of|belongs? to|covered by|included in)\s+(?:the\s+)?sepa"
    rf"(?:\s+(?:area|zone|countries))?\s*\?",
    re.IGNORECASE,
)


def payment_type(text: str) -> str:
    if SEPA_QUESTION.search(text):
        return "sepa_question"
    non_sepa = bool(NON_SEPA.search(text))
    # Remove the non-SEPA phrases first, so "outside the SEPA area" is not also "SEPA".
    sepa = bool(SEPA.search(NON_SEPA.sub(" ", text)))
    if non_sepa and sepa:
        return "mixed"
    if non_sepa:
        return "non_sepa"
    if sepa:
        return "sepa"
    return "unknown"


def international_fee(amount: float, percent: float, minimum: float, maximum: float) -> float:
    return round(min(max(amount * percent / 100, minimum), maximum), 2)


def fee_rules(config: dict) -> str:
    """Both fee rules, with the values from routes.yaml (the same as in the corpus)."""
    return (
        f"- SEPA credit transfer or SEPA instant payment (a euro payment within the SEPA area): "
        f"{float(config['sepa_fee_online']):.2f} EUR in mobile or internet banking, "
        f"{float(config['sepa_fee_branch']):.2f} EUR at a branch.\n"
        f"- International (non-SEPA) transfer: {float(config['international_fee_percent'])} % of the "
        f"amount, at least {float(config['international_fee_min']):.2f} EUR and at most "
        f"{float(config['international_fee_max']):.2f} EUR. Intermediary and recipient banks may "
        f"charge their own fees.\n"
    )


CLOSING = (
    "The exact fee is always shown in mobile and internet banking before you confirm the payment. "
    "All amounts are demo values."
)

SEPA_AREA = (
    "A SEPA payment is a payment in euro to an account in the SEPA area: EU countries, Iceland, "
    "Liechtenstein, Norway, Switzerland and some other countries. A transfer to a country "
    "outside the SEPA area, or in a currency other than euro, is an international (non-SEPA) "
    "transfer.\n"
)


def fixed_answer(kind: str, config: dict) -> str:
    """Both fee rules and a question, for mixed, sepa_question and unknown requests."""
    return (
        (SEPA_AREA if kind == "sepa_question" else "")
        + "The fee depends on the type of payment:\n"
        + fee_rules(config)
        + "Please tell me whether your payment is a SEPA or a non-SEPA transfer. "
        + CLOSING
    )


def handle(action_input: ActionInput) -> ActionResult:
    text = action_input.message.text
    config = action_input.config
    foreign = FOREIGN_AMOUNT.search(text)
    amount = parse_amount(text)

    if foreign:
        # Fees are in EUR and there is no exchange rate here: no conversion, no fee.
        message = (
            "A payment in a currency other than the euro is an international (non-SEPA) "
            f"transfer. Its fee is {float(config['international_fee_percent'])} % of the amount, "
            f"at least {float(config['international_fee_min']):.2f} EUR and at most "
            f"{float(config['international_fee_max']):.2f} EUR. Intermediary and recipient banks "
            "may charge their own fees.\n"
            "The minimum and maximum are in euro, so I need the amount in euro. I cannot convert "
            "your amount because I do not have an exchange rate. Please tell me the amount in euro. "
            + CLOSING
        )
        variables = {"amount_eur": amount, "payment_type": payment_type(text),
                     "foreign_currency_amount": True}
        return ActionResult(ok=True, variables=variables, assistant_message_override=message)

    kind = payment_type(text)
    if kind == "sepa_question":
        # The user asks whether a payment is SEPA. That is answered with the rule, with
        # or without an amount, and no fee is given for a type the user has not chosen.
        variables = {"amount_eur": amount, "payment_type": kind}
        return ActionResult(ok=True, variables=variables,
                            assistant_message_override=fixed_answer(kind, config))

    if amount is None or amount <= 0:
        return ActionResult(ok=True, variables={"amount_eur": None})

    percent = float(config["international_fee_percent"])
    minimum = float(config["international_fee_min"])
    maximum = float(config["international_fee_max"])
    sepa_online = float(config["sepa_fee_online"])
    sepa_branch = float(config["sepa_fee_branch"])
    variables = {"amount_eur": amount, "payment_type": kind}

    if kind == "non_sepa":
        fee = international_fee(amount, percent, minimum, maximum)
        variables["international_fee_eur"] = fee
        context = (
            f"Exact fee calculated by the bank's system: an international (non-SEPA) transfer "
            f"of {amount:,.2f} EUR costs {fee:.2f} EUR. Use this value and do not recalculate it. "
            f"Intermediary and recipient banks may charge their own fees."
        )
    elif kind == "sepa":
        variables.update(sepa_fee_online_eur=sepa_online, sepa_fee_branch_eur=sepa_branch)
        context = (
            f"Exact fee from the bank's price list: a SEPA credit transfer or SEPA instant payment "
            f"of {amount:,.2f} EUR costs {sepa_online:.2f} EUR in mobile or internet banking and "
            f"{sepa_branch:.2f} EUR at a branch. Do not mention or calculate any other fee."
        )
    else:  # mixed or unknown: no single fee
        return ActionResult(ok=True, variables=variables,
                            assistant_message_override=fixed_answer(kind, config))

    return ActionResult(ok=True, variables=variables, llm_context=context)


if __name__ == "__main__":
    run_action(handle)
