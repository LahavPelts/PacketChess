import socket
import threading

# Server Configuration
HOST = '127.0.0.1'
PORT = 5555

# Matchmaking lobby
waiting_players = []
games = {}


def handle_client(client_socket, player_id):
    print(f"[SERVER] Player {player_id} connected.")
    # TODO: Implement secure login/signup here before entering lobby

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
    p1_socket, p1_id = player1
    p2_socket, p2_id = player2

    # Basic message relay loop
    while True:
        try:
            # Receive move request from a player
            # Format expected: "MOVE:e2,e4"
            data = p1_socket.recv(1024).decode('utf-8')
            if not data:
                break

            if data.startswith("MOVE:"):
                move = data.split(":")[1]
                # TODO: Implement server-side validation here (validate_move(move))
                # If valid, relay updated state to both players
                p2_socket.send(f"OPPONENT_MOVE:{move}".encode('utf-8'))
                p1_socket.send("MOVE_VALID".encode('utf-8'))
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