"""Check that no routing test message was copied into the route examples.

If test messages were also route examples, the routing tests would measure
memory instead of generalisation. Compares lower-cased text without punctuation.

Optional argument: the bot directory (default: bot). Runs inside the API container:
    docker compose cp tests api:/tmp/tests
    docker compose exec -T api uv run python /tmp/tests/check_test_leakage.py
"""

import csv
import re
import sys
from pathlib import Path

import yaml

TESTS = Path(__file__).resolve().parent


def normalise(text: str) -> str:
    return re.sub(r"[^\w\s]", "", text.lower()).strip()


def main() -> None:
    bot_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "bot")
    routes = yaml.safe_load((bot_dir / "routes.yaml").read_text(encoding="utf-8"))["routes"]
    examples = {normalise(e): r["id"] for r in routes for e in r.get("examples", [])}

    # Leakage that matters: a test for a NEW route, a contest test or a held-out
    # message that is also a route example. Neighbour and history cases may equal an
    # ORIGINAL example on purpose: they check that existing routes still work.
    leaked, reused = [], []
    for name in ["routing_cases.csv", "routing_cases_holdout.csv"]:
        with open(TESTS / name, encoding="utf-8") as file:
            for row in csv.DictReader(file):
                route = examples.get(normalise(row["message"]))
                if route is None:
                    continue
                strict = name.endswith("holdout.csv") or row["group"].startswith(("new", "contest"))
                (leaked if strict else reused).append((name, row["group"], row["message"], route))

    print(f"{len(examples)} route examples compared with both test sets")
    print(f"Copied into examples (new-route, contest or held-out tests): {len(leaked)}")
    for name, group, message, route in leaked:
        print(f"  LEAKED: {name} [{group}] '{message}' = example of {route}")
    print(f"Neighbour/history tests equal to an existing example (intended regression checks): {len(reused)}")
    for name, group, message, route in reused:
        print(f"  - [{group}] '{message}' = example of {route}")

    sys.exit(1 if leaked else 0)


if __name__ == "__main__":
    main()
