import socket
import threading
from chess_logic import ChessGame
import base64
import os
import hashlib
import database
from datetime import datetime

# Server Configuration
HOST = '127.0.0.1'
PORT = 5555

# Matchmaking lobby
waiting_players = []
games = {}
rooms = {}
match_history = {}

SECRET = b"packetchess_shared_secret"
PEPPER = b"packetchess_pepper"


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


def send_secure(sock, message: str):
    salt = os.urandom(16)
    nonce = os.urandom(8)
    key = _derive_key(salt)
    ciphertext = _xor_stream(message.encode("utf-8"), key, nonce)
    payload = f"{base64.b64encode(salt).decode()}.{base64.b64encode(nonce).decode()}.{base64.b64encode(ciphertext).decode()}\n"
    sock.sendall(payload.encode("utf-8"))


def recv_secure(sock):
    data = b""
    while b"\n" not in data:
        chunk = sock.recv(1024)
        if not chunk:
            return None
        data += chunk
    line, _, _ = data.partition(b"\n")
    salt_b64, nonce_b64, ct_b64 = line.decode("utf-8").split(".", 2)
    salt = base64.b64decode(salt_b64.encode("utf-8"))
    nonce = base64.b64decode(nonce_b64.encode("utf-8"))
    ciphertext = base64.b64decode(ct_b64.encode("utf-8"))
    key = _derive_key(salt)
    return _xor_stream(ciphertext, key, nonce).decode("utf-8")


def handle_auth(client_socket):
    send_secure(client_socket, "AUTH_REQ")
    while True:
        data = recv_secure(client_socket)
        if not data:
            return None
        if data.startswith("SIGNUP:"):
            _, username, password = data.split(":", 2)
            if database.signup_user(username, password):
                stats = database.get_user_stats(username)
                send_secure(client_socket, f"AUTH_OK:{stats['wins']},{stats['losses']},{stats['draws']}")
                return username
            else:
                send_secure(client_socket, "AUTH_FAIL")
        elif data.startswith("AUTH:"):
            _, username, password = data.split(":", 2)
            if database.verify_user(username, password):
                stats = database.get_user_stats(username)
                send_secure(client_socket, f"AUTH_OK:{stats['wins']},{stats['losses']},{stats['draws']}")
                return username
            else:
                send_secure(client_socket, "AUTH_FAIL")


def start_match(p1, p2):
    print(f"[SERVER] Starting game between {p1[1]} and {p2[1]}")
    send_secure(p1[0], "START_GAME:WHITE")
    send_secure(p2[0], "START_GAME:BLACK")
    threading.Thread(target=game_session, args=(p1, p2)).start()


def handle_client(client_socket, player_id):
    print(f"[SERVER] Player {player_id} connected.")

    username = handle_auth(client_socket)
    if not username:
        client_socket.close()
        return

    in_game = False
    while True:
        try:
            data = recv_secure(client_socket)
            if not data:
                break

            if data == "QUEUE" and not in_game:
                waiting_players.append((client_socket, player_id, username))
                send_secure(client_socket, "WAITING_FOR_OPPONENT")
                if len(waiting_players) >= 2:
                    p1 = waiting_players.pop(0)
                    p2 = waiting_players.pop(0)
                    start_match(p1, p2)
                in_game = True
                return  # Exit handle_client; game_session now owns the socket

            if data.startswith("CREATE_ROOM:") and not in_game:
                _, code = data.split(":", 1)
                if code in rooms:
                    send_secure(client_socket, "ROOM_EXISTS")
                else:
                    rooms[code] = (client_socket, player_id, username)
                    send_secure(client_socket, "WAITING_FOR_ROOM")
                    # Keep loop running to wait for JOIN_ROOM
                    continue

            if data.startswith("JOIN_ROOM:") and not in_game:
                _, code = data.split(":", 1)
                if code not in rooms:
                    send_secure(client_socket, "ROOM_NOT_FOUND")
                else:
                    p1 = rooms.pop(code)
                    p2 = (client_socket, player_id, username)
                    start_match(p1, p2)
                in_game = True
                return  # Exit handle_client; game_session now owns the socket

            if data == "HISTORY_LIST_REQUEST":
                history_list = database.get_match_history_list(username)
                payload = "|".join([f"{m['opponent']},{m['result']},{m['timestamp']}" for m in history_list])
                send_secure(client_socket, f"HISTORY_LIST:{payload}")
            
            if data.startswith("HISTORY_GAME_REQUEST:"):
                timestamp = data.split(":", 1)[1]
                moves = database.get_match_moves(username, timestamp)
                send_secure(client_socket, f"HISTORY_GAME:{'|'.join(moves)}")
        except (ConnectionError, ValueError):
            break
    client_socket.close()


def game_session(player1, player2):
    p1_socket, p1_id, p1_user = player1
    p2_socket, p2_id, p2_user = player2
    
    game = ChessGame()
    turn_is_white = True
    moves = []
    timestamp = datetime.now().isoformat()

    while True:
        try:
            current_socket = p1_socket if turn_is_white else p2_socket
            other_socket = p2_socket if turn_is_white else p1_socket
            
            data = recv_secure(current_socket)
            if not data:
                winner, loser = (p2_user, p1_user) if turn_is_white else (p1_user, p2_user)
                database.update_stats_and_history(winner, loser, "win", "loss", timestamp, moves)
                send_secure(other_socket, f"GAME_OVER:Opponent disconnected. You win!")
                break

            if data.startswith("MOVE:"):
                move = data.split(":")[1]

                if game.validate_move(move):
                    moves.append(move)
                    send_secure(other_socket, f"OPPONENT_MOVE:{move}")
                    send_secure(current_socket, f"MOVE_VALID:{move}")
                    
                    if game.is_game_over():
                        result = game.get_result()
                        p1_result, p2_result = ("win", "loss") if result == "1-0" else ("loss", "win") if result == "0-1" else ("draw", "draw")
                        database.update_stats_and_history(p1_user, p2_user, p1_result, p2_result, timestamp, moves)
                        
                        end_message = f"GAME_OVER:Checkmate! {'White' if p1_result == 'win' else 'Black'} wins." if game.is_checkmate() else "GAME_OVER:Stalemate! It's a draw."
                        send_secure(p1_socket, end_message)
                        send_secure(p2_socket, end_message)
                        break
                    
                    turn_is_white = not turn_is_white
                else:
                    send_secure(current_socket, "MOVE_INVALID")
            
            elif data.startswith("GET_LEGAL_MOVES:"):
                try:
                    square_str = data.split(":")[1]
                    r, c = map(int, square_str.split(","))
                    cols = "abcdefgh"
                    rows = "87654321"
                    square_index = chess.parse_square(f"{cols[c]}{rows[r]}")
                    
                    legal_squares = game.get_legal_moves_for_square(square_index)
                    
                    # Convert square indices back to row,col
                    move_coords = []
                    for sq in legal_squares:
                        col = chess.square_file(sq)
                        row = chess.square_rank(sq)
                        move_coords.append(f"{7-row},{col}")

                    send_secure(current_socket, f"LEGAL_MOVES:{'|'.join(move_coords)}")
                except Exception as e:
                    print(f"Error getting legal moves: {e}")

            elif data == "RESIGN":
                winner_socket, loser_socket = other_socket, current_socket
                winner_user, loser_user = (p2_user, p1_user) if turn_is_white else (p1_user, p2_user)
                database.update_stats_and_history(winner_user, loser_user, "win", "loss", timestamp, moves)
                send_secure(winner_socket, "GAME_OVER:Opponent resigned. You win!")
                send_secure(loser_socket, "GAME_OVER:You resigned. You lose.")
                break
            
            elif data == "OFFER_DRAW":
                send_secure(other_socket, "DRAW_OFFERED")
                send_secure(current_socket, "DRAW_OFFERED_SENT")
            
            elif data == "ACCEPT_DRAW":
                database.update_stats_and_history(p1_user, p2_user, "draw", "draw", timestamp, moves)
                send_secure(current_socket, "GAME_OVER:Draw accepted. Game ended in a draw.")
                send_secure(other_socket, "GAME_OVER:Draw accepted. Game ended in a draw.")
                break
            
            elif data == "DECLINE_DRAW":
                send_secure(other_socket, "DRAW_DECLINED")
        except (ConnectionError, ValueError):
            break

    try:
        p1_socket.close()
        p2_socket.close()
    except:
        pass


def start_server():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind((HOST, PORT))
    server.listen()
    print(f"[SERVER] Listening on {HOST}:{PORT}...")

    player_count = 0
    while True:
        client_socket, addr = server.accept()
        player_count += 1
        client_thread = threading.Thread(target=handle_client, args=(client_socket, player_count))
        client_thread.start()


if __name__ == "__main__":
    start_server()