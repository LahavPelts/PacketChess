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
        "draws": 0,
        "match_history": []
    }
    save_users(users)
    return True

def verify_user(username, password):
    users = get_users()
    user = users.get(username)
    if user and user["password_hash"] == hash_password(password):
        return True
    return False

def update_stats_and_history(p1_user, p2_user, p1_result, p2_result, timestamp, moves):
    users = get_users()
    if p1_user in users:
        if p1_result == "win": users[p1_user]["wins"] += 1
        elif p1_result == "loss": users[p1_user]["losses"] += 1
        else: users[p1_user]["draws"] += 1
        users[p1_user].setdefault("match_history", []).append({
            "opponent": p2_user, "result": p1_result, "timestamp": timestamp, "moves": moves
        })
    
    if p2_user in users:
        if p2_result == "win": users[p2_user]["wins"] += 1
        elif p2_result == "loss": users[p2_user]["losses"] += 1
        else: users[p2_user]["draws"] += 1
        users[p2_user].setdefault("match_history", []).append({
            "opponent": p1_user, "result": p2_result, "timestamp": timestamp, "moves": moves
        })
    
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

def get_match_history_list(username):
    users = get_users()
    user = users.get(username)
    if user and "match_history" in user:
        # Return a list of summaries, not the full move list
        return [{"opponent": m["opponent"], "result": m["result"], "timestamp": m["timestamp"]} for m in user["match_history"]]
    return []

def get_match_moves(username, timestamp):
    users = get_users()
    user = users.get(username)
    if user and "match_history" in user:
        for match in user["match_history"]:
            if match["timestamp"] == timestamp:
                return match["moves"]
    return []
