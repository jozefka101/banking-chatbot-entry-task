"""Check that the semantic router sends test messages to the expected routes.

Only the router runs (embeddings via Ollama): no LLM call, no action, nothing is
written to the database. Use it after every change to bot/routes.yaml.

Run it inside the API container (it needs the platform code and Ollama):

    docker compose cp tests api:/tmp/tests
    docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/tests/check_routing.py

Optional arguments: path to a bot directory (default: bot) and a cases file
(default: routing_cases.csv next to this script). Exit code 1 if any case fails.
An expected route written as "!route_id" passes for any route except that one.
"""

import csv
import sys
from collections import defaultdict
from pathlib import Path

from core.config_loader import load_bot_config
from core.semantic_router import SemanticRouter

# A pass this close to the threshold is fragile; such cases are listed separately.
NARROW_MARGIN = 0.05


def main() -> int:
    bot_dir = sys.argv[1] if len(sys.argv) > 1 else "bot"
    cases_file = (Path(sys.argv[2]) if len(sys.argv) > 2
                  else Path(__file__).with_name("routing_cases.csv"))

    config = load_bot_config(bot_dir)
    router = SemanticRouter.from_config(config)
    threshold = config.settings.router.threshold

    with cases_file.open(encoding="utf-8") as file:
        cases = list(csv.DictReader(file))

    failures, narrow = [], []
    per_group = defaultdict(lambda: [0, 0])

    for case in cases:
        result = router.route(case["message"])
        expected = case["expected_route"]
        # "!route_id" means: any route except this one (used for false-positive checks).
        if expected.startswith("!"):
            passed = result.route_id != expected[1:]
        else:
            passed = result.route_id == expected
        group = case["group"].split(" (")[0]
        per_group[group][0] += passed
        per_group[group][1] += 1

        line = (f"{case['message']!r}: expected {case['expected_route']}, got {result.route_id} "
                f"({result.confidence:.3f}, matched {result.matched_example!r})")
        if not passed:
            failures.append(line)
        elif abs(result.confidence - threshold) < NARROW_MARGIN:
            narrow.append(line)

    print(f"Bot dir: {bot_dir}   threshold: {threshold}   cases: {len(cases)}")
    for group, (ok, total) in sorted(per_group.items()):
        print(f"  {group:<28} {ok:>3} / {total}")
    print(f"PASSED {len(cases) - len(failures)} / {len(cases)}")

    if failures:
        print("\nFAILED:")
        print("\n".join(f"  - {line}" for line in failures))
    if narrow:
        print(f"\nPASSED BUT WITHIN {NARROW_MARGIN} OF THE THRESHOLD:")
        print("\n".join(f"  - {line}" for line in narrow))

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
