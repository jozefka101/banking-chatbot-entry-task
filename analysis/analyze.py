"""Task 3 - conversation history analysis.

Reads the official Excel export (History -> Export Excel) of the 100 baseline
conversations, joins it with two small hand-made label files and writes:

  output/exchanges.csv  one row per user message + assistant reply
  output/metrics.md     every number quoted in README.md
  figures/*.png         the charts used in README.md

Usage (from the repository root):
    pip install -r analysis/requirements.txt
    python analysis/analyze.py
"""

import json
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # write PNG files, no window
import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(__file__).resolve().parent
EXPORT_FILE = HERE / "data" / "chatbot-conversations-baseline.xlsx"
INTENT_LABELS = HERE / "labels" / "expected_intents.csv"
ANSWER_ISSUES = HERE / "labels" / "answer_issues.csv"
FIGURES = HERE / "figures"
OUTPUT = HERE / "output"

RAG_ROUTES = {"card_blocking", "loan_info"}
CONDITION_WORDS = r"cloud|clear|rain|snow|fog|overcast|drizzle|thunder|sunny"

# Outcome categories, checked in this order (first match wins).
OUT_OF_SCOPE = "Out-of-scope topic"
CONTEXT_LOST = "Context lost (follow-up)"
WRONG_ROUTE = "Wrong route"
ACTION_FAILED = "Action failed"
BAD_ANSWER = "Wrong answer on correct route"
NO_CAPABILITY = "Capability not available"
OK = "OK"
OUTCOME_ORDER = [OK, NO_CAPABILITY, BAD_ANSWER, ACTION_FAILED,
                 WRONG_ROUTE, CONTEXT_LOST, OUT_OF_SCOPE]


# ---------------------------------------------------------------- loading

def load_export() -> tuple[pd.DataFrame, pd.DataFrame]:
    conversations = pd.read_excel(EXPORT_FILE, sheet_name="Conversations")
    messages = pd.read_excel(EXPORT_FILE, sheet_name="Messages")
    return conversations, messages


def build_exchanges(messages: pd.DataFrame) -> pd.DataFrame:
    """Pair every user message with the assistant reply that follows it."""
    rows = []
    messages = messages.sort_values(["conversation_id", "created_at"])

    for conversation_id, group in messages.groupby("conversation_id"):
        # Welcome messages are generated automatically, not answers to the user.
        group = group[group["route_id"] != "welcome"]
        records = group.to_dict("records")
        turn = 0

        for user_row, reply in zip(records, records[1:]):
            if user_row["role"] != "user" or reply["role"] != "assistant":
                continue

            turn += 1
            action = (json.loads(reply["action_result"])
                      if isinstance(reply["action_result"], str) else None)
            documents = json.loads(reply["retrieved_documents"])

            rows.append({
                "conversation_id": conversation_id,
                "turn": turn,
                "is_anonymous": pd.isna(reply["user_id"]),
                "username": reply["username"],
                "created_at": user_row["created_at"],
                "user_message": user_row["content"],
                "answer": reply["content"],
                "detected_route": reply["route_id"],
                "rating": reply["rating"] if isinstance(reply["rating"], str) else "unrated",
                "handoff_requested": bool(reply["handoff_requested"]),
                "rag_sources": ";".join(d["source"] for d in documents),
                "action_ok": None if action is None else bool(action["ok"]),
                "action_error": None if action is None else action.get("error"),
                "action_variables": None if action is None else action.get("variables", {}),
            })

    return pd.DataFrame(rows)


def add_labels(exchanges: pd.DataFrame) -> pd.DataFrame:
    intents = pd.read_csv(INTENT_LABELS)
    issues = pd.read_csv(ANSWER_ISSUES)

    # Guard against typos in the hand-made label files.
    unlabelled = set(exchanges["user_message"]) - set(intents["user_message"])
    unused = set(intents["user_message"]) - set(exchanges["user_message"])
    if unlabelled or unused:
        raise ValueError(f"Label mismatch. Unlabelled: {unlabelled}. Unused labels: {unused}")

    pairs = set(zip(exchanges["user_message"], exchanges["answer"]))
    for row in issues.itertuples():
        if (row.user_message, row.assistant_answer) not in pairs:
            raise ValueError(f"answer_issues.csv row not found in data: {row.user_message!r}")

    exchanges = exchanges.merge(intents[["user_message", "expected_intent", "expected_route"]],
                                on="user_message", how="left")
    exchanges = exchanges.merge(issues.rename(columns={"assistant_answer": "answer",
                                                       "issue": "manual_issue"}),
                                on=["user_message", "answer"], how="left")
    return exchanges


# ---------------------------------------------------------------- checks

def action_value_mismatch(row) -> bool:
    """True if the answer states a different value than the action returned."""
    variables = row["action_variables"]
    if not row["action_ok"] or not variables:
        return False

    numbers_in_answer = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", row["answer"])]

    if row["detected_route"] == "redis_counter":
        return float(variables["counter_value"]) not in numbers_in_answer
    if row["detected_route"] == "weather_lookup":
        return float(variables["temperature"]) not in numbers_in_answer
    return False


def unsupported_weather_detail(row) -> bool:
    """True if the answer describes conditions the action never returned."""
    if row["detected_route"] != "weather_lookup" or not row["action_ok"]:
        return False
    mentions_condition = re.search(CONDITION_WORDS, row["answer"], re.IGNORECASE)
    return bool(mentions_condition) and "weather_description" not in row["action_variables"]


def outcome(row) -> str:
    if row["expected_intent"].startswith("out_of_scope"):
        return OUT_OF_SCOPE
    if row["detected_route"] != row["expected_route"]:
        return CONTEXT_LOST if row["turn"] > 1 else WRONG_ROUTE
    if row["action_ok"] is False:
        return ACTION_FAILED
    if row["value_mismatch"] or isinstance(row["manual_issue"], str):
        return BAD_ANSWER
    if row["expected_route"] == "account_balance":
        return NO_CAPABILITY
    return OK


def add_checks(exchanges: pd.DataFrame) -> pd.DataFrame:
    exchanges["route_correct"] = exchanges["detected_route"] == exchanges["expected_route"]
    exchanges["rag_without_sources"] = (exchanges["detected_route"].isin(RAG_ROUTES)
                                        & (exchanges["rag_sources"] == ""))
    exchanges["value_mismatch"] = exchanges.apply(action_value_mismatch, axis=1)
    exchanges["unsupported_detail"] = exchanges.apply(unsupported_weather_detail, axis=1)
    exchanges["outcome"] = exchanges.apply(outcome, axis=1)
    return exchanges


# ---------------------------------------------------------------- metrics

def pct(part, whole) -> str:
    return f"{100 * part / whole:.1f} %" if whole else "n/a"


def md_table(frame: pd.DataFrame) -> str:
    frame = frame.reset_index()
    header = "| " + " | ".join(str(c) for c in frame.columns) + " |"
    divider = "|" + "---|" * len(frame.columns)
    body = ["| " + " | ".join(str(v) for v in row) + " |" for row in frame.itertuples(index=False)]
    return "\n".join([header, divider, *body])


def rating_table(exchanges: pd.DataFrame, by: str) -> pd.DataFrame:
    table = pd.crosstab(exchanges[by], exchanges["rating"])
    for column in ["positive", "negative", "unrated"]:
        if column not in table:
            table[column] = 0
    table = table[["positive", "negative", "unrated"]]
    table["total"] = table.sum(axis=1)
    rated = table["positive"] + table["negative"]
    table["positive_share_of_rated"] = [pct(p, r) for p, r in zip(table["positive"], rated)]
    return table.sort_values("total", ascending=False)


def write_metrics(conversations: pd.DataFrame, messages: pd.DataFrame,
                  exchanges: pd.DataFrame) -> None:
    n = len(exchanges)
    rated = exchanges[exchanges["rating"] != "unrated"]
    in_scope = exchanges[~exchanges["expected_intent"].str.startswith("out_of_scope")]
    handoff_wanted = exchanges[exchanges["expected_route"] == "agent_handoff"]
    turns_per_conversation = exchanges.groupby("conversation_id")["turn"].max()

    lines = ["# Generated metrics (do not edit - produced by analyze.py)", ""]

    lines += ["## Dataset", "",
              f"- conversations: {len(conversations)}",
              f"- messages: {len(messages)} "
              f"(user {int((messages.role == 'user').sum())}, "
              f"assistant {int((messages.role == 'assistant').sum())}, "
              f"of which welcome {int((messages.route_id == 'welcome').sum())})",
              f"- exchanges (user message + reply): {n}",
              f"- distinct user messages: {exchanges.user_message.nunique()}",
              f"- distinct assistant answers: {exchanges.answer.nunique()}",
              f"- anonymous conversations: {int(conversations.user_id.isna().sum())}",
              f"- known users with conversations: {conversations.username.nunique()}",
              f"- conversations per known user: {sorted(int(v) for v in conversations.username.value_counts().unique())}",
              f"- exchanges per conversation: {turns_per_conversation.value_counts().sort_index().to_dict()}",
              f"- period: {conversations.created_at.min()} .. {conversations.created_at.max()}",
              f"- gaps between conversation starts: "
              f"{conversations.sort_values('created_at').created_at.diff().value_counts().to_dict()}",
              ""]

    route_counts = exchanges["detected_route"].value_counts().rename("exchanges").to_frame()
    route_counts["share"] = [pct(v, n) for v in route_counts["exchanges"]]
    lines += ["## Detected routes", "", md_table(route_counts), ""]

    fallback = exchanges[exchanges.detected_route == "fallback"]
    handoffs = exchanges[exchanges.handoff_requested]
    lines += ["## Fallback and handoff", "",
              f"- fallback answers: {len(fallback)} ({pct(len(fallback), n)})",
              f"- fallback for out-of-scope topics: "
              f"{int(fallback.expected_intent.str.startswith('out_of_scope').sum())}",
              f"- fallback for topics a route exists for: "
              f"{int((~fallback.expected_intent.str.startswith('out_of_scope')).sum())}",
              f"- handoffs performed: {len(handoffs)} ({pct(len(handoffs), n)})",
              f"- messages asking for a human (labelled): {len(handoff_wanted)}",
              f"- of those handed off: {int(handoff_wanted.handoff_requested.sum())} "
              f"({pct(handoff_wanted.handoff_requested.sum(), len(handoff_wanted))})",
              f"- missed handoffs went to: {handoff_wanted[~handoff_wanted.handoff_requested].detected_route.value_counts().to_dict()}",
              f"- conversations with status handoff_requested: "
              f"{int((conversations.status == 'handoff_requested').sum())}",
              f"- handed_to_agent differs from handoff_requested in "
              f"{int((messages.handed_to_agent != messages.handoff_requested).sum())} messages",
              ""]

    lines += ["## Ratings", "",
              f"- rated exchanges: {len(rated)} of {n} ({pct(len(rated), n)})",
              f"- positive: {int((rated.rating == 'positive').sum())}, "
              f"negative: {int((rated.rating == 'negative').sum())}, "
              f"positive share of rated: {pct((rated.rating == 'positive').sum(), len(rated))}",
              "", "### By detected route", "", md_table(rating_table(exchanges, "detected_route")),
              "", "### By user type", "",
              md_table(rating_table(exchanges.assign(
                  user_type=exchanges.is_anonymous.map({True: "anonymous", False: "known"})),
                  "user_type")),
              "", "### By outcome", "", md_table(rating_table(exchanges, "outcome")),
              "", "### By turn", "", md_table(rating_table(exchanges, "turn")),
              "", "### Users who never rate", "",
              f"{sorted(exchanges.groupby('username').rating.apply(lambda r: (r == 'unrated').all()).loc[lambda s: s].index)}",
              ""]

    lines += ["## Routing against labelled intent (labels are the analyst's interpretation)", "",
              f"- route matches label: {int(exchanges.route_correct.sum())} of {n} "
              f"({pct(exchanges.route_correct.sum(), n)})",
              f"- in-scope messages only: {int(in_scope.route_correct.sum())} of {len(in_scope)} "
              f"({pct(in_scope.route_correct.sum(), len(in_scope))})",
              "", md_table(pd.crosstab(exchanges.expected_route, exchanges.detected_route)), "",
              "### Same message, different routes", ""]
    routes_per_message = exchanges.groupby("user_message").detected_route.agg(
        lambda r: r.value_counts().to_dict())
    inconsistent = routes_per_message[routes_per_message.map(len) > 1]
    lines += [f"- `{msg}` -> {routes}" for msg, routes in inconsistent.items()]
    lines += ["", "### Follow-up message 'What documents do I need?'", "",
              f"{exchanges[exchanges.turn > 1].detected_route.value_counts().to_dict()}", ""]

    outcomes = exchanges.outcome.value_counts().reindex(OUTCOME_ORDER, fill_value=0)
    lines += ["## Outcome categories", "",
              md_table(pd.DataFrame({"exchanges": outcomes,
                                     "share": [pct(v, n) for v in outcomes]})), "",
              f"- negative ratings explained by a non-OK outcome: "
              f"{int(((exchanges.rating == 'negative') & (exchanges.outcome != OK)).sum())} of "
              f"{int((exchanges.rating == 'negative').sum())}", ""]

    actions = exchanges[exchanges.action_ok.notna()]
    lines += ["## Quality checks", "",
              f"- RAG route answered without retrieved sources: {int(exchanges.rag_without_sources.sum())}",
              f"- RAG sources used: {exchanges.rag_sources[exchanges.rag_sources != ''].value_counts().to_dict()}",
              f"- action results: {len(actions)}, failed: {int((actions.action_ok == False).sum())} "
              f"(errors: {actions.action_error.dropna().value_counts().to_dict()})",
              f"- answer states a different value than the action: {int(exchanges.value_mismatch.sum())}",
              f"- weather answer describes conditions not returned by the action: "
              f"{int(exchanges.unsupported_detail.sum())}",
              f"- manually flagged answers: {int(exchanges.manual_issue.notna().sum())} "
              f"({exchanges.manual_issue.dropna().value_counts().to_dict()})",
              f"- distinct answer texts per route: "
              f"{exchanges.groupby('detected_route').answer.nunique().to_dict()}",
              ""]

    redis = exchanges[exchanges.detected_route == "redis_counter"].sort_values("created_at")
    lines += ["### Redis counter values in time order", "",
              md_table(pd.DataFrame({
                  "created_at": redis.created_at.astype(str),
                  "user": redis.username.fillna("anonymous"),
                  "redis_key": redis.action_variables.map(lambda v: v["redis_key"]),
                  "counter_value": redis.action_variables.map(lambda v: v["counter_value"]),
                  "answer": redis.answer}).set_index("created_at")), ""]

    per_user = exchanges.assign(user=exchanges.username.fillna("anonymous")).groupby("user").agg(
        exchanges=("turn", "size"),
        distinct_messages=("user_message", "nunique"),
        negative=("rating", lambda r: int((r == "negative").sum())),
        wrong_route=("route_correct", lambda r: int((~r).sum())))
    lines += ["## Per user", "", md_table(per_user), ""]

    (OUTPUT / "metrics.md").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- charts

def chart_routing_matrix(exchanges: pd.DataFrame) -> None:
    order = ["card_blocking", "loan_info", "account_balance", "small_talk",
             "agent_handoff", "redis_counter", "weather_lookup", "fallback"]
    matrix = pd.crosstab(exchanges.expected_route, exchanges.detected_route).reindex(
        index=order, columns=order, fill_value=0)

    fig, ax = plt.subplots(figsize=(8.5, 6.5))
    ax.imshow(matrix.values, cmap="Blues")
    for i, expected in enumerate(order):
        for j, detected in enumerate(order):
            value = matrix.iloc[i, j]
            if value:
                off_diagonal = i != j
                ax.text(j, i, value, ha="center", va="center", fontsize=11,
                        color="#b00020" if off_diagonal else
                        ("white" if value > matrix.values.max() / 2 else "black"),
                        fontweight="bold" if off_diagonal else "normal")
    ax.set_xticks(range(len(order)), order, rotation=35, ha="right")
    ax.set_yticks(range(len(order)), order)
    ax.set_xlabel("Detected route (what the bot did)")
    ax.set_ylabel("Expected route (analyst label)")
    ax.set_title("Routing: expected vs. detected route (110 exchanges)\n"
                 "red = mismatch; 'fallback' row = topics no route covers")
    fig.tight_layout()
    fig.savefig(FIGURES / "01_routing_matrix.png", dpi=150)
    plt.close(fig)


def chart_outcomes(exchanges: pd.DataFrame) -> None:
    table = pd.crosstab(exchanges.outcome, exchanges.rating).reindex(OUTCOME_ORDER, fill_value=0)
    table = table.reindex(columns=["positive", "unrated", "negative"], fill_value=0)

    fig, ax = plt.subplots(figsize=(9, 5))
    left = pd.Series(0, index=table.index)
    colors = {"positive": "#2e7d32", "unrated": "#bdbdbd", "negative": "#c62828"}
    for rating in table.columns:
        ax.barh(table.index, table[rating], left=left, color=colors[rating], label=rating)
        left += table[rating]
    for y, total in enumerate(left):
        ax.text(total + 0.5, y, str(total), va="center")
    ax.set_xlim(0, left.max() * 1.1)
    ax.set_xlabel("Exchanges")
    ax.set_title("What happened in each exchange, and how users rated it")
    ax.legend(title="User rating", loc="upper right")
    fig.tight_layout()
    fig.savefig(FIGURES / "02_outcomes_by_rating.png", dpi=150)
    plt.close(fig)


def chart_rating_by_route(exchanges: pd.DataFrame) -> None:
    table = rating_table(exchanges, "detected_route")[["positive", "unrated", "negative"]]
    table = table.loc[table.sum(axis=1).sort_values().index]

    fig, ax = plt.subplots(figsize=(9, 5))
    left = pd.Series(0, index=table.index)
    colors = {"positive": "#2e7d32", "unrated": "#bdbdbd", "negative": "#c62828"}
    for rating in table.columns:
        ax.barh(table.index, table[rating], left=left, color=colors[rating], label=rating)
        left += table[rating]
    ax.set_xlabel("Exchanges")
    ax.set_title("User ratings by detected route")
    ax.legend(title="User rating", loc="lower right")
    fig.tight_layout()
    fig.savefig(FIGURES / "03_rating_by_route.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------- main

def main() -> None:
    FIGURES.mkdir(exist_ok=True)
    OUTPUT.mkdir(exist_ok=True)

    conversations, messages = load_export()
    exchanges = add_checks(add_labels(build_exchanges(messages)))

    exchanges.drop(columns=["action_variables"]).to_csv(
        OUTPUT / "exchanges.csv", index=False, encoding="utf-8")
    write_metrics(conversations, messages, exchanges)
    chart_routing_matrix(exchanges)
    chart_outcomes(exchanges)
    chart_rating_by_route(exchanges)

    print(f"Analysed {len(conversations)} conversations / {len(exchanges)} exchanges.")
    print(f"Wrote {OUTPUT / 'metrics.md'}, {OUTPUT / 'exchanges.csv'} and figures in {FIGURES}")


if __name__ == "__main__":
    main()
