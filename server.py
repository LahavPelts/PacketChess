__author__ = 'lahav pelts'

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

# Matchmaking state
waiting_players = []
rooms = {}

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

# ── Protocol structure constants ──────────────────────────────────────────────
MSG_TERMINATOR = "\n"   # Every encrypted message ends with \n (variable-length delimiter)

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
    """Read exactly one newline-terminated encrypted message."""
    data = b""
    while b"\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            return None
        data += chunk
    line, _, _ = data.partition(b"\n")
    salt_b64, nonce_b64, ct_b64 = line.decode("utf-8").split(".", 2)
    salt = base64.b64decode(salt_b64)
    nonce = base64.b64decode(nonce_b64)
    ciphertext = base64.b64decode(ct_b64)
    key = _derive_key(salt)
    return _xor_stream(ciphertext, key, nonce).decode("utf-8")


# ── Authentication ────────────────────────────────────────────────────────────

def handle_auth(client_socket: socket.socket) -> str | None:
    """Loop until a valid login or signup succeeds. Returns username or None."""
    send_secure(client_socket, "AUTH_REQ")
    while True:
        data = recv_secure(client_socket)
        if not data:
            return None

        if data.startswith("SIGNUP:"):
            _, username, password = data.split(":", 2)
            if database.signup_user(username, password):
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
    send_secure(p1[0], "START_GAME:WHITE")
    send_secure(p2[0], "START_GAME:BLACK")
    threading.Thread(target=game_session, args=(p1, p2), daemon=True).start()


def _is_valid_lobby_message(data: str) -> bool:
    """Return True if the message belongs to the lobby phase."""
    prefix = data.split(":")[0]
    return prefix in VALID_LOBBY_PREFIXES


def handle_client(client_socket: socket.socket, player_id: int) -> None:
    print(f"[SERVER] Player {player_id} connected.")

    username = handle_auth(client_socket)
    if not username:
        client_socket.close()
        return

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
                waiting_players.append((client_socket, player_id, username))
                send_secure(client_socket, "WAITING_FOR_OPPONENT")
                if len(waiting_players) >= 2:
                    p1 = waiting_players.pop(0)
                    p2 = waiting_players.pop(0)
                    start_match(p1, p2)
                return  # game_session now owns the socket

            elif data.startswith("CREATE_ROOM:"):
                _, code = data.split(":", 1)
                if code in rooms:
                    # ERR_ROOM_EXISTS (03): room code already taken
                    send_secure(client_socket, f"ROOM_EXISTS:{ERR_ROOM_EXISTS}")
                else:
                    rooms[code] = (client_socket, player_id, username)
                    send_secure(client_socket, "WAITING_FOR_ROOM")

            elif data.startswith("JOIN_ROOM:"):
                _, code = data.split(":", 1)
                if code not in rooms:
                    # ERR_ROOM_NOT_FOUND (04): room code does not exist
                    send_secure(client_socket, f"ROOM_NOT_FOUND:{ERR_ROOM_NOT_FOUND}")
                else:
                    p1 = rooms.pop(code)
                    p2 = (client_socket, player_id, username)
                    start_match(p1, p2)
                return  # game_session now owns the socket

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


def game_session(player1: tuple, player2: tuple) -> None:
    p1_socket, _, p1_user = player1
    p2_socket, _, p2_user = player2

    game = ChessGame()
    turn_is_white = True
    moves: list[str] = []
    timestamp = datetime.now().isoformat()

    draw_offer_pending = False

    def finish_game(p1_result: str, p2_result: str, message: str) -> None:
        database.update_stats_and_history(
            p1_user, p2_user, p1_result, p2_result, timestamp, moves
        )
        send_secure(p1_socket, f"GAME_OVER:{message}")
        send_secure(p2_socket, f"GAME_OVER:{message}")

    def close_sockets() -> None:
        for s in (p1_socket, p2_socket):
            try:
                s.close()
            except OSError:
                pass

    while True:
        current_socket = p1_socket if turn_is_white else p2_socket
        other_socket   = p2_socket if turn_is_white else p1_socket
        current_user   = p1_user   if turn_is_white else p2_user
        other_user     = p2_user   if turn_is_white else p1_user

        try:
            listen_socket = other_socket if draw_offer_pending else current_socket

            data = recv_secure(listen_socket)
            if not data:
                if draw_offer_pending:
                    winner_user, loser_user = current_user, other_user
                    winner_socket = current_socket
                else:
                    winner_user, loser_user = other_user, current_user
                    winner_socket = other_socket
                database.update_stats_and_history(
                    winner_user, loser_user, "win", "loss", timestamp, moves
                )
                send_secure(winner_socket, "GAME_OVER:Opponent disconnected. You win!")
                break

            # ── Draw offer response (from the non-active player) ──────────────
            if draw_offer_pending:
                if data == "ACCEPT_DRAW":
                    finish_game("draw", "draw", "Draw accepted. Game ended in a draw.")
                    break
                elif data == "DECLINE_DRAW":
                    send_secure(current_socket, "DRAW_DECLINED")
                    draw_offer_pending = False
                continue

            # ── Regular turn messages ─────────────────────────────────────────
            if data.startswith("MOVE:"):
                move = data.split(":", 1)[1]
                if game.validate_move(move):
                    moves.append(move)
                    send_secure(other_socket,   f"OPPONENT_MOVE:{move}")
                    send_secure(current_socket, f"MOVE_VALID:{move}")

                    if game.is_game_over():
                        result = game.get_result()
                        if result == "1-0":
                            p1_result, p2_result = "win", "loss"
                            msg = "Checkmate! White wins."
                        elif result == "0-1":
                            p1_result, p2_result = "loss", "win"
                            msg = "Checkmate! Black wins."
                        else:
                            p1_result, p2_result = "draw", "draw"
                            msg = "Stalemate! It's a draw."
                        finish_game(p1_result, p2_result, msg)
                        break

                    turn_is_white = not turn_is_white
                else:
                    # ERR_MOVE_INVALID (05): illegal chess move
                    send_secure(current_socket, f"MOVE_INVALID:{ERR_MOVE_INVALID}")

            elif data.startswith("GET_LEGAL_MOVES:"):
                square_str = data.split(":", 1)[1]
                r, c = map(int, square_str.split(","))
                payload = _legal_moves_payload(game, r, c)
                send_secure(current_socket, f"LEGAL_MOVES:{payload}")

            elif data == "RESIGN":
                winner_user_res = other_user
                loser_user_res  = current_user
                database.update_stats_and_history(
                    winner_user_res, loser_user_res, "win", "loss", timestamp, moves
                )
                send_secure(other_socket,   "GAME_OVER:Opponent resigned. You win!")
                send_secure(current_socket, "GAME_OVER:You resigned.")
                break

            elif data == "OFFER_DRAW":
                draw_offer_pending = True
                send_secure(other_socket,   "DRAW_OFFERED")
                send_secure(current_socket, "DRAW_OFFERED_SENT")

            else:
                # ERR_ILLEGAL_MSG (06): unrecognised message in game phase
                send_secure(current_socket, f"ILLEGAL_MSG:{ERR_ILLEGAL_MSG}")

        except (ConnectionError, ValueError, OSError):
            break

    close_sockets()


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