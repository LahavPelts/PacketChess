__author__ = 'lahav pelts'

# These tests talk to the real server code over real sockets, the way two players would.

import socket
import threading

import pytest

import database
import server


class Player:
    """A tiny client: sends and receives protocol messages, with a timeout so a stuck server fails the test."""

    def __init__(self, port: int, name: str):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.name = name
        self.buffer = b""

    def send(self, *messages: str) -> None:
        for message in messages:
            server.send_secure(self.sock, message)

    def send_together(self, *messages: str) -> None:
        """Send several messages in one packet, as a busy network does."""
        packets = []
        fake = type("Fake", (), {"sendall": lambda _, data: packets.append(data)})()
        for message in messages:
            server.send_secure(fake, message)
        self.sock.sendall(b"".join(packets))

    def read(self) -> str | None:
        while b"\n" not in self.buffer:
            chunk = self.sock.recv(4096)
            if not chunk:
                return None
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        salt, nonce, text = (server.base64.b64decode(part) for part in line.split(b"."))
        return server._xor_stream(text, server._derive_key(salt), nonce).decode()

    def expect(self, *messages: str) -> None:
        for message in messages:
            assert self.read() == message

    def sign_up(self) -> "Player":
        self.expect("AUTH_REQ")
        self.send(f"SIGNUP:{self.name}:pw-{self.name}")
        self.expect("AUTH_OK:0,0,0")
        return self

    def close(self) -> None:
        self.sock.close()


@pytest.fixture
def join(tmp_path, monkeypatch):
    """Start the server on a free port and return a function that connects a new player to it."""
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "users.json"))
    server.waiting_players.clear()
    server.rooms.clear()
    already_running = set(threading.enumerate())
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    players = []

    def accept():
        while True:
            try:
                client, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=server.handle_client, args=(client, len(players)), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()

    def connect(name: str) -> Player:
        players.append(Player(port, name))
        return players[-1]

    yield connect
    listener.shutdown(socket.SHUT_RDWR)  # wakes up accept()
    listener.close()
    for player in players:
        player.close()
    # A game that just ended may still be saving its result. Let it finish before the next test.
    for thread in set(threading.enumerate()) - already_running:
        thread.join(timeout=5)
        assert not thread.is_alive(), "a server thread never finished"


def start_game(join) -> tuple[Player, Player]:
    white, black = join("white").sign_up(), join("black").sign_up()
    white.send("QUEUE")
    white.expect("WAITING_FOR_OPPONENT")
    black.send("QUEUE")
    black.expect("WAITING_FOR_OPPONENT", "START_GAME:BLACK")
    white.expect("START_GAME:WHITE")
    return white, black


FOOLS_MATE = ["6,5->5,5", "1,4->3,4", "6,6->4,6", "0,3->4,7"]


# ── Lobby ─────────────────────────────────────────────────────────────────────

def test_joining_a_wrong_room_code_leaves_you_in_the_lobby(join):
    player = join("lahav").sign_up()
    player.send("JOIN_ROOM:nope")
    player.expect("ROOM_NOT_FOUND:04")
    player.send("CREATE_ROOM:mine")
    player.expect("WAITING_FOR_ROOM")


def test_whole_game_in_a_private_room(join):
    white, black = join("white").sign_up(), join("black").sign_up()
    white.send("CREATE_ROOM:abc")
    white.expect("WAITING_FOR_ROOM")
    black.send("JOIN_ROOM:abc")
    white.expect("START_GAME:WHITE")
    black.expect("START_GAME:BLACK")
    for number, move in enumerate(FOOLS_MATE):
        mover, other = (white, black) if number % 2 == 0 else (black, white)
        mover.send(f"MOVE:{move}")
        mover.expect(f"MOVE_VALID:{move}")
        other.expect(f"OPPONENT_MOVE:{move}")
    white.expect("GAME_OVER:Checkmate! Black wins.")
    black.expect("GAME_OVER:Checkmate! Black wins.")
    assert database.get_user_stats("black") == {"wins": 1, "losses": 0, "draws": 0}


def test_you_are_not_matched_with_someone_who_left(join):
    gone = join("gone").sign_up()
    gone.send("QUEUE")
    gone.expect("WAITING_FOR_OPPONENT")
    gone.close()
    white, black = start_game(join)
    white.send("MOVE:6,4->4,4")
    white.expect("MOVE_VALID:6,4->4,4")


def test_a_room_closes_when_its_owner_leaves(join):
    owner = join("owner").sign_up()
    owner.send("CREATE_ROOM:abc")
    owner.expect("WAITING_FOR_ROOM")
    owner.close()
    guest = join("guest").sign_up()
    guest.send("JOIN_ROOM:abc")
    guest.expect("ROOM_NOT_FOUND:04")
    guest.send("CREATE_ROOM:abc")
    guest.expect("WAITING_FOR_ROOM")


@pytest.mark.parametrize("name", ["", "a,b", "a|b", " ", "x" * 21])
def test_names_that_would_break_the_protocol_are_refused(join, name):
    player = join(name)
    player.expect("AUTH_REQ")
    player.send(f"SIGNUP:{name}:password")
    player.expect("AUTH_FAIL:08")


def test_a_malformed_login_gets_an_answer(join):
    player = join("lahav")
    player.expect("AUTH_REQ")
    player.send("AUTH:no-password")
    player.expect("ILLEGAL_MSG:06")
    player.send("SIGNUP:lahav:pw")
    player.expect("AUTH_OK:0,0,0")


# ── Messages ──────────────────────────────────────────────────────────────────

def test_two_messages_in_one_packet_both_arrive(join):
    player = join("lahav").sign_up()
    player.send_together("HISTORY_LIST_REQUEST", "CREATE_ROOM:abc")
    player.expect("HISTORY_LIST:", "WAITING_FOR_ROOM")


def test_a_message_that_never_ends_is_cut_off(join):
    player = join("lahav")
    player.expect("AUTH_REQ")
    try:
        for _ in range(100):
            player.sock.sendall(b"x" * 4096)
        assert player.read() is None
    except ConnectionError:
        pass  # the server hung up while we were still sending


# ── Game ──────────────────────────────────────────────────────────────────────

def test_a_malformed_message_does_not_end_the_game(join):
    white, black = start_game(join)
    white.send("GET_LEGAL_MOVES:hello", "MOVE:6,4->4,4")
    white.expect("ILLEGAL_MSG:06", "MOVE_VALID:6,4->4,4")
    black.expect("OPPONENT_MOVE:6,4->4,4")


def test_coordinates_outside_the_board_are_refused(join):
    white, _ = start_game(join)
    white.send("MOVE:-2,4->-4,4")  # Python would read these from the end of the list: e2 to e4
    white.expect("MOVE_INVALID:05")


def test_moving_out_of_turn_is_refused(join):
    _, black = start_game(join)
    black.send("MOVE:1,4->3,4")
    black.expect("NOT_YOUR_TURN:07")


def test_you_can_resign_while_the_other_player_is_thinking(join):
    white, black = start_game(join)
    black.send("RESIGN")
    white.expect("GAME_OVER:Opponent resigned. You win!")
    black.expect("GAME_OVER:You resigned.")
    assert database.get_user_stats("white")["wins"] == 1
    assert database.get_user_stats("black")["losses"] == 1


def test_you_hear_at_once_when_the_other_player_disconnects(join):
    white, black = start_game(join)
    black.close()
    white.expect("GAME_OVER:Opponent disconnected. You win!")
    assert database.get_user_stats("white")["wins"] == 1


def test_draw_offer_can_be_declined_and_then_accepted(join):
    white, black = start_game(join)
    white.send("OFFER_DRAW")
    white.expect("DRAW_OFFERED_SENT")
    black.expect("DRAW_OFFERED")
    white.send("ACCEPT_DRAW")  # you can't accept your own offer
    white.expect("ILLEGAL_MSG:06")
    black.send("DECLINE_DRAW")
    white.expect("DRAW_DECLINED")
    white.send("MOVE:6,4->4,4")
    white.expect("MOVE_VALID:6,4->4,4")
    black.expect("OPPONENT_MOVE:6,4->4,4")
    black.send("OFFER_DRAW")
    black.expect("DRAW_OFFERED_SENT")
    white.expect("DRAW_OFFERED")
    white.send("ACCEPT_DRAW")
    white.expect("GAME_OVER:Draw accepted. Game ended in a draw.")
    black.expect("GAME_OVER:Draw accepted. Game ended in a draw.")
    assert database.get_user_stats("white") == {"wins": 0, "losses": 0, "draws": 1}
