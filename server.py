__author__ = 'lahav pelts'

import select
import socket
import threading
import chess
import base64
import os
import hashlib
import database
from datetime import datetime
from chess_logic import ChessGame

# Server Configuration
HOST = '0.0.0.0'
PORT = 5555

# Matchmaking state. Every lobby thread uses these, so only touch them while holding the lock.
waiting_players = []
rooms = {}
lobby_lock = threading.Lock()

SECRET = b"packetchess_shared_secret"
PEPPER = b"packetchess_pepper"

# ── Protocol error codes ──────────────────────────────────────────────────────
# Numeric codes are appended to every error response: e.g. "AUTH_FAIL:01"
# This gives the client (and the protocol document) a single source of truth.
ERR_AUTH_FAIL      = "01"   # Wrong username or password
ERR_USERNAME_TAKEN = "02"   # Signup: username already exists
ERR_ROOM_EXISTS    = "03"   # CREATE_ROOM: room code already taken
ERR_ROOM_NOT_FOUND = "04"   # JOIN_ROOM: room code does not exist
ERR_MOVE_INVALID   = "05"   # MOVE: illegal chess move
ERR_ILLEGAL_MSG    = "06"   # Unrecognised message in current state
ERR_NOT_YOUR_TURN  = "07"   # MOVE sent by the player who is not on turn
ERR_BAD_NAME       = "08"   # Signup: empty or too long, or has a character the protocol uses

# ── Protocol structure constants ──────────────────────────────────────────────
MSG_TERMINATOR = "\n"   # Every encrypted message ends with \n (variable-length delimiter)
MAX_MESSAGE = 8192      # Hang up on a client that sends more than this without a \n
MAX_NAME = 20

# Valid message codes per lobby phase (after AUTH_OK, before START_GAME)
VALID_LOBBY_PREFIXES = {
    "QUEUE", "CREATE_ROOM", "JOIN_ROOM",
    "HISTORY_LIST_REQUEST", "HISTORY_GAME_REQUEST",
}


# ── Encryption helpers ────────────────────────────────────────────────────────

def _derive_key(salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", SECRET + PEPPER, salt, 100_000, dklen=32)


def _xor_stream(data: bytes, key: bytes, nonce: bytes) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < len(data):
        block = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        for b in block:
            if len(out) >= len(data):
                break
            out.append(data[len(out)] ^ b)
        counter += 1
    return bytes(out)


def send_secure(sock: socket.socket, message: str) -> None:
    salt = os.urandom(16)
    nonce = os.urandom(8)
    key = _derive_key(salt)
    ciphertext = _xor_stream(message.encode("utf-8"), key, nonce)
    payload = (
        f"{base64.b64encode(salt).decode()}."
        f"{base64.b64encode(nonce).decode()}."
        f"{base64.b64encode(ciphertext).decode()}{MSG_TERMINATOR}"
    )
    sock.sendall(payload.encode("utf-8"))


def recv_secure(sock: socket.socket) -> str | None:
    """Read exactly one newline-terminated encrypted message.

    TCP is a stream, so one recv can hold two messages. Peek first and take only up to the
    newline, so the next message stays in the socket for the next call.
    """
    data = b""
    while not data.endswith(b"\n"):
        waiting = sock.recv(4096, socket.MSG_PEEK)
        if not waiting:
            return None
        data += sock.recv(waiting.find(b"\n") + 1 or len(waiting))
        if len(data) > MAX_MESSAGE:
            raise ValueError("message too long")
    line = data[:-1]
    salt_b64, nonce_b64, ct_b64 = line.decode("utf-8").split(".", 2)
    salt = base64.b64decode(salt_b64)
    nonce = base64.b64decode(nonce_b64)
    ciphertext = base64.b64decode(ct_b64)
    key = _derive_key(salt)
    return _xor_stream(ciphertext, key, nonce).decode("utf-8")


def _receive(sock: socket.socket) -> str | None:
    """Like recv_secure, but a broken connection or unreadable data also counts as "they left"."""
    try:
        return recv_secure(sock)
    except (OSError, ValueError):
        return None


def _send(sock: socket.socket, message: str) -> None:
    """Send during a game. If the player is gone, the next read notices and ends the game properly."""
    try:
        send_secure(sock, message)
    except OSError:
        pass


def _is_connected(sock: socket.socket) -> bool:
    """Check a player who is waiting, without taking anything they sent out of the socket."""
    try:
        readable, _, _ = select.select([sock], [], [], 0)
        return not readable or sock.recv(1, socket.MSG_PEEK) != b""
    except (OSError, ValueError):
        return False


# ── Authentication ────────────────────────────────────────────────────────────

def _is_valid_name(name: str) -> bool:
    """Names travel inside messages like HISTORY_LIST:name,win,date|..., so they can't contain , or |."""
    return bool(name.strip()) and len(name) <= MAX_NAME and name.isprintable() and not set(name) & set(",|")


def handle_auth(client_socket: socket.socket) -> str | None:
    """Loop until a valid login or signup succeeds. Returns username or None."""
    send_secure(client_socket, "AUTH_REQ")
    while True:
        data = _receive(client_socket)
        if not data:
            return None

        if data.count(":") < 2:
            # Neither AUTH:name:password nor SIGNUP:name:password
            send_secure(client_socket, f"ILLEGAL_MSG:{ERR_ILLEGAL_MSG}")

        elif data.startswith("SIGNUP:"):
            _, username, password = data.split(":", 2)
            if not _is_valid_name(username):
                # ERR_BAD_NAME (08): this name would break other messages
                send_secure(client_socket, f"AUTH_FAIL:{ERR_BAD_NAME}")
            elif database.signup_user(username, password):
                stats = database.get_user_stats(username)
                send_secure(client_socket,
                            f"AUTH_OK:{stats['wins']},{stats['losses']},{stats['draws']}")
                return username
            else:
                # ERR_USERNAME_TAKEN (02): username already exists in the database
                send_secure(client_socket, f"AUTH_FAIL:{ERR_USERNAME_TAKEN}")

        elif data.startswith("AUTH:"):
            _, username, password = data.split(":", 2)
            if database.verify_user(username, password):
                stats = database.get_user_stats(username)
                send_secure(client_socket,
                            f"AUTH_OK:{stats['wins']},{stats['losses']},{stats['draws']}")
                return username
            else:
                # ERR_AUTH_FAIL (01): wrong username or password
                send_secure(client_socket, f"AUTH_FAIL:{ERR_AUTH_FAIL}")

        else:
            # Message arrived before AUTH_OK — out-of-order, reject it
            send_secure(client_socket, f"ILLEGAL_MSG:{ERR_ILLEGAL_MSG}")


# ── Matchmaking / lobby ───────────────────────────────────────────────────────

def start_match(p1: tuple, p2: tuple) -> None:
    print(f"[SERVER] Starting game: {p1[2]} (WHITE) vs {p2[2]} (BLACK)")
    _send(p1[0], "START_GAME:WHITE")
    _send(p2[0], "START_GAME:BLACK")
    threading.Thread(target=game_session, args=(p1, p2), daemon=True).start()


def _is_valid_lobby_message(data: str) -> bool:
    """Return True if the message belongs to the lobby phase."""
    prefix = data.split(":")[0]
    return prefix in VALID_LOBBY_PREFIXES


def _join_queue(player: tuple) -> tuple | None:
    """Return someone to play against, or None after adding the player to the queue."""
    with lobby_lock:
        while waiting_players:
            opponent = waiting_players.pop(0)
            if _is_connected(opponent[0]):
                return opponent
        waiting_players.append(player)
        return None


def _open_room(code: str, player: tuple) -> bool:
    """Open a private room. Returns False if someone is already waiting in a room with this code."""
    with lobby_lock:
        if code in rooms and _is_connected(rooms[code][0]):
            return False
        # Answer before the room exists: once it does, a guest can start the game at any moment.
        _send(player[0], "WAITING_FOR_ROOM")
        rooms[code] = player
        return True


def _take_room(code: str) -> tuple | None:
    """Return the player waiting in this room and close it, or None if nobody is there."""
    with lobby_lock:
        owner = rooms.pop(code, None)
    return owner if owner and _is_connected(owner[0]) else None


def handle_client(client_socket: socket.socket, player_id: int) -> None:
    print(f"[SERVER] Player {player_id} connected.")

    try:
        username = handle_auth(client_socket)
    except OSError:
        username = None
    if not username:
        client_socket.close()
        return
    player = (client_socket, player_id, username)

    while True:
        try:
            data = recv_secure(client_socket)
            if not data:
                break

            # ── Message-order guard: reject anything not valid in lobby phase ──
            if not _is_valid_lobby_message(data):
                send_secure(client_socket, f"ILLEGAL_MSG:{ERR_ILLEGAL_MSG}")
                continue

            if data == "QUEUE":
                # Answer before joining the queue: once we're in it, a game can start at any moment.
                send_secure(client_socket, "WAITING_FOR_OPPONENT")
                opponent = _join_queue(player)
                if opponent:
                    start_match(opponent, player)
                return  # game_session owns the socket, now or when an opponent arrives

            elif data.startswith("CREATE_ROOM:"):
                _, code = data.split(":", 1)
                if _open_room(code, player):
                    # The guest's thread starts the game. Reading on here would steal the owner's moves.
                    return
                # ERR_ROOM_EXISTS (03): room code already taken
                send_secure(client_socket, f"ROOM_EXISTS:{ERR_ROOM_EXISTS}")

            elif data.startswith("JOIN_ROOM:"):
                _, code = data.split(":", 1)
                owner = _take_room(code)
                if owner:
                    start_match(owner, player)
                    return  # game_session now owns the socket
                # ERR_ROOM_NOT_FOUND (04): room code does not exist
                send_secure(client_socket, f"ROOM_NOT_FOUND:{ERR_ROOM_NOT_FOUND}")

            elif data == "HISTORY_LIST_REQUEST":
                history_list = database.get_match_history_list(username)
                payload = "|".join(
                    f"{m['opponent']},{m['result']},{m['timestamp']}"
                    for m in history_list
                )
                send_secure(client_socket, f"HISTORY_LIST:{payload}")

            elif data.startswith("HISTORY_GAME_REQUEST:"):
                timestamp = data.split(":", 1)[1]
                moves = database.get_match_moves(username, timestamp)
                send_secure(client_socket, f"HISTORY_GAME:{'|'.join(moves)}")

        except (ConnectionError, ValueError, OSError):
            break

    client_socket.close()
    print(f"[SERVER] Player {player_id} ({username}) disconnected from lobby.")


# ── Game session ──────────────────────────────────────────────────────────────

def _legal_moves_payload(game: ChessGame, r: int, c: int) -> str:
    """Return a pipe-separated list of 'row,col' legal destinations for a square."""
    cols_map = "abcdefgh"
    rows_map = "87654321"
    try:
        square_index = chess.parse_square(f"{cols_map[c]}{rows_map[r]}")
    except Exception:
        return ""
    legal_squares = game.get_legal_moves_for_square(square_index)
    coords = [f"{7 - chess.square_rank(sq)},{chess.square_file(sq)}"
              for sq in legal_squares]
    return "|".join(coords)


def _parse_square(text: str) -> tuple[int, int] | None:
    """Read "row,col". Returns None for anything that isn't a square on the board."""
    try:
        r, c = map(int, text.split(","))
    except ValueError:
        return None
    return (r, c) if r in range(8) and c in range(8) else None


def game_session(player1: tuple, player2: tuple) -> None:
    """Run one game. Listens to both players, so resigning or leaving works on either player's turn."""
    p1_socket, _, p1_user = player1
    p2_socket, _, p2_user = player2

    game = ChessGame()
    turn_socket = p1_socket           # White moves first
    draw_offered_by = None            # Socket of the player whose draw offer is waiting for an answer
    moves: list[str] = []
    timestamp = datetime.now().isoformat()

    def save_result(p1_result: str, p2_result: str) -> None:
        database.update_stats_and_history(
            p1_user, p2_user, p1_result, p2_result, timestamp, moves
        )

    def save_loss(loser: socket.socket) -> None:
        save_result(*(("loss", "win") if loser is p1_socket else ("win", "loss")))

    def send_both(message: str) -> None:
        _send(p1_socket, message)
        _send(p2_socket, message)

    playing = True
    while playing:
        readable, _, _ = select.select([p1_socket, p2_socket], [], [])
        for sender in readable:
            other = p2_socket if sender is p1_socket else p1_socket
            data = _receive(sender)

            if not data:
                save_loss(sender)
                _send(other, "GAME_OVER:Opponent disconnected. You win!")
                playing = False

            elif data == "RESIGN":
                save_loss(sender)
                _send(other,  "GAME_OVER:Opponent resigned. You win!")
                _send(sender, "GAME_OVER:You resigned.")
                playing = False

            elif data.startswith("GET_LEGAL_MOVES:"):
                square = _parse_square(data.split(":", 1)[1])
                if square:
                    _send(sender, f"LEGAL_MOVES:{_legal_moves_payload(game, *square)}")
                else:
                    _send(sender, f"ILLEGAL_MSG:{ERR_ILLEGAL_MSG}")

            # ── Draw offers: nobody can move until the other player answers ───
            elif data == "OFFER_DRAW" and draw_offered_by is None:
                draw_offered_by = sender
                _send(other,  "DRAW_OFFERED")
                _send(sender, "DRAW_OFFERED_SENT")

            elif data == "ACCEPT_DRAW" and draw_offered_by is other:
                save_result("draw", "draw")
                send_both("GAME_OVER:Draw accepted. Game ended in a draw.")
                playing = False

            elif data == "DECLINE_DRAW" and draw_offered_by is other:
                draw_offered_by = None
                _send(other, "DRAW_DECLINED")

            # ── Moves ─────────────────────────────────────────────────────────
            elif data.startswith("MOVE:") and draw_offered_by is None:
                move = data.split(":", 1)[1]
                if sender is not turn_socket:
                    # ERR_NOT_YOUR_TURN (07): wait for the other player
                    _send(sender, f"NOT_YOUR_TURN:{ERR_NOT_YOUR_TURN}")
                elif not game.validate_move(move):
                    # ERR_MOVE_INVALID (05): illegal chess move
                    _send(sender, f"MOVE_INVALID:{ERR_MOVE_INVALID}")
                else:
                    moves.append(move)
                    turn_socket = other
                    _send(other,  f"OPPONENT_MOVE:{move}")
                    _send(sender, f"MOVE_VALID:{move}")

                    if game.is_game_over():
                        result = game.get_result()
                        if result == "1-0":
                            save_result("win", "loss")
                        elif result == "0-1":
                            save_result("loss", "win")
                        else:
                            save_result("draw", "draw")
                        send_both(f"GAME_OVER:{game.describe_end()}")
                        playing = False

            else:
                # ERR_ILLEGAL_MSG (06): unrecognised message, or not allowed right now
                _send(sender, f"ILLEGAL_MSG:{ERR_ILLEGAL_MSG}")

            if not playing:
                break

    p1_socket.close()
    p2_socket.close()


# ── Entry point ───────────────────────────────────────────────────────────────

def start_server() -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen()

    try:
        lan_ip = socket.gethostbyname(socket.gethostname())
    except Exception:
        lan_ip = "unknown"

    print("=" * 50)
    print(f"  PacketChess server started!")
    print(f"  Listening on port : {PORT}")
    print(f"  Your LAN IP       : {lan_ip}")
    print(f"  Tell clients to use SERVER_HOST = '{lan_ip}'")
    print("=" * 50)

    player_count = 0
    while True:
        client_socket, addr = server.accept()
        player_count += 1
        print(f"[SERVER] New connection from {addr}")
        threading.Thread(
            target=handle_client,
            args=(client_socket, player_count),
            daemon=True
        ).start()


if __name__ == "__main__":
    start_server()