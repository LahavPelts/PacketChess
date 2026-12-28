__author__ = 'lahav pelts'

import base64
import hashlib
import hmac
import json
import os
import threading
import time

DB_FILE = "users.json"

# The server runs a thread per player. Reading the file, changing it and saving it must happen
# as one step, or two players finishing at the same moment overwrite each other's changes.
_lock = threading.RLock()


def _get_users() -> dict:
    if not os.path.exists(DB_FILE):
        return {}
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except ValueError:
        # Starting over without a copy would erase every account on the next save.
        copy = f"{DB_FILE}.damaged-{int(time.time())}"
        os.replace(DB_FILE, copy)
        print(f"[DATABASE] {DB_FILE} can't be read. Kept it as {copy} and started a new one.")
        return {}


def _save_users(users: dict) -> None:
    """Write a new file and swap it in, so a crash halfway can't leave half a file."""
    temporary = f"{DB_FILE}.tmp"
    with open(temporary, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=4)
    os.replace(temporary, DB_FILE)


# Passwords are stored as "scrypt$n$r$p$salt$hash" (salt and hash in base64).
# scrypt is slow on purpose and every user gets their own random salt, so two
# users with the same password get different hashes and guessing is expensive.
SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
SALT_BYTES = 16


def _hash_password(password: str, salt: bytes | None = None) -> str:
    if salt is None:
        salt = os.urandom(SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt,
        n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32,
    )
    return "$".join([
        "scrypt", str(SCRYPT_N), str(SCRYPT_R), str(SCRYPT_P),
        base64.b64encode(salt).decode(), base64.b64encode(digest).decode(),
    ])


def _is_legacy_hash(stored: str) -> bool:
    """Old accounts were saved as a plain SHA-256 hex digest (no salt)."""
    return len(stored) == 64 and all(ch in "0123456789abcdef" for ch in stored)


def _check_password(password: str, stored: str) -> bool:
    if _is_legacy_hash(stored):
        legacy = hashlib.sha256(password.encode("utf-8")).hexdigest()
        return hmac.compare_digest(legacy, stored)
    try:
        scheme, n, r, p, salt_b64, hash_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(hash_b64)
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=base64.b64decode(salt_b64),
            n=int(n), r=int(r), p=int(p), dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def _get_user(username: str) -> dict | None:
    with _lock:
        return _get_users().get(username)


def signup_user(username: str, password: str) -> bool:
    """Create a new user. Returns False if the username already exists."""
    password_hash = _hash_password(password)  # slow on purpose, so do it before taking the lock
    with _lock:
        users = _get_users()
        if username in users:
            return False
        users[username] = {
            "password_hash": password_hash,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "match_history": [],
        }
        _save_users(users)
        return True


def verify_user(username: str, password: str) -> bool:
    user = _get_user(username)
    if not user or not _check_password(password, user["password_hash"]):
        return False
    # Upgrade old unsalted SHA-256 hashes the first time the user logs in.
    if _is_legacy_hash(user["password_hash"]):
        password_hash = _hash_password(password)
        with _lock:
            users = _get_users()
            users[username]["password_hash"] = password_hash
            _save_users(users)
    return True


def get_user_stats(username: str) -> dict | None:
    user = _get_user(username)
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
    with _lock:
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
    user = _get_user(username)
    if not user:
        return []
    return [
        {"opponent": m["opponent"], "result": m["result"], "timestamp": m["timestamp"]}
        for m in user.get("match_history", [])
    ]


def get_match_moves(username: str, timestamp: str) -> list[str]:
    user = _get_user(username)
    if not user:
        return []
    for match in user.get("match_history", []):
        if match["timestamp"] == timestamp:
            return match["moves"]
    return []
