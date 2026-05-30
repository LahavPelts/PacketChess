import json
import hashlib
import os

DB_FILE = 'users.json'

def get_users():
    if not os.path.exists(DB_FILE):
        return {}
    try:
        with open(DB_FILE, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return {}

def save_users(users):
    with open(DB_FILE, 'w') as f:
        json.dump(users, f, indent=4)

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def signup_user(username, password):
    users = get_users()
    if username in users:
        return False
    users[username] = {
        "password_hash": hash_password(password),
        "wins": 0,
        "losses": 0,
        "draws": 0
    }
    save_users(users)
    return True

def verify_user(username, password):
    users = get_users()
    user = users.get(username)
    if user and user["password_hash"] == hash_password(password):
        return True
    return False

def update_stats(username, result):
    users = get_users()
    if username in users:
        if result == "win":
            users[username]["wins"] += 1
        elif result == "loss":
            users[username]["losses"] += 1
        elif result == "draw":
            users[username]["draws"] += 1
        save_users(users)

def get_user_stats(username):
    users = get_users()
    user = users.get(username)
    if user:
        return {
            "wins": user.get("wins", 0),
            "losses": user.get("losses", 0),
            "draws": user.get("draws", 0),
        }
    return None
