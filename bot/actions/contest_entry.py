"""Entry into the "Najbrzi prst" (fastest finger) prize game.

How the state is modelled in Redis (all keys start with contest:<contest_id>:):

  participants  HASH  participant reference -> JSON entry record
                      Used to allow only one entry per user. A user can have
                      two references (from user ID and from username).
  entries       LIST  JSON entry records in the order they were recorded
                      The audit log: position in the list = entry number.

The whole check-and-record step is one Lua script. Redis runs a script
atomically, so two entries that arrive at the same time cannot get the same
entry number or prize, and one user cannot enter twice.

The participant reference is a hash of the user's identity, so user IDs and
usernames never appear in Redis key names (rules, article 9). The identity is
stored only inside the entry record, because the rules require it (article 7).

An entry is recorded only when the message explicitly asks to enter the prize
game (rules, article 5). The router cannot reliably tell "How do I take part?" from
"I want to take part", and it can also send "Sign me up for the newsletter" here.
So a question, a negated request or a request about something else never enters
anyone. It gets a fixed summary of the key rules instead, plus, for a known user, a
read-only status line (HMGET only: nothing is written, no prize is used).

Every answer of this action is a fixed text (assistant_message_override), so the
LLM can neither invent a result nor contradict the key rules. The LLM only answers
from the rules document if the action itself cannot run (for example a timeout).
"""

import hashlib
import json
import re

import redis

from core.actions_sdk import ActionInput, ActionResult, get_redis_client, run_action

ENTRY_SCRIPT = """
-- KEYS[1] participants hash, KEYS[2] entries list
-- ARGV[1] participant ref from user ID (or ''), ARGV[2] participant ref from username (or '')
-- ARGV[3] user ID, ARGV[4] username, ARGV[5] conversation ID, ARGV[6..] prizes in order
local refs = {}
for i = 1, 2 do
    if ARGV[i] ~= '' then table.insert(refs, ARGV[i]) end
end

for _, ref in ipairs(refs) do
    local existing = redis.call('HGET', KEYS[1], ref)
    if existing then
        -- Link the other identity too, so it cannot be used for a second entry.
        for _, other in ipairs(refs) do
            redis.call('HSETNX', KEYS[1], other, existing)
        end
        return {'already_entered', existing}
    end
end

local entry_number = redis.call('LLEN', KEYS[2]) + 1
local prize_count = #ARGV - 5
local prize = cjson.null
if entry_number <= prize_count then
    prize = ARGV[5 + entry_number]
end

local now = redis.call('TIME')
local entry = cjson.encode({
    entry_number = entry_number,
    prize = prize,
    user_id = ARGV[3],
    username = ARGV[4],
    conversation_id = ARGV[5],
    recorded_at_ms = tonumber(now[1]) * 1000 + math.floor(tonumber(now[2]) / 1000)
})

redis.call('RPUSH', KEYS[2], entry)
for _, ref in ipairs(refs) do
    redis.call('HSET', KEYS[1], ref, entry)
end
return {'new_entry', entry}
"""

# An explicit request to enter: "I want to enter / join / take part ...",
# "sign me up", "count me in", "enter me", "register me", "add me" (and Croatian
# "prijavi me", "želim sudjelovati"). Questions such as "How do I enter?" or
# "Who can take part?" do not match.
ENTRY_REQUEST = re.compile(
    r"\b(?:i want to|i'd like to|i would like to|i wish to|let me|please)\s+"
    r"(?:enter|join|take part|participate|sign up|register|apply)\b"
    r"|\b(?:sign|count|register|enter|add|put)\s+me\b"
    r"|\bprijavi(?:te)?\s+me\b"
    r"|\b(?:želim|zelim|htio bih|htjela bih)\s+(?:se\s+)?(?:prijaviti|sudjelovati)\b",
    re.IGNORECASE,
)

# "Don't sign me up", "You cannot sign me up", "I'd rather you didn't", "nemoj me
# prijaviti": never an entry. Contractions are matched with or without the apostrophe.
NEGATION = re.compile(
    r"\b(?:(?:do|does|did|wo|would|ca|could|should|must|is|are|was|were)n'?t"
    r"|cannot|can not|do not|does not|did not|will not|would not|could not|should not"
    r"|never|not|no|ne|ne želim|ne zelim|nemoj(?:te)?)\b",
    re.IGNORECASE,
)

# Words for the prize game itself. "Sign me up for the newsletter" or "Add me to the
# mailing list" can reach this route too, but they are not about the game.
GAME = re.compile(
    r"\b(?:prize|game|contest|competition|giveaway|draw|raffle|lottery|sweepstakes?"
    r"|najbr[zž]i prst|fastest finger|nagradn\w*|igr\w*)\b",
    re.IGNORECASE,
)

# Without a word for the game, only a bare request counts ("Sign me up", "Can you
# sign me up?", "Count me in"): every other word must be one of these.
FILLER_WORDS = {
    "yes", "yeah", "ok", "okay", "sure", "great", "please", "now", "too", "then", "again",
    "up", "in", "me", "can", "could", "would", "will", "you", "just", "so", "and", "hi",
    "hello", "thanks", "thank", "i'm", "im", "molim", "te", "vas", "da", "može", "moze",
}

# A message that asks about entering is not consent to enter: "What happens if I want
# to enter?", "What does 'sign me up' mean?". Such words block an entry; the user
# can still write a plain request. Quoted text is ignored for the same reason.
INFO_QUESTION = re.compile(
    r"\b(?:what|how|why|when|where|which|whether|if|explain|mean|means|meaning"
    r"|što|sto|kako|zašto|zasto|ako|znači|znaci)\b",
    re.IGNORECASE,
)
# Single quotes count only at word edges, so contractions such as "I'd" and "don't"
# are not taken for quotation marks; an apostrophe inside a quoted phrase is allowed.
QUOTED = re.compile(
    r"\"[^\"]*\"|“[^”]*”|„[^”“]*[”“]"
    r"|(?<!\w)['‘](?:[^']|(?<=\w)'(?=\w))*'(?!\w)"
)

INFO_MESSAGE = (
    "About the \"Najbrzi prst\" prize game:\n"
    "- Only known (signed-in) users can take part. Anonymous users cannot.\n"
    "- Each user can enter only once and win at most one prize.\n"
    "- The first {prize_count} valid entries win, in this order: {prize_list}.\n"
    "- After all prizes are awarded, new entries are still recorded but get no prize.\n"
    "- Taking part is free.\n"
    "To enter, write: \"I want to enter the prize game\"."
)

MESSAGES = {
    "rejected_anonymous": (
        "Only known (signed-in) users can take part in the \"Najbrzi prst\" prize game. "
        "Please start a new conversation as a known user, with your user ID or username, "
        "and ask to enter again."
    ),
    "won": (
        "Congratulations! Your entry was recorded as entry number {entry_number}, "
        "and you have won prize number {entry_number}: {prize}. "
        "Each user can win only one prize."
    ),
    "pool_exhausted": (
        "Thank you for entering. Your entry was recorded as entry number {entry_number}, "
        "but all {prize_count} prizes have already been awarded, so the prize pool is "
        "exhausted and no prize can be assigned."
    ),
    "already_entered_won": (
        "You have already entered the prize game, and each user can take part only once. "
        "Your entry number {entry_number} won prize number {entry_number}: {prize}."
    ),
    "already_entered_no_prize": (
        "You have already entered the prize game, and each user can take part only once. "
        "Your entry number {entry_number} was recorded after all prizes had been awarded, "
        "so no prize was assigned."
    ),
    "status_not_entered": "Your status: you have not entered the prize game yet.",
    "status_won": "Your status: your entry number {entry_number} won prize number {entry_number}: {prize}.",
    "status_no_prize": (
        "Your status: your entry number {entry_number} was recorded after all prizes "
        "had been awarded, so no prize was assigned."
    ),
    "status_unavailable": "I could not check your entry status right now. Please try again later.",
    # Used when Redis did not confirm the result. The entry may or may not have
    # been recorded (for example if the reply was lost), so nothing is promised.
    # Retrying is safe: a recorded entry is found and its result is shown.
    "error": (
        "I could not confirm your prize game entry right now because of a technical "
        "problem, so I cannot promise you a prize. Please try again in a few minutes. "
        "If your entry was already recorded, you will then see its result."
    ),
}


def is_entry_request(text: str) -> bool:
    text = text.replace("\u2019", "'")  # typographic apostrophe, as in "don’t"
    text = QUOTED.sub(" ", text)
    match = ENTRY_REQUEST.search(text)
    if not match or NEGATION.search(text) or INFO_QUESTION.search(text):
        return False
    if GAME.search(text):
        return True
    # No word for the game: accept only a bare request. "Sign me up for the
    # newsletter" names something else ("newsletter"), so it is not an entry.
    rest = (text[:match.start()] + " " + text[match.end():]).lower()
    return all(word in FILLER_WORDS for word in re.findall(r"[^\W\d_]+(?:'[a-z]+)?", rest))


def participant_ref(contest_id: str, identity: str) -> str:
    """Short, stable pseudonym for the user within one contest."""
    return hashlib.sha256(f"{contest_id}:{identity}".encode()).hexdigest()[:16]


def user_refs(contest_id: str, user) -> tuple[str, str]:
    """Pseudonyms from the user ID and from the username ('' if missing).

    The app can match one profile by user ID or by username, and can add a user ID
    to a profile later. Both are checked, so neither can be used twice.
    """
    id_ref = participant_ref(contest_id, f"user_id:{user.user_id}") if user.user_id else ""
    name_ref = participant_ref(contest_id, f"username:{user.username}") if user.username else ""
    return id_ref, name_ref


def prize_list(prizes: list[str]) -> str:
    return ", ".join(f"{number}. {prize}" for number, prize in enumerate(prizes, start=1))


def read_status(contest_id: str, id_ref: str, name_ref: str) -> dict | None:
    """Read-only: this user's own entry record, or None if they have not entered."""
    client = get_redis_client()
    client.connection_pool.connection_kwargs.update(socket_connect_timeout=2, socket_timeout=2)
    refs = [ref for ref in (id_ref, name_ref) if ref]
    for raw in client.hmget(f"contest:{contest_id}:participants", refs):
        if raw:
            return json.loads(raw)
    return None


def info_result(action_input: ActionInput, contest_id: str, prizes: list[str],
                base: dict) -> ActionResult:
    """Fixed rules summary, plus the user's own status if they are known."""
    user = action_input.user
    message = INFO_MESSAGE.format(prize_count=len(prizes), prize_list=prize_list(prizes))
    variables = {**base, "outcome": "info", "recorded": False}
    error = None

    if not user.is_anonymous and (user.user_id or user.username):
        id_ref, name_ref = user_refs(contest_id, user)
        try:
            entry = read_status(contest_id, id_ref, name_ref)
        except (redis.RedisError, ValueError, TypeError) as exc:
            entry = "unavailable"
            error = f"Contest status could not be read ({type(exc).__name__})."

        if entry == "unavailable":
            status = MESSAGES["status_unavailable"]
            variables["status"] = "unavailable"
        elif entry is None:
            status = MESSAGES["status_not_entered"]
            variables["status"] = "not_entered"
        else:
            prize = entry.get("prize") if isinstance(entry.get("prize"), str) else None
            status = MESSAGES["status_won" if prize else "status_no_prize"].format(
                entry_number=entry["entry_number"], prize=prize)
            variables.update(status="entered", entry_number=entry["entry_number"], prize=prize)
        message = f"{status}\n\n{message}"

    # ok=False when the status could not be read, so the failure is visible in History.
    return ActionResult(ok=error is None, variables=variables,
                        assistant_message_override=message, error=error)


def handle(action_input: ActionInput) -> ActionResult:
    contest_id = str(action_input.config.get("contest_id", "najbrzi_prst"))
    prizes = [str(prize) for prize in action_input.config.get("prizes", [])]
    user = action_input.user

    base = {"contest_id": contest_id, "prize_count": len(prizes)}

    if not is_entry_request(action_input.message.text):
        return info_result(action_input, contest_id, prizes, base)

    if user.is_anonymous or not (user.user_id or user.username):
        return ActionResult(
            ok=True,
            variables={**base, "outcome": "rejected_anonymous", "recorded": False},
            assistant_message_override=MESSAGES["rejected_anonymous"],
        )

    id_ref, name_ref = user_refs(contest_id, user)
    ref = id_ref or name_ref

    try:
        client = get_redis_client()
        # Fail fast with our own safe message, well before the 5 s action timeout.
        client.connection_pool.connection_kwargs.update(
            socket_connect_timeout=2, socket_timeout=2)
        status, raw_entry = client.eval(
            ENTRY_SCRIPT,
            2,
            f"contest:{contest_id}:participants",
            f"contest:{contest_id}:entries",
            id_ref,
            name_ref,
            user.user_id or "",
            user.username or "",
            action_input.conversation.conversation_id or "",
            *prizes,
        )
        entry = json.loads(raw_entry)
    except (redis.RedisError, ValueError, TypeError) as exc:
        # Nothing was confirmed, so nothing may be promised (rules, article 8).
        # recorded=None: the outcome is unknown, because a timeout can happen after
        # Redis ran the script but before the reply reached us. A retry shows the truth.
        # Only the error type is stored: no keys, hosts or personal data.
        return ActionResult(
            ok=False,
            variables={**base, "outcome": "error", "recorded": None,
                       "participant_ref": ref},
            assistant_message_override=MESSAGES["error"],
            error=f"Contest entry could not be recorded ({type(exc).__name__}).",
        )

    prize = entry.get("prize")
    if not isinstance(prize, str):  # Lua cjson.null comes back as None
        prize = None

    if status == "new_entry":
        outcome = "won" if prize else "pool_exhausted"
        message_key = outcome
    else:
        outcome = "already_entered"
        message_key = "already_entered_won" if prize else "already_entered_no_prize"

    variables = {
        **base,
        "outcome": outcome,
        "recorded": status == "new_entry",
        "participant_ref": ref,
        "entry_number": entry["entry_number"],
        "prize_position": entry["entry_number"] if prize else None,
        "prize": prize,
        "recorded_at_ms": entry["recorded_at_ms"],
        "entry_conversation_id": entry["conversation_id"],
    }

    return ActionResult(
        ok=True,
        variables=variables,
        assistant_message_override=MESSAGES[message_key].format(
            entry_number=entry["entry_number"], prize=prize, prize_count=len(prizes)),
    )


if __name__ == "__main__":
    run_action(handle)
