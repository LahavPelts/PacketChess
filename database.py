__author__ = 'lahav pelts'

import json
import hashlib
import os

DB_FILE = "users.json"


def _get_users() -> dict:
    if not os.path.exists(DB_FILE):
        return {}
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def _save_users(users: dict) -> None:
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=4)


def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def signup_user(username: str, password: str) -> bool:
    """Create a new user. Returns False if the username already exists."""
    users = _get_users()
    if username in users:
        return False
    users[username] = {
        "password_hash": _hash_password(password),
        "wins": 0,
        "losses": 0,
        "draws": 0,
        "match_history": [],
    }
    _save_users(users)
    return True


def verify_user(username: str, password: str) -> bool:
    users = _get_users()
    user = users.get(username)
    return bool(user and user["password_hash"] == _hash_password(password))


def get_user_stats(username: str) -> dict | None:
    users = _get_users()
    user = users.get(username)
    if user:
        return {
            "wins":   user.get("wins",   0),
            "losses": user.get("losses", 0),
            "draws":  user.get("draws",  0),
        }
    return None


def update_stats_and_history(
    p1_user: str,
    p2_user: str,
    p1_result: str,
    p2_result: str,
    timestamp: str,
    moves: list[str],
) -> None:
    users = _get_users()

    for username, result, opponent in (
        (p1_user, p1_result, p2_user),
        (p2_user, p2_result, p1_user),
    ):
        if username not in users:
            continue
        if result == "win":
            users[username]["wins"] += 1
        elif result == "loss":
            users[username]["losses"] += 1
        else:
            users[username]["draws"] += 1
        users[username].setdefault("match_history", []).append({
            "opponent": opponent,
            "result":   result,
            "timestamp": timestamp,
            "moves":    moves,
        })

    _save_users(users)


def get_match_history_list(username: str) -> list[dict]:
    """Return a list of match summaries (no move data) for the given user."""
    users = _get_users()
    user = users.get(username)
    if not user:
        return []
    return [
        {"opponent": m["opponent"], "result": m["result"], "timestamp": m["timestamp"]}
        for m in user.get("match_history", [])
    ]


def get_match_moves(username: str, timestamp: str) -> list[str]:
    users = _get_users()
    user = users.get(username)
    if not user:
        return []
    for match in user.get("match_history", []):
        if match["timestamp"] == timestamp:
            return match["moves"]
    return []