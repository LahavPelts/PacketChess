__author__ = 'lahav pelts'

import hashlib
import json
import threading

import pytest

import database


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Point the database at a fresh file for every test."""
    db_file = tmp_path / "users.json"
    monkeypatch.setattr(database, "DB_FILE", str(db_file))
    return db_file


def test_signup_then_login_works():
    assert database.signup_user("lahav", "s3cret!")
    assert database.verify_user("lahav", "s3cret!")


def test_wrong_password_fails():
    database.signup_user("lahav", "s3cret!")
    assert not database.verify_user("lahav", "wrong")


def test_unknown_user_fails():
    assert not database.verify_user("nobody", "whatever")


def test_duplicate_username_is_rejected():
    assert database.signup_user("lahav", "a")
    assert not database.signup_user("lahav", "b")


def test_password_is_not_stored_in_plain_text(temp_db):
    database.signup_user("lahav", "s3cret!")
    stored = json.loads(temp_db.read_text())["lahav"]["password_hash"]
    assert "s3cret!" not in stored
    assert stored.startswith("scrypt$")


def test_same_password_gets_different_hashes(temp_db):
    database.signup_user("alice", "same")
    database.signup_user("bob", "same")
    users = json.loads(temp_db.read_text())
    assert users["alice"]["password_hash"] != users["bob"]["password_hash"]


def test_old_sha256_account_still_logs_in_and_is_upgraded(temp_db):
    legacy = hashlib.sha256(b"123").hexdigest()
    temp_db.write_text(json.dumps({"old": {
        "password_hash": legacy, "wins": 0, "losses": 0, "draws": 0, "match_history": [],
    }}))
    assert database.verify_user("old", "123")
    upgraded = json.loads(temp_db.read_text())["old"]["password_hash"]
    assert upgraded.startswith("scrypt$")
    assert database.verify_user("old", "123")
    assert not database.verify_user("old", "1234")


def test_stats_and_history_are_recorded():
    database.signup_user("w", "x")
    database.signup_user("b", "y")
    database.update_stats_and_history("w", "b", "win", "loss", "2026-12-16 20:00", ["6,4->4,4"])
    assert database.get_user_stats("w") == {"wins": 1, "losses": 0, "draws": 0}
    assert database.get_user_stats("b") == {"wins": 0, "losses": 1, "draws": 0}
    history = database.get_match_history_list("w")
    assert history == [{"opponent": "b", "result": "win", "timestamp": "2026-12-16 20:00"}]
    assert database.get_match_moves("w", "2026-12-16 20:00") == ["6,4->4,4"]


def test_accounts_made_at_the_same_time_are_all_saved():
    names = [f"player{i}" for i in range(12)]
    threads = [threading.Thread(target=database.signup_user, args=(name, "pw")) for name in names]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert [name for name in names if not database.verify_user(name, "pw")] == []


def test_a_damaged_file_is_kept_instead_of_overwritten(temp_db):
    temp_db.write_text('{"lahav": {"wins": 12, ')
    database.signup_user("new", "pw")
    copies = [p for p in temp_db.parent.iterdir() if p.name.startswith("users.json.damaged")]
    assert len(copies) == 1
    assert '"wins": 12' in copies[0].read_text()
