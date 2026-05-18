import socket
import pygame
import threading
import sys

# Pygame Setup
WIDTH, HEIGHT = 600, 600
ROWS, COLS = 8, 8
SQUARE_SIZE = WIDTH // COLS
WHITE_COLOR = (240, 217, 181)
BROWN_COLOR = (181, 136, 99)
SELECTED_COLOR = (130, 151, 105)

# Network Setup
client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect(('127.0.0.1', 5555))

selected_square = None
my_turn = False
player_color = None


def listen_to_server():
    global my_turn, player_color
    while True:
        try:
            message = client.recv(1024).decode('utf-8')
            if "START_GAME" in message:
                player_color = message.split(":")[1]
                my_turn = (player_color == "WHITE")
                print(f"[CLIENT] Game started! You are {player_color}")
            elif "OPPONENT_MOVE" in message:
                move = message.split(":")[1]
                print(f"[CLIENT] Opponent moved: {move}")
                # TODO: Update local board visualization state
                my_turn = True
            elif "MOVE_VALID" in message:
                my_turn = False
        except ConnectionError:
            print("[CLIENT] Disconnected from server.")
            break


# Start background thread to listen for server updates concurrently
threading.Thread(target=listen_to_server, daemon=True).start()


def draw_board(win):
    for row in range(ROWS):
        for col in range(COLS):
            color = WHITE_COLOR if (row + col) % 2 == 0 else BROWN_COLOR
            if selected_square == (row, col):
                color = SELECTED_COLOR
            pygame.draw.rect(win, color, (col * SQUARE_SIZE, row * SQUARE_SIZE, SQUARE_SIZE, SQUARE_SIZE))


def get_square_under_mouse(pos):
    x, y = pos
    row = y // SQUARE_SIZE
    col = x // SQUARE_SIZE
    return row, col


def main():
    global selected_square
    pygame.init()
    win = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Strategic Online Chess")

    clock = pygame.time.Clock()

    while True:
        clock.tick(60)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()

            elif event.type == pygame.MOUSEBUTTONDOWN:
                if my_turn:
                    row, col = get_square_under_mouse(pygame.mouse.get_pos())

                    if selected_square is None:
                        selected_square = (row, col)
                    else:
                        # Attempting a move from selected_square to (row, col)
                        start_str = f"{selected_square[0]},{selected_square[1]}"
                        end_str = f"{row},{col}"

                        # Send the click intentions to the server for validation
                        move_request = f"MOVE:{start_str}->{end_str}"
                        client.send(move_request.encode('utf-8'))

                        selected_square = None

        draw_board(win)
        pygame.display.flip()


if __name__ == "__main__":
    main()