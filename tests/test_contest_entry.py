"""Tests for bot/actions/contest_entry.py against a real Redis.

Each test uses its own random contest_id and deletes its keys afterwards, so the
real contest (najbrzi_prst_2026) is never touched.

Run inside the API container (it has Redis and the project's dependencies):
    docker compose cp tests api:/tmp/tests
    docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/tests/test_contest_entry.py
"""

import json
import os
import subprocess
import sys
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, "/app/bot/actions")

import contest_entry  # noqa: E402
from core.actions_sdk import ActionInput, get_redis_client  # noqa: E402

PRIZES = ["car", "laptop", "mobile phone", "keychain", "keychain", "keychain"]
SCRIPT = Path("/app/bot/actions/contest_entry.py")


def make_input(contest_id, user_id=None, username=None, conversation_id="conv-1",
               text="I want to enter the prize game"):
    return ActionInput.model_validate({
        "event": "route_entry",
        "user": {"user_id": user_id, "username": username,
                 "is_anonymous": not (user_id or username)},
        "conversation": {"conversation_id": conversation_id},
        "message": {"text": text},
        "route": {"id": "najbrzi_prst", "name": "Najbrzi prst Prize Game"},
        "config": {"contest_id": contest_id, "prizes": PRIZES},
    })


def enter(contest_id, user_id=None, username=None, text="I want to enter the prize game"):
    return contest_entry.handle(make_input(contest_id, user_id, username, text=text))


class Contest:
    """A fresh, empty contest that is deleted afterwards."""

    def __enter__(self):
        self.id = f"test_{uuid.uuid4().hex[:8]}"
        return self.id

    def __exit__(self, *exc):
        redis = get_redis_client()
        redis.delete(f"contest:{self.id}:participants", f"contest:{self.id}:entries")


def stored_entries(contest_id):
    raw = get_redis_client().lrange(f"contest:{contest_id}:entries", 0, -1)
    return [json.loads(item) for item in raw]


# --- tests -----------------------------------------------------------------

ENTRY_REQUESTS = [
    "I want to enter the prize game",
    "Sign me up for the Najbrzi prst contest",
    "I'd like to take part in the fastest finger game",
    "Count me in for the giveaway",
    "Please enter me in the prize game",
    "I would like to register for the competition",
    "Can you sign me up?",
    "Add me to the prize draw",
    "Prijavi me u nagradnu igru",
    "Želim sudjelovati u nagradnoj igri",
    # Contractions must not be mistaken for single quotation marks.
    "I'd like to enter the prize game",
    "Sign me up",
    "I want to participate in the prize game",
]

QUESTIONS = [
    "Who can take part in the prize game and what can I win?",
    "How do I take part in the prize game?",
    "How can I enter the contest?",
    "Tell me about the fastest finger contest",
    "Can I join the prize game twice?",
    "What are the rules of the prize game?",
    "I want to know the rules of the prize game",
    "Did I win something?",
    "Please don't sign me up",
    "Do not enter me into the prize game",
    "I don’t want to take part, just tell me the rules",
    "Nemoj me prijaviti",
    # Questions that contain an entry phrase are not consent (independent review).
    "What happens if I want to enter the prize game?",
    'What does "sign me up" mean?',
    "Can you explain how to sign me up?",
    # Text in single quotation marks is a quotation, not a request.
    "I saw 'sign me up' on the screen",
    "The phrase 'sign me up' appears in the instructions",
    "I saw ‘sign me up’ on the screen",
    'The phrase "sign me up" appears in the instructions',
    # The documented conservative rule: "if" makes it a question, not consent.
    "Sign me up if possible",
    "What happens if I enter the prize game?",
]

# Requests about something else that the router can still send to this route.
UNRELATED_REQUESTS = [
    "Sign me up for the newsletter.",
    "Add me to the mailing list.",
    "Register me for internet banking",
]

# Negations, with and without the apostrophe, in English and Croatian.
NEGATED_REQUESTS = [
    "Don't sign me up",
    "I didn't sign up for the prize game",
    "I won't let you sign me up",
    "You cannot sign me up",
    "You can't sign me up.",
    "You can’t sign me up.",
    "I'd rather you didn't sign me up for the prize game.",
    "I wouldn't want you to sign me up.",
    "I don't want to enter the prize game.",
    "I do not want to participate.",
    "Ne želim sudjelovati u nagradnoj igri",
]

NOT_ENTRIES = QUESTIONS + UNRELATED_REQUESTS + NEGATED_REQUESTS


def test_explicit_requests_and_questions_are_told_apart():
    for text in ENTRY_REQUESTS:
        assert contest_entry.is_entry_request(text), text
    for text in NOT_ENTRIES:
        assert not contest_entry.is_entry_request(text), text


def snapshot(contest_id):
    redis = get_redis_client()
    return (redis.lrange(f"contest:{contest_id}:entries", 0, -1),
            redis.hgetall(f"contest:{contest_id}:participants"))


def test_question_gets_fixed_rules_and_records_nothing():
    with Contest() as cid:
        for text in NOT_ENTRIES:
            result = enter(cid, user_id="U1", text=text)
            message = result.assistant_message_override
            assert result.ok and result.variables["outcome"] == "info", text
            assert result.variables["recorded"] is False
            assert "Only known (signed-in) users can take part" in message
            assert "only once" in message
            assert "1. car, 2. laptop, 3. mobile phone, 4. keychain" in message
            assert "you have not entered the prize game yet" in message
        assert stored_entries(cid) == []
        # The same user can still enter afterwards and gets the first prize.
        assert enter(cid, user_id="U1").variables["prize"] == "car"


def test_questions_with_entry_phrases_do_not_touch_redis_or_prizes():
    with Contest() as cid:
        assert enter(cid, user_id="U1").variables["prize"] == "car"
        before = snapshot(cid)
        # Questions, quotations, unrelated sign-ups and negations from a user who has
        # not entered yet: nothing may be written and no prize may be used.
        for text in NOT_ENTRIES:
            result = enter(cid, user_id="U2", text=text)
            assert result.variables["outcome"] == "info", text
            assert result.variables["recorded"] is False
        assert snapshot(cid) == before
        # The next real entry still gets the second prize.
        assert enter(cid, user_id="U2").variables["prize"] == "laptop"


def test_status_inquiry_is_read_only_and_shows_only_own_result():
    with Contest() as cid:
        for n in range(1, 8):
            enter(cid, user_id=f"U{n}")
        before = snapshot(cid)

        winner = enter(cid, user_id="U1", text="Did I win something?")
        assert winner.variables["status"] == "entered"
        assert "won prize number 1: car" in winner.assistant_message_override
        assert "laptop" not in winner.assistant_message_override.split("About")[0]

        last = enter(cid, user_id="U7", text="Did I win something?")
        assert "no prize was assigned" in last.assistant_message_override

        newcomer = enter(cid, user_id="U99", text="Did I win something?")
        assert newcomer.variables["status"] == "not_entered"
        assert "entry number" not in newcomer.assistant_message_override

        anonymous = enter(cid, text="Did I win something?")
        assert "Your status" not in anonymous.assistant_message_override

        # The status is found by username too (the other identity of the same user).
        by_name = enter(cid, username="nobody", text="What did I win?")
        assert by_name.variables["status"] == "not_entered"

        assert snapshot(cid) == before  # nothing was written


def test_anonymous_user_is_rejected_and_nothing_is_stored():
    with Contest() as cid:
        result = enter(cid)
        assert result.ok
        assert result.variables["outcome"] == "rejected_anonymous"
        assert "known" in result.assistant_message_override
        assert stored_entries(cid) == []


def test_six_prizes_are_awarded_in_order_then_pool_is_exhausted():
    with Contest() as cid:
        results = [enter(cid, user_id=f"U{n}") for n in range(1, 9)]

        for n, result in enumerate(results[:6], start=1):
            assert result.variables["outcome"] == "won"
            assert result.variables["recorded"] is True
            assert result.variables["entry_number"] == n
            assert result.variables["prize"] == PRIZES[n - 1]
            assert PRIZES[n - 1] in result.assistant_message_override

        for result in results[6:]:
            assert result.variables["outcome"] == "pool_exhausted"
            assert result.variables["recorded"] is True
            assert result.variables["prize"] is None
            assert "exhausted" in result.assistant_message_override
            assert "Congratulations" not in result.assistant_message_override

        stored = stored_entries(cid)
        assert [e["entry_number"] for e in stored] == list(range(1, 9))
        # Every ActionResult matches the record Redis actually stored.
        for result, entry in zip(results, stored):
            assert result.variables["entry_number"] == entry["entry_number"]
            assert result.variables["prize"] == entry["prize"]
            assert result.variables["recorded_at_ms"] == entry["recorded_at_ms"]
            assert result.variables["entry_conversation_id"] == entry["conversation_id"]


def test_second_entry_of_same_user_returns_first_result_and_changes_nothing():
    with Contest() as cid:
        first = enter(cid, user_id="U1")
        enter(cid, user_id="U2")
        again = enter(cid, user_id="U1")

        assert first.variables["outcome"] == "won"
        assert again.variables["outcome"] == "already_entered"
        assert again.variables["recorded"] is False
        assert again.variables["entry_number"] == 1
        assert again.variables["prize"] == "car"
        assert "already entered" in again.assistant_message_override
        assert len(stored_entries(cid)) == 2


def test_same_user_in_a_new_conversation_gets_the_first_result():
    with Contest() as cid:
        first = contest_entry.handle(make_input(cid, user_id="U1", conversation_id="conv-A"))
        before = snapshot(cid)
        again = contest_entry.handle(make_input(cid, user_id="U1", conversation_id="conv-B",
                                                text="Sign me up"))

        assert first.variables["outcome"] == "won" and first.variables["prize"] == "car"
        assert again.variables["outcome"] == "already_entered"
        assert again.variables["recorded"] is False
        assert again.variables["prize"] == "car"
        assert again.variables["entry_conversation_id"] == "conv-A"
        assert snapshot(cid) == before


def test_repeat_entry_after_pool_is_exhausted_says_no_prize():
    with Contest() as cid:
        for n in range(1, 8):
            enter(cid, user_id=f"U{n}")
        again = enter(cid, user_id="U7")
        assert again.variables["outcome"] == "already_entered"
        assert again.variables["prize"] is None
        assert "no prize was assigned" in again.assistant_message_override


def test_known_user_with_only_a_username_can_enter_once():
    with Contest() as cid:
        assert enter(cid, username="ana").variables["outcome"] == "won"
        assert enter(cid, username="ana").variables["outcome"] == "already_entered"
        assert enter(cid, username="marko").variables["outcome"] == "won"


def test_user_id_added_to_profile_later_cannot_enter_again():
    # The API can match a profile by username and then add a user ID to it.
    with Contest() as cid:
        assert enter(cid, username="ana").variables["outcome"] == "won"
        later = enter(cid, user_id="U9", username="ana")
        assert later.variables["outcome"] == "already_entered"
        # Now the user ID is linked as well, even with a changed username.
        renamed = enter(cid, user_id="U9", username="ana_new")
        assert renamed.variables["outcome"] == "already_entered"
        assert len(stored_entries(cid)) == 1


def test_entry_record_holds_identity_prize_and_order_but_keys_do_not():
    with Contest() as cid:
        enter(cid, user_id="U42", username="ivana")
        [entry] = stored_entries(cid)
        assert entry["user_id"] == "U42"
        assert entry["username"] == "ivana"
        assert entry["prize"] == "car"
        assert entry["entry_number"] == 1
        assert entry["recorded_at_ms"] > 0

        keys = get_redis_client().keys(f"contest:{cid}:*")
        assert all("U42" not in key and "ivana" not in key for key in keys)
        fields = get_redis_client().hkeys(f"contest:{cid}:participants")
        assert all("U42" not in field and "ivana" not in field for field in fields)


def test_concurrent_entries_of_many_users_never_share_a_prize():
    with Contest() as cid:
        with ThreadPoolExecutor(max_workers=40) as pool:
            results = list(pool.map(lambda n: enter(cid, user_id=f"U{n}"), range(100)))

        winners = [r for r in results if r.variables["outcome"] == "won"]
        assert len(winners) == 6
        assert sorted(r.variables["entry_number"] for r in winners) == [1, 2, 3, 4, 5, 6]
        for r in winners:
            assert r.variables["prize"] == PRIZES[r.variables["entry_number"] - 1]
        assert sum(r.variables["outcome"] == "pool_exhausted" for r in results) == 94

        entries = stored_entries(cid)
        assert len(entries) == 100
        assert len({e["user_id"] for e in entries}) == 100
        assert [e["entry_number"] for e in entries] == list(range(1, 101))


def test_concurrent_entries_of_the_same_user_record_only_one():
    with Contest() as cid:
        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(lambda _: enter(cid, user_id="U1"), range(30)))

        assert sum(r.variables["recorded"] for r in results) == 1
        assert {r.variables["prize"] for r in results} == {"car"}
        assert len(stored_entries(cid)) == 1


def test_redis_unavailable_gives_safe_error_without_prize():
    original = os.environ.get("REDIS_URL")
    os.environ["REDIS_URL"] = "redis://127.0.0.1:1/0"  # nothing listens here
    try:
        result = enter("test_no_redis", user_id="U1")
        question = enter("test_no_redis", user_id="U1", text="Did I win something?")
    finally:
        if original is None:
            del os.environ["REDIS_URL"]
        else:
            os.environ["REDIS_URL"] = original

    assert result.ok is False
    assert result.variables["outcome"] == "error"
    assert result.variables["recorded"] is None  # write outcome unknown, not "not recorded"
    assert "prize" not in result.variables
    message = result.assistant_message_override
    assert "cannot promise" in message and "Congratulations" not in message
    assert "U1" not in result.error and "127.0.0.1" not in result.error

    # A status question without Redis: rules only, no result claimed either way.
    assert question.ok is False
    assert question.variables["status"] == "unavailable"
    assert "could not check your entry status" in question.assistant_message_override
    assert "won" not in question.assistant_message_override.split("About")[0]


def test_script_runs_as_subprocess_like_the_api_does():
    with Contest() as cid:
        payload = make_input(cid, user_id="U1").model_dump_json()
        completed = subprocess.run([sys.executable, str(SCRIPT)], input=payload,
                                   capture_output=True, text=True, timeout=10,
                                   env={**os.environ, "PYTHONPATH": "/app"})
        assert completed.returncode == 0, completed.stderr
        result = json.loads(completed.stdout)
        assert result["ok"] and result["variables"]["prize"] == "car"


# --- runner ----------------------------------------------------------------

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
