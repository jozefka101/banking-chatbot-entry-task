"""Play the "Najbrzi prst" scenarios from the candidate guide through the running API.

Every step checks the route and a fixed phrase of the expected answer, and prints
PASS or FAIL. All contest answers are fixed texts, so exact phrases can be checked.

WARNING: this writes conversations into data/app.db and entries into the real
contest in Redis. Afterwards, restore the database and delete the contest keys
(see tests/README.md). The script stops if the contest already has entries.

Usage (stack running, standard library only):
    python tests/e2e_contest.py
"""

import json
import sys
import urllib.request

API = "http://localhost:8000"
ENTER = "I want to enter the prize game"
failures = 0


def call(method: str, path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.loads(response.read())


def new_conversation(identity: dict) -> str:
    return call("POST", "/api/conversations", identity)["conversation_id"]


def send(conversation_id: str, message: str) -> dict:
    return call("POST", f"/api/conversations/{conversation_id}/messages",
                {"message": message})["assistant_message"]


def check(label: str, reply: dict, must: list[str], must_not: list[str] = ()) -> None:
    global failures
    answer = reply["content"]
    problems = [f"missing '{m}'" for m in must if m not in answer]
    problems += [f"forbidden '{m}'" for m in must_not if m in answer]
    if reply["detected_route_id"] != "najbrzi_prst":
        problems.append(f"route {reply['detected_route_id']}")
    failures += bool(problems)
    print(f"[{'FAIL' if problems else 'PASS'}] {label}")
    if problems:
        print("       " + "; ".join(problems))
    outcome = (reply.get("action_result") or {}).get("variables", {}).get("outcome")
    print(f"       outcome: {outcome}")
    print("       " + answer.strip().replace("\n", "\n       ") + "\n")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    user = {n: {"username": f"contest_e2e_{n}"} for n in range(1, 9)}

    check("anonymous user tries to enter", send(new_conversation({}), ENTER),
          ["Only known (signed-in) users can take part"], ["Congratulations"])
    check("anonymous user asks about the rules",
          send(new_conversation({}), "Who can take part in the prize game and what can I win?"),
          ["Only known (signed-in) users can take part", "1. car, 2. laptop"], ["Your status"])
    check("known user 1 asks how to take part (must not enter)",
          send(new_conversation(user[1]), "How do I take part in the prize game?"),
          ["you have not entered the prize game yet"], ["Congratulations"])
    check("known user 1 writes a negated request (must not enter)",
          send(new_conversation(user[1]), "Please don't sign me up for the prize game"),
          ["you have not entered the prize game yet"], ["Congratulations"])

    first_conversation = new_conversation(user[1])
    first = send(first_conversation, ENTER)
    if "entry number 1," not in first["content"]:
        print("The contest already has entries or did not record entry 1. "
              "Clear it first (see tests/README.md). Stopping.")
        sys.exit(1)
    check("known user 1 enters and wins the car", first, ["entry number 1,", "prize number 1: car"])
    check("user 1 tries again in the same conversation",
          send(first_conversation, "Count me in for the giveaway"),
          ["already entered", "prize number 1: car"], ["Congratulations"])
    check("user 1 tries again from a new conversation",
          send(new_conversation(user[1]), "Sign me up for the contest again"),
          ["already entered", "prize number 1: car"], ["Congratulations"])

    prizes = {2: "laptop", 3: "mobile phone", 4: "keychain", 5: "keychain", 6: "keychain"}
    for n, prize in prizes.items():
        check(f"known user {n} enters", send(new_conversation(user[n]), ENTER),
              [f"entry number {n},", f"prize number {n}: {prize}"])

    check("user 7 enters after the pool is exhausted", send(new_conversation(user[7]), ENTER),
          ["entry number 7,", "prize pool is exhausted"], ["Congratulations"])
    check("user 7 tries again", send(new_conversation(user[7]), ENTER),
          ["already entered", "no prize was assigned"], ["Congratulations"])

    check("user 1 asks whether they won (read-only status)",
          send(new_conversation(user[1]), "Did I win something in the prize game?"),
          ["Your status: your entry number 1 won prize number 1: car"], ["laptop."])
    check("user 8, who never entered, asks for status",
          send(new_conversation(user[8]), "Did I win something in the prize game?"),
          ["you have not entered the prize game yet"], ["entry number"])
    check("user 2 comes back with a user ID added to the profile",
          send(new_conversation({"user_id": "E2E-002", "username": "contest_e2e_2"}), ENTER),
          ["already entered", "prize number 2: laptop"], ["Congratulations"])

    print(f"{'ALL PASSED' if not failures else f'{failures} FAILED'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
