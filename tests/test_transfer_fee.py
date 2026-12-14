"""Tests for bot/actions/transfer_fee.py (no Redis, no LLM).

Run inside the API container:
    docker compose cp tests api:/tmp/tests
    docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/tests/test_transfer_fee.py
"""

import sys
import traceback
from pathlib import Path

import yaml

sys.path.insert(0, "/app/bot/actions")

import transfer_fee  # noqa: E402
from core.actions_sdk import ActionInput  # noqa: E402

ROUTES = yaml.safe_load(Path("/app/bot/routes.yaml").read_text(encoding="utf-8"))
CONFIG = next(r for r in ROUTES["routes"] if r["id"] == "payments_transfers")["on_enter"]["config"]


def run(text):
    return transfer_fee.handle(ActionInput.model_validate({
        "event": "route_entry",
        "user": {"is_anonymous": True},
        "conversation": {"conversation_id": "c1"},
        "message": {"text": text},
        "route": {"id": "payments_transfers", "name": "Payments and Transfers"},
        "config": CONFIG,
    }))


def test_amounts_are_parsed():
    cases = {
        "send 1,000 EUR to Serbia": 1000.0,
        "send 1.000 eura u Srbiju": 1000.0,
        "how much for 2500 €?": 2500.0,
        "€ 300 to London": 300.0,
        "EUR 750.50 abroad": 750.5,
        "transfer 12 500 EUR": 12500.0,
        "no amount here": None,
        "I have 3 accounts": None,
    }
    for text, expected in cases.items():
        assert transfer_fee.parse_amount(text) == expected, (text, transfer_fee.parse_amount(text))


def test_fee_uses_minimum_percentage_and_maximum():
    fee = lambda amount: transfer_fee.international_fee(amount, 0.5, 10, 50)  # noqa: E731
    assert fee(500) == 10.0       # minimum
    assert fee(1000) == 10.0      # 0.5 % would be 5.00, minimum applies
    assert fee(2000) == 10.0
    assert fee(5000) == 25.0      # 0.5 %
    assert fee(10000) == 50.0
    assert fee(20000) == 50.0     # maximum


def test_payment_type_is_classified_from_explicit_words_only():
    cases = {
        "non-SEPA transfer of 1,000 EUR": "non_sepa",
        "a SWIFT payment of 1,000 EUR": "non_sepa",
        "send 1,000 EUR outside the SEPA area": "non_sepa",
        "send 1,000 EUR in US dollars": "non_sepa",
        "SEPA transfer of 1,000 EUR": "sepa",
        "instant payment of 1,000 EUR": "sepa",
        "send 1,000 EUR to Serbia": "unknown",      # a country alone decides nothing
        "send 1,000 EUR to Germany": "unknown",
        "international transfer of 1,000 EUR": "unknown",
        "send 1,000 EUR to the USA, outside of the SEPA area": "non_sepa",
        "What is the fee for a SEPA transfer of 1,000 EUR in USD?": "mixed",
        "Compare a SEPA and SWIFT transfer of 1,000 EUR.": "mixed",
        "What is the fee for a SEPA transfer of 1,000 EUR in HUF?": "mixed",
        "What is the fee for a transfer of 1,000 EUR outside the SEPA area?": "non_sepa",
        # A yes/no question about SEPA asks which type it is; "SEPA" alone decides nothing.
        "Is a transfer of 1,000 EUR to the USA a SEPA payment?": "sepa_question",
        "Hi, is Serbia part of SEPA? I want to send 1,000 EUR.": "sepa_question",
        "How much does a SEPA transfer of 1,000 EUR cost?": "sepa",
        # A question form alone ("Can you ...?") does not make it a question about SEPA.
        "Can you tell me the fee for a SEPA transfer of 1,000 EUR?": "sepa",
        "Can you calculate the fee for a SEPA transfer of 1,000 EUR?": "sepa",
        "Is a SEPA transfer of 1,000 EUR free?": "sepa",
        "What is the fee for a transfer of 1,000 EUR within the SEPA area?": "sepa",
        # Asking whether a payment qualifies as SEPA.
        "How do I know if a transfer of 1,000 EUR is SEPA?": "sepa_question",
        "Does a transfer to the USA count as SEPA?": "sepa_question",
        "Would this payment qualify as SEPA?": "sepa_question",
        "Is a transfer of 1.000 EUR to the USA a SEPA payment?": "sepa_question",
        "Is Serbia in the SEPA area?": "sepa_question",
        # Third review: the payment itself is asked about ("Is this ... SEPA?").
        "Is this a SEPA transfer of 1,000 EUR?": "sepa_question",
        "Does this transfer qualify for SEPA?": "sepa_question",
        "Is this transfer of 1,000 EUR SEPA?": "sepa_question",
        "How much does a SEPA transfer cost?": "sepa",
        "Is there a fee for a SEPA transfer of 1,000 EUR?": "sepa",
        "Is there a fee for a SEPA payment?": "sepa",
        "Is my SEPA transfer of 1,000 EUR free?": "sepa",
    }
    for text, expected in cases.items():
        assert transfer_fee.payment_type(text) == expected, (text, transfer_fee.payment_type(text))


def test_explicit_non_sepa_transfer_gets_the_international_fee():
    result = run("How much does a non-SEPA transfer of 1,000 EUR cost?")
    assert result.ok
    assert result.variables["payment_type"] == "non_sepa"
    assert result.variables["international_fee_eur"] == 10.0
    assert "costs 10.00 EUR" in result.llm_context


def test_explicit_sepa_transfer_gets_only_sepa_fees():
    result = run("What is the fee for a SEPA transfer of 1,000 EUR?")
    assert result.variables["payment_type"] == "sepa"
    assert "international_fee_eur" not in result.variables
    assert "0.00 EUR in mobile or internet banking" in result.llm_context
    assert "1.50 EUR at a branch" in result.llm_context
    assert "10.00" not in result.llm_context


def test_ambiguous_transfer_gets_no_calculated_fee():
    result = run("How much does it cost to send 1,000 EUR to Serbia?")
    assert result.variables["payment_type"] == "unknown"
    assert "international_fee_eur" not in result.variables
    # A fixed answer: both rules and a question, never a fee for this amount.
    message = result.assistant_message_override
    assert result.llm_context is None
    assert "SEPA or a non-SEPA transfer" in message
    assert "0.00 EUR in mobile or internet banking" in message
    assert "0.5 % of the amount, at least 10.00 EUR and at most 50.00 EUR" in message
    assert "1,000" not in message and "5.00" not in message


def test_contradictory_or_comparative_request_gets_no_single_fee():
    for text in ["What is the fee for a SEPA transfer of 1,000 EUR in USD?",
                 "What is the fee for a SEPA transfer of 1,000 EUR in HUF?",
                 "Compare a SEPA and SWIFT transfer of 1,000 EUR."]:
        result = run(text)
        assert result.variables["payment_type"] == "mixed", text
        assert "international_fee_eur" not in result.variables
        assert result.llm_context is None
        message = result.assistant_message_override
        assert "SEPA or a non-SEPA transfer" in message
        assert "1,000" not in message and "5.00" not in message


def test_question_whether_a_payment_is_sepa_gets_no_single_fee():
    result = run("Is a transfer of 1,000 EUR to the USA a SEPA payment?")
    assert result.variables["payment_type"] == "sepa_question"
    assert "international_fee_eur" not in result.variables
    assert "sepa_fee_online_eur" not in result.variables
    assert result.llm_context is None
    message = result.assistant_message_override
    assert message.startswith("A SEPA payment is a payment in euro to an account in the SEPA area")
    assert "SEPA or a non-SEPA transfer" in message
    assert "1,000" not in message and "5.00" not in message


def test_amount_in_another_currency_is_never_converted():
    for text in ["What is the fee for a SWIFT transfer of 1,000 USD?",
                 "How much does it cost to send 2,000 CHF to Zurich?",
                 "Send $500 to New York",
                 "Send £300 to London via SEPA"]:
        result = run(text)
        assert result.ok, text
        assert result.variables["foreign_currency_amount"] is True, text
        assert result.variables["amount_eur"] is None, text
        assert "international_fee_eur" not in result.variables, text
        # No llm_context: the LLM gets nothing to calculate with and the answer is fixed.
        assert result.llm_context is None, text
        message = result.assistant_message_override
        assert "I cannot convert your amount because I do not have an exchange rate" in message
        assert "at least 10.00 EUR and at most 50.00 EUR" in message
        assert "Please tell me the amount in euro" in message
        for number in ["1,000", "2,000", "500", "300", "5.00", "5 USD"]:
            assert number not in message, (text, number)


def test_required_regression_cases():
    # (message, payment type, international fee in EUR or None, fixed answer?)
    cases = [
        ("What is the fee for a SEPA transfer of 1,000 EUR?", "sepa", None, False),
        ("What is the fee for a non-SEPA transfer of 1,000 EUR?", "non_sepa", 10.0, False),
        ("What is the fee for a SWIFT transfer of 1,000 USD?", "non_sepa", None, True),
        ("What is the fee for a SEPA transfer of 1,000 EUR in HUF?", "mixed", None, True),
        ("Compare the fees of a SEPA and a SWIFT transfer of 1,000 EUR.", "mixed", None, True),
        ("Is a transfer of 1,000 EUR to the USA a SEPA payment?", "sepa_question", None, True),
        ("How much does it cost to send 1,000 EUR to Serbia?", "unknown", None, True),
        ("What is the fee for a transfer of 1,000 EUR outside the SEPA area?", "non_sepa", 10.0, False),
        ("What is the fee for a SWIFT transfer of 5,000 EUR?", "non_sepa", 25.0, False),
        ("What is the fee for a SWIFT transfer of 20,000 EUR?", "non_sepa", 50.0, False),
    ]
    for text, kind, fee, fixed in cases:
        result = run(text)
        assert result.variables["payment_type"] == kind, (text, result.variables)
        assert result.variables.get("international_fee_eur") == fee, (text, result.variables)
        assert (result.assistant_message_override is not None) == fixed, text
        # A fixed answer never comes with context the LLM could calculate from.
        assert (result.llm_context is None) == fixed, text


def test_second_review_sepa_cases_give_the_right_result():
    # (message, payment type); the ActionResult fields are checked, not only the type.
    cases = [
        ("Can you tell me the fee for a SEPA transfer of 1,000 EUR?", "sepa"),
        ("Can you calculate the fee for a SEPA transfer of 1,000 EUR?", "sepa"),
        ("How do I know if a transfer of 1,000 EUR is SEPA?", "sepa_question"),
        ("Is a transfer of 1,000 EUR to the USA a SEPA payment?", "sepa_question"),
        ("Does a transfer to the USA count as SEPA?", "sepa_question"),
        ("Would this payment qualify as SEPA?", "sepa_question"),
        ("What is the fee for a SEPA transfer of 1,000 EUR?", "sepa"),
    ]
    for text, kind in cases:
        result = run(text)
        assert result.ok, text
        assert result.variables["payment_type"] == kind, (text, result.variables)
        assert "international_fee_eur" not in result.variables, text
        if kind == "sepa":
            # An explicit SEPA fee request: the SEPA fee goes to the LLM as context.
            assert result.assistant_message_override is None, text
            assert result.variables["sepa_fee_online_eur"] == 0.0, text
            assert result.variables["sepa_fee_branch_eur"] == 1.5, text
            assert "a SEPA credit transfer or SEPA instant payment of 1,000.00 EUR costs 0.00 EUR" \
                in result.llm_context, text
            assert "10.00" not in result.llm_context, text
        else:
            # A question whether it is SEPA: fixed answer, no fee and nothing to calculate from.
            assert result.llm_context is None, text
            assert "sepa_fee_online_eur" not in result.variables, text
            message = result.assistant_message_override
            assert message.startswith("A SEPA payment is a payment in euro to an account in the SEPA area")
            assert ("A transfer to a country outside the SEPA area, or in a currency other than euro, "
                    "is an international (non-SEPA) transfer.") in message
            assert "SEPA or a non-SEPA transfer" in message
            assert "1,000" not in message and "5.00" not in message and "costs" not in message


def test_third_review_sepa_cases_give_the_right_result():
    eligibility = ["Is this a SEPA transfer of 1,000 EUR?",
                   "Does this transfer qualify for SEPA?",
                   "Is this transfer of 1,000 EUR SEPA?"]
    for text in eligibility:
        result = run(text)
        assert result.ok, text
        assert result.variables["payment_type"] == "sepa_question", (text, result.variables)
        # SEPA is not confirmed, so no fee of any kind and nothing for the LLM to calculate.
        assert "international_fee_eur" not in result.variables, text
        assert "sepa_fee_online_eur" not in result.variables, text
        assert "sepa_fee_branch_eur" not in result.variables, text
        assert result.llm_context is None, text
        message = result.assistant_message_override
        assert message.startswith("A SEPA payment is a payment in euro to an account in the SEPA area")
        assert "SEPA or a non-SEPA transfer" in message
        assert "1,000" not in message and "costs" not in message, text

    explicit = ["What is the fee for a SEPA transfer of 1,000 EUR?",
                "Can you tell me the fee for a SEPA transfer of 1,000 EUR?",
                "Can you calculate the fee for a SEPA transfer of 1,000 EUR?"]
    for text in explicit:
        result = run(text)
        assert result.variables["payment_type"] == "sepa", (text, result.variables)
        assert result.assistant_message_override is None, text
        assert result.variables["sepa_fee_online_eur"] == 0.0, text
        assert result.variables["sepa_fee_branch_eur"] == 1.5, text
        assert "international_fee_eur" not in result.variables, text
        assert ("a SEPA credit transfer or SEPA instant payment of 1,000.00 EUR costs 0.00 EUR in "
                "mobile or internet banking and 1.50 EUR at a branch") in result.llm_context, text

    # Without an amount nothing is added, as before: the LLM answers from the document.
    text = "How much does a SEPA transfer cost?"
    assert transfer_fee.payment_type(text) == "sepa"
    result = run(text)
    assert result.ok
    assert result.variables == {"amount_eur": None}
    assert result.llm_context is None and result.assistant_message_override is None


def test_currency_code_before_or_after_the_amount_is_never_converted():
    for text in ["What is the fee for a transfer of USD 1,000?",
                 "Send USD 1,000.00 to New York via SWIFT",
                 "How much does it cost to send GBP 300 to London?",
                 "What is the fee for CHF 2,000 to Zurich?",
                 "What is the fee for a transfer of 1,000 USD?",
                 "Send $1,000 to New York",
                 "Send £300 to London"]:
        result = run(text)
        assert result.ok, text
        assert transfer_fee.FOREIGN_AMOUNT.search(text), text
        assert result.variables["foreign_currency_amount"] is True, text
        assert result.variables["amount_eur"] is None, text
        assert "international_fee_eur" not in result.variables, text
        assert "sepa_fee_online_eur" not in result.variables, text
        assert result.llm_context is None, text
        message = result.assistant_message_override
        assert "I cannot convert your amount because I do not have an exchange rate" in message
        assert "Please tell me the amount in euro" in message
        for number in ["1,000", "2,000", "300", "5.00", "1.50"]:
            assert number not in message, (text, number)


def test_euro_amounts_and_ordinary_words_are_not_foreign_amounts():
    for text in ["send 1,000 EUR to Serbia", "EUR 1,000 to London", "I have 3 accounts",
                 "My card ends in 1234", "Pay 1,000 EUR to Cadbury", "transfer 1,000 EUR to Canada",
                 "Send 1,000 EUR in US dollars"]:
        assert not transfer_fee.FOREIGN_AMOUNT.search(text), text
    # A currency named without an amount still makes it a non-SEPA transfer in EUR.
    result = run("Send 1,000 EUR in US dollars")
    assert "foreign_currency_amount" not in result.variables
    assert result.variables["international_fee_eur"] == 10.0
    assert "costs 10.00 EUR" in result.llm_context


def test_without_amount_nothing_is_added():
    result = run("How much does an international transfer cost?")
    assert result.ok and result.llm_context is None


def test_config_matches_the_corpus():
    corpus = Path("/app/bot/corpus/payments_transfers.md").read_text(encoding="utf-8")
    assert f"{CONFIG['international_fee_percent']} % of the amount" in corpus
    assert f"at least {CONFIG['international_fee_min']:.2f} EUR" in corpus
    assert f"at most {CONFIG['international_fee_max']:.2f} EUR" in corpus
    assert f"{CONFIG['sepa_fee_online']:.2f} EUR in mobile and internet banking" in corpus
    assert f"{CONFIG['sepa_fee_branch']:.2f} EUR at a branch" in corpus


def main() -> None:
    tests = [(name, fn) for name, fn in globals().items() if name.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS  {name}")
        except Exception:
            failed += 1
            print(f"FAIL  {name}")
            traceback.print_exc()
    print(f"\n{len(tests) - failed} / {len(tests)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
