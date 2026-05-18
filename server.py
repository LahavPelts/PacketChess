import socket
import threading
from chess_logic import ChessGame

# Server Configuration
HOST = '127.0.0.1'
PORT = 5555

# Matchmaking lobby
waiting_players = []
games = {}

# Mock database for user auth
users_db = {"testuser": "password123"}


def handle_auth(client_socket):
    # Mock implementation of secure login/signup
    # In a real app, use hashed passwords, TLS, and proper database
    client_socket.send("AUTH_REQ".encode('utf-8'))
    # Assuming success for now
    return True


def handle_client(client_socket, player_id):
    print(f"[SERVER] Player {player_id} connected.")

    # Implement secure login/signup here before entering lobby
    if not handle_auth(client_socket):
        client_socket.close()
        return

    # Enter Matchmaking Lobby
    waiting_players.append((client_socket, player_id))
    client_socket.send("WAITING_FOR_OPPONENT".encode('utf-8'))

    # Check if we can form a match
    if len(waiting_players) >= 2:
        p1 = waiting_players.pop(0)
        p2 = waiting_players.pop(0)

        # Start a game session thread or handle game loops
        print(f"[SERVER] Starting game between {p1[1]} and {p2[1]}")
        p1[0].send("START_GAME:WHITE".encode('utf-8'))
        p2[0].send("START_GAME:BLACK".encode('utf-8'))

        # Pass sockets to a dedicated game handler thread
        threading.Thread(target=game_session, args=(p1, p2)).start()


def game_session(player1, player2):
    p1_socket, p1_id = player1 # White
    p2_socket, p2_id = player2 # Black
    
    game = ChessGame()
    turn_is_white = True

    while True:
        try:
            current_socket = p1_socket if turn_is_white else p2_socket
            other_socket = p2_socket if turn_is_white else p1_socket
            
            data = current_socket.recv(1024).decode('utf-8')
            if not data:
                break

            if data.startswith("MOVE:"):
                move = data.split(":")[1]

                if game.validate_move(move):
                    other_socket.send(f"OPPONENT_MOVE:{move}".encode('utf-8'))
                    current_socket.send(f"MOVE_VALID:{move}".encode('utf-8'))
                    turn_is_white = not turn_is_white
                else:
                    current_socket.send("MOVE_INVALID".encode('utf-8'))
        except ConnectionError:
            break

    p1_socket.close()
    p2_socket.close()


def start_server():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind((HOST, PORT))
    server.listen()
    print(f"[SERVER] Listening on {HOST}:{PORT}...")

    player_count = 0
    while True:
        client_socket, addr = server.accept()
        player_count += 1
        # Handle each client in a separate thread
        client_thread = threading.Thread(target=handle_client, args=(client_socket, player_count))
        client_thread.start()


if __name__ == "__main__":
    start_server()