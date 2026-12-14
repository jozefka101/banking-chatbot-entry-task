"""Replay the distinct historical user messages through a semantic router.

Only the router runs (embeddings via Ollama): no LLM call, no action, and nothing
is written to the database. It answers: would a given routes.yaml/settings.yaml
route these messages the way the history shows?

Optional argument: the bot directory (default: bot). The report uses the ORIGINAL
bot/ from the repository, from before Tasks 1 and 2 (see analysis/README.md).

It must run inside the API container (it needs the platform code and Ollama):

    docker compose cp analysis/labels/expected_intents.csv api:/tmp/expected_intents.csv
    docker compose cp analysis/replay_router.py api:/tmp/replay_router.py
    docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/replay_router.py [bot_dir]
"""

import csv
import sys

from core.config_loader import load_bot_config
from core.semantic_router import SemanticRouter

LABELS_FILE = "/tmp/expected_intents.csv"


def main() -> None:
    bot_dir = sys.argv[1] if len(sys.argv) > 1 else "bot"
    router = SemanticRouter.from_config(load_bot_config(bot_dir))

    with open(LABELS_FILE, encoding="utf-8") as file:
        labels = list(csv.DictReader(file))

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["user_message", "expected_route", "current_route", "confidence",
                     "matched_example", "runner_up_route", "runner_up_score"])

    for label in labels:
        result = router.route(label["user_message"])
        runner_up = next((m for m in result.top_matches if m.route_id != result.route_id), None)
        writer.writerow([
            label["user_message"],
            label["expected_route"],
            result.route_id,
            f"{result.confidence:.3f}",
            result.matched_example,
            runner_up.route_id if runner_up else "",
            f"{runner_up.score:.3f}" if runner_up else "",
        ])


if __name__ == "__main__":
    main()
