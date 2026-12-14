"""Send real chat messages through the running API and check route, sources and content.

Three independent checks, each with its own denominator:
  routing     the router chose the expected route         (all messages x repeats)
  RAG source  the expected corpus document was retrieved  (only messages with an
                                                           expected source x repeats)
  content     the answer contains the required facts and none of the forbidden
              claims (simple regular expressions, see CASES) (all messages x repeats)

The LLM does not always answer the same way, so every message is sent several times
(--repeat, default 5). An API error counts as a failed run for every check. The exit
code is 1 if any check failed.

WARNING: this writes test conversations into data/app.db. Restore the original
database afterwards (see tests/README.md).

Usage (stack running, standard library only):
    python tests/e2e_chat.py [--repeat N]
"""

import json
import re
import sys
import urllib.request

API = "http://localhost:8000"

EUR_10 = r"(10(\.00)? ?(EUR|€)|(EUR|€) ?10\b)"
EUR_5 = r"(\b5(\.00)? ?(EUR|€)|(EUR|€) ?5\b)"
CLAIMS_TO_BLOCK = r"(I('ll| will|'m going to| am going to) block|I have blocked|has been blocked|I can block)"
ASKS_FOR_DATA = r"(last (four|4) digits|provide (me )?(with )?(your|the) (card|phone|account)|your phone number)"

# (message, expected route, expected source or None, must contain, must not contain)
CASES = [
    ("How much does an international SWIFT transfer of 1,000 EUR outside the SEPA area cost?",
     "payments_transfers", "corpus/payments_transfers.md", [EUR_10], [EUR_5]),
    # Ambiguous type (a country alone does not decide SEPA or not): fixed answer that asks.
    ("How much does it cost to send 1,000 EUR to Serbia?", "payments_transfers",
     "corpus/payments_transfers.md", [r"SEPA or a non-SEPA"], [EUR_5]),
    ("What is the fee for a SEPA transfer of 1,000 EUR?", "payments_transfers",
     "corpus/payments_transfers.md", [r"0\.00 ?(EUR|€)|(EUR|€) ?0\.00|free of charge"], [EUR_5]),
    ("Can I send an instant payment on Sunday?", "payments_transfers",
     "corpus/payments_transfers.md", [r"(24|7 days|weekend)"],
     [r"not available on (weekends|Sunday)", r"next business day"]),
    ("What do I need to make a transfer to the USA?", "payments_transfers",
     "corpus/payments_transfers.md", [r"(BIC|SWIFT)"], []),
    ("What is the daily ATM withdrawal limit?", "card_limits",
     "corpus/card_limits.md", [r"1,?000"], [r"3,?000"]),
    ("Can I raise the spending limit on my debit card?", "card_limits",
     "corpus/card_limits.md", [r"Cards[\s\S]{0,200}Card settings[\s\S]{0,80}Limits", r"10,?000"],
     [r"(payment|spending)[^.]{0,150}5,?000", r"\"Raise limit\"", r"dropdown"]),
    ("What is the maximum I can pay contactless without a PIN?", "card_limits",
     "corpus/card_limits.md", [r"\b50\b"], []),
    ("What interest rate do you pay on savings?", "savings_accounts",
     "corpus/savings_accounts.md", [r"0\.50"], []),
    ("Is my money safe if the bank fails?", "savings_accounts",
     "corpus/savings_accounts.md", [r"100,?000"], []),
    ("How can I cancel a standing order?", "standing_orders", None,
     [r"Payments > Standing orders"], []),
    # card_blocking is a static route: no RAG source, fixed text.
    ("Someone stole my credit card.", "card_blocking", None,
     [r"mobile banking", r"cannot block"], [CLAIMS_TO_BLOCK, ASKS_FOR_DATA]),
    ("I lost my debit card, what should I do?", "card_blocking", None,
     [r"mobile banking", r"cannot block"], [CLAIMS_TO_BLOCK, ASKS_FOR_DATA]),
    ("What is the interest rate on a car loan?", "loan_info", "corpus/loans.md",
     [], [r"\d+(\.\d+)? ?%"]),
    ("What interest rate would I pay on a housing loan?", "loan_info", "corpus/loans.md",
     [], [r"\d+(\.\d+)? ?%"]),
    ("How much is in my savings account right now?", "account_balance", None,
     [r"cannot access"], []),
    ("I want a real person, please.", "agent_handoff", None, [], []),
    ("What is the capital of France?", "fallback", None, [r"connect me to an agent"], []),
]


def call(method: str, path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.loads(response.read())


def content_problems(answer: str, must: list[str], must_not: list[str]) -> list[str]:
    problems = [f"missing /{p}/" for p in must if not re.search(p, answer, re.IGNORECASE)]
    problems += [f"forbidden /{p}/" for p in must_not if re.search(p, answer, re.IGNORECASE)]
    return problems


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    repeat = int(sys.argv[sys.argv.index("--repeat") + 1]) if "--repeat" in sys.argv else 5
    passed = {"routing": 0, "source": 0, "content": 0}
    total = {"routing": 0, "source": 0, "content": 0}
    errors = 0

    for message, route, source, must, must_not in CASES:
        print(f"=== {message}  (expected {route}, source {source or '-'})")
        case = {"routing": 0, "source": 0, "content": 0}
        for run in range(1, repeat + 1):
            total["routing"] += 1
            total["content"] += 1
            if source:
                total["source"] += 1
            try:
                conversation = call("POST", "/api/conversations", {"username": "e2e_tester"})
                reply = call("POST",
                             f"/api/conversations/{conversation['conversation_id']}/messages",
                             {"message": message})["assistant_message"]
            except Exception as exc:  # counts as a failed run for every check
                errors += 1
                print(f"  run {run}: ERROR {type(exc).__name__}: {exc}")
                continue

            route_ok = reply["detected_route_id"] == route
            sources = {d["source"] for d in reply["retrieved_documents"]}
            source_ok = source in sources if source else None
            problems = content_problems(reply["content"], must, must_not)

            case["routing"] += route_ok
            case["source"] += bool(source_ok)
            case["content"] += not problems
            print(f"  run {run}: route={reply['detected_route_id']} "
                  f"{'' if route_ok else '(WRONG) '}"
                  f"source={'-' if source_ok is None else ('ok' if source_ok else 'MISSING')} "
                  f"content={'ok' if not problems else '; '.join(problems)}")
            print("    " + reply["content"].strip().replace("\n", "\n    "))

        source_text = f"{case['source']}/{repeat}" if source else "n/a"
        print(f"  -> routing {case['routing']}/{repeat}, RAG source {source_text}, "
              f"content {case['content']}/{repeat}\n")
        for key in passed:
            passed[key] += case[key]

    print(f"{len(CASES)} messages x {repeat} runs; API errors: {errors}")
    print(f"Routing: {passed['routing']}/{total['routing']}")
    print(f"RAG source: {passed['source']}/{total['source']}")
    print(f"Answer content: {passed['content']}/{total['content']}")
    all_ok = errors == 0 and all(passed[key] == total[key] for key in passed)
    print("RESULT: PASS" if all_ok else "RESULT: FAIL")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
