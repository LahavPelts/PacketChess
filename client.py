#python client.py

import socket
import pygame
import threading
import sys
import base64
import os
import hashlib

# Pygame Setup
WIDTH, HEIGHT = 600, 600
ROWS, COLS = 8, 8
SQUARE_SIZE = WIDTH // COLS
WHITE_COLOR = (240, 217, 181)
BROWN_COLOR = (181, 136, 99)
SELECTED_COLOR = (130, 151, 105)
NAVY_BLUE = (0, 0, 40)
LIGHT_TEXT = (220, 220, 255)
GOLD_TEXT = (255, 215, 0)
LEGAL_MOVE_HINT_COLOR = (180, 255, 180, 100)
PREMOVE_COLOR = (255, 165, 0, 100)

# Network Setup
client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
try:
    client.connect(('127.0.0.1', 5555))
except ConnectionRefusedError:
    print("[CLIENT] Connection failed. Is the server running?")
    sys.exit()

selected_square = None
my_turn = False
player_color = None
history_mode = False
history_moves = []
history_index = 0
premove = None
legal_moves_for_selected = []

ui_mode = "auth"  # auth, menu, room, waiting, history, game, end
auth_username = ""
auth_password = ""
auth_message = ""
auth_field = "username"
room_code = ""
room_action = None
menu_message = ""
end_game_message = ""
player_stats = {"wins": 0, "losses": 0, "draws": 0}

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

pygame.font.init()
PIECE_FONT = pygame.font.SysFont("Arial", 40, bold=True)
UI_FONT = pygame.font.SysFont("Arial", 28, bold=True)
SMALL_FONT = pygame.font.SysFont("Arial", 18)

def draw_text(win, text, pos, color=LIGHT_TEXT, font=UI_FONT, center=False):
    text_surface = font.render(text, True, color)
    if center:
        pos = (pos[0] - text_surface.get_width() // 2, pos[1])
    win.blit(text_surface, pos)

def draw_button(win, rect, text):
    pygame.draw.rect(win, (70, 70, 90), rect, border_radius=8)
    draw_text(win, text, (rect.centerx, rect.y + 5), font=UI_FONT, center=True)

def draw_input_box(win, rect, text, active):
    color = (90, 90, 110) if active else (50, 50, 70)
    pygame.draw.rect(win, color, rect, border_radius=8)
    draw_text(win, text, (rect.x + 10, rect.y + 5), font=UI_FONT)

def draw_auth_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "PacketChess", (WIDTH // 2, 50), GOLD_TEXT, center=True)
    user_rect = pygame.Rect(150, 150, 300, 40)
    pass_rect = pygame.Rect(150, 210, 300, 40)
    draw_input_box(win, user_rect, f"User: {auth_username}", auth_field == 'username')
    draw_input_box(win, pass_rect, f"Pass: {'*' * len(auth_password)}", auth_field == 'password')
    login_btn = pygame.Rect(150, 280, 140, 40)
    signup_btn = pygame.Rect(310, 280, 140, 40)
    draw_button(win, login_btn, "Login")
    draw_button(win, signup_btn, "Sign Up")
    if auth_message:
        draw_text(win, auth_message, (WIDTH // 2, 340), (255, 100, 100), center=True)
    return login_btn, signup_btn, user_rect, pass_rect

def draw_menu_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Lobby", (WIDTH // 2, 50), GOLD_TEXT, center=True)
    stats = f"W: {player_stats['wins']} | L: {player_stats['losses']} | D: {player_stats['draws']}"
    draw_text(win, stats, (WIDTH // 2, 100), LIGHT_TEXT, font=SMALL_FONT, center=True)
    queue_btn = pygame.Rect(200, 150, 200, 40)
    create_btn = pygame.Rect(200, 210, 200, 40)
    join_btn = pygame.Rect(200, 270, 200, 40)
    hist_btn = pygame.Rect(200, 330, 200, 40)
    draw_button(win, queue_btn, "Join Queue")
    draw_button(win, create_btn, "Create Room")
    draw_button(win, join_btn, "Join Room")
    draw_button(win, hist_btn, "History")
    if menu_message:
        draw_text(win, menu_message, (WIDTH // 2, 400), (255, 100, 100), center=True)
    return queue_btn, create_btn, join_btn, hist_btn

def draw_room_ui(win):
    win.fill(NAVY_BLUE)
    action_text = "Create Room" if room_action == 'create' else "Join Room"
    draw_text(win, action_text, (WIDTH // 2, 100), GOLD_TEXT, center=True)
    code_rect = pygame.Rect(150, 200, 300, 40)
    draw_input_box(win, code_rect, f"Code: {room_code}", True)
    submit_btn = pygame.Rect(150, 270, 140, 40)
    back_btn = pygame.Rect(310, 270, 140, 40)
    draw_button(win, submit_btn, "Submit")
    draw_button(win, back_btn, "Back")
    return submit_btn, back_btn, code_rect

def draw_waiting_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Waiting for opponent...", (WIDTH // 2, 250), LIGHT_TEXT, center=True)

def draw_end_game_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Game Over", (WIDTH // 2, 150), GOLD_TEXT, center=True)
    draw_text(win, end_game_message, (WIDTH // 2, 220), LIGHT_TEXT, center=True)
    back_btn = pygame.Rect(200, 300, 200, 40)
    draw_button(win, back_btn, "Back to Lobby")
    return back_btn

def draw_history_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Match History", (WIDTH // 2, 50), GOLD_TEXT, center=True)
    draw_text(win, f"Moves: {history_index}/{len(history_moves)}", (WIDTH // 2, 100), LIGHT_TEXT, center=True)
    draw_text(win, "Use LEFT/RIGHT arrows to navigate", (WIDTH // 2, 140), SMALL_FONT, center=True)
    back_btn = pygame.Rect(200, 300, 200, 40)
    draw_button(win, back_btn, "Back to Lobby")
    return back_btn

def setup_board():
    state = {}
    pieces = ["R", "N", "B", "Q", "K", "B", "N", "R"]
    for c in range(8):
        state[(0, c)] = pieces[c].lower()
        state[(1, c)] = "p"
        state[(6, c)] = "P"
        state[(7, c)] = pieces[c]
    return state

board_state = setup_board()

def reset_board():
    global board_state
    board_state = setup_board()

def load_history_position(index):
    reset_board()
    for move in history_moves[:index]:
        apply_move(move)

def is_flipped():
    return player_color == "BLACK"

def to_board_coords(display_row, display_col):
    if is_flipped():
        return 7 - display_row, 7 - display_col
    return display_row, display_col

def apply_move(move):
    start_str, end_str = move.split("->")
    start = tuple(map(int, start_str.split(",")))
    end = tuple(map(int, end_str.split(",")))
    if start in board_state:
        board_state[end] = board_state.pop(start)

def listen_to_server():
    global my_turn, player_color, history_mode, history_moves, history_index, ui_mode, auth_message, menu_message, end_game_message, player_stats, legal_moves_for_selected, premove
    while True:
        try:
            message = recv_secure(client)
            if not message:
                break
            if "START_GAME" in message:
                player_color = message.split(":")[1]
                my_turn = (player_color == "WHITE")
                ui_mode = "game"
            elif "WAITING_FOR_OPPONENT" in message or "WAITING_FOR_ROOM" in message:
                ui_mode = "waiting"
            elif "AUTH_OK" in message:
                auth_message = ""
                ui_mode = "menu"
                try:
                    parts = message.split(":")[1].split(",")
                    player_stats["wins"], player_stats["losses"], player_stats["draws"] = map(int, parts)
                except (IndexError, ValueError):
                    pass
            elif "AUTH_FAIL" in message:
                auth_message = "Login failed."
            elif "ROOM_EXISTS" in message:
                menu_message = "Room code taken."
                ui_mode = "menu"
            elif "ROOM_NOT_FOUND" in message:
                menu_message = "Room not found."
                ui_mode = "menu"
            elif "OPPONENT_MOVE" in message:
                move = message.split(":")[1]
                apply_move(move)
                my_turn = True
                legal_moves_for_selected = []
                if premove:
                    start_sq, end_sq = premove
                    premove_req = f"MOVE:{start_sq[0]},{start_sq[1]}->{end_sq[0]},{end_sq[1]}"
                    send_secure(client, premove_req)
                    premove = None
            elif "MOVE_VALID" in message:
                move = message.split(":")[1]
                apply_move(move)
                my_turn = False
            elif "GAME_OVER" in message:
                end_game_message = message.split(":", 1)[1]
                ui_mode = "end"
            elif "LEGAL_MOVES" in message:
                payload = message.split(":", 1)[1]
                if not payload:
                    legal_moves_for_selected = []
                else:
                    legal_moves_for_selected = [tuple(map(int, m.split(','))) for m in payload.split('|')]
            elif "HISTORY:" in message:
                payload = message.split(":", 1)[1]
                history_moves = [m for m in payload.split("|") if m]
                history_index = len(history_moves)
                history_mode = True
                ui_mode = "history_board"
                load_history_position(history_index)
        except (ConnectionError, ValueError):
            print("[CLIENT] Disconnected from server.")
            break

threading.Thread(target=listen_to_server, daemon=True).start()

def draw_board(win):
    for display_row in range(ROWS):
        for display_col in range(COLS):
            color = WHITE_COLOR if (display_row + display_col) % 2 == 0 else BROWN_COLOR
            board_row, board_col = to_board_coords(display_row, display_col)
            if selected_square == (board_row, board_col):
                color = SELECTED_COLOR
            pygame.draw.rect(win, color, (display_col * SQUARE_SIZE, display_row * SQUARE_SIZE, SQUARE_SIZE, SQUARE_SIZE))
            
            # Highlight legal moves
            if (board_row, board_col) in legal_moves_for_selected:
                s = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
                pygame.draw.circle(s, LEGAL_MOVE_HINT_COLOR, (SQUARE_SIZE // 2, SQUARE_SIZE // 2), 15)
                win.blit(s, (display_col * SQUARE_SIZE, display_row * SQUARE_SIZE))

            # Highlight premove
            if premove and ((board_row, board_col) == premove[0] or (board_row, board_col) == premove[1]):
                s = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
                s.fill(PREMOVE_COLOR)
                win.blit(s, (display_col * SQUARE_SIZE, display_row * SQUARE_SIZE))

            if (board_row, board_col) in board_state:
                piece = board_state[(board_row, board_col)]
                text_color = (255, 255, 255) if piece.isupper() else (0, 0, 0)
                text = PIECE_FONT.render(piece.upper(), True, text_color)
                win.blit(text, (display_col * SQUARE_SIZE + (SQUARE_SIZE - text.get_width()) // 2, display_row * SQUARE_SIZE + (SQUARE_SIZE - text.get_height()) // 2))
    if ui_mode == "game":
        resign_btn = pygame.Rect(WIDTH - 130, HEIGHT - 46, 120, 36)
        draw_button(win, resign_btn, "Resign")
        return resign_btn
    return None

def get_square_under_mouse(pos):
    x, y = pos
    row = y // SQUARE_SIZE
    col = x // SQUARE_SIZE
    return to_board_coords(row, col)

def main():
    global selected_square, history_index, history_mode, auth_username, auth_password, auth_field, ui_mode, room_code, room_action, menu_message, legal_moves_for_selected, premove
    pygame.init()
    win = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("PacketChess")
    clock = pygame.time.Clock()

    while True:
        events = pygame.event.get()
        for event in events:
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()

            if ui_mode == "auth":
                login_btn, signup_btn, user_rect, pass_rect = draw_auth_ui(win)
                if event.type == pygame.MOUSEBUTTONDOWN:
                    if user_rect.collidepoint(event.pos):
                        auth_field = "username"
                    elif pass_rect.collidepoint(event.pos):
                        auth_field = "password"
                    elif login_btn.collidepoint(event.pos):
                        send_secure(client, f"AUTH:{auth_username}:{auth_password}")
                    elif signup_btn.collidepoint(event.pos):
                        send_secure(client, f"SIGNUP:{auth_username}:{auth_password}")
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_BACKSPACE:
                        if auth_field == 'username': auth_username = auth_username[:-1]
                        else: auth_password = auth_password[:-1]
                    elif event.key == pygame.K_TAB:
                        auth_field = 'password' if auth_field == 'username' else 'username'
                    else:
                        if auth_field == 'username': auth_username += event.unicode
                        else: auth_password += event.unicode
            elif ui_mode == "menu":
                queue_btn, create_btn, join_btn, hist_btn = draw_menu_ui(win)
                if event.type == pygame.MOUSEBUTTONDOWN:
                    if queue_btn.collidepoint(event.pos):
                        send_secure(client, "QUEUE")
                    elif create_btn.collidepoint(event.pos):
                        ui_mode, room_action, room_code, menu_message = "room", "create", "", ""
                    elif join_btn.collidepoint(event.pos):
                        ui_mode, room_action, room_code, menu_message = "room", "join", "", ""
                    elif hist_btn.collidepoint(event.pos):
                        send_secure(client, "HISTORY_REQUEST")
            elif ui_mode == "room":
                submit_btn, back_btn, code_rect = draw_room_ui(win)
                if event.type == pygame.MOUSEBUTTONDOWN:
                    if submit_btn.collidepoint(event.pos):
                        send_secure(client, f"{'CREATE_ROOM' if room_action == 'create' else 'JOIN_ROOM'}:{room_code}")
                    elif back_btn.collidepoint(event.pos):
                        ui_mode = "menu"
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_BACKSPACE: room_code = room_code[:-1]
                    else: room_code += event.unicode
            elif ui_mode == "end":
                back_btn = draw_end_game_ui(win)
                if event.type == pygame.MOUSEBUTTONDOWN and back_btn.collidepoint(event.pos):
                    ui_mode = "menu"
            elif ui_mode == "history_board":
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_LEFT and history_index > 0:
                        history_index -= 1; load_history_position(history_index)
                    elif event.key == pygame.K_RIGHT and history_index < len(history_moves):
                        history_index += 1; load_history_position(history_index)
                    elif event.key == pygame.K_ESCAPE:
                        ui_mode = "menu"
            elif ui_mode == "game":
                if event.type == pygame.MOUSEBUTTONDOWN:
                    resign_btn = draw_board(win)
                    if resign_btn and resign_btn.collidepoint(event.pos):
                        send_secure(client, "RESIGN")
                        continue

                    row, col = get_square_under_mouse(event.pos)
                    if selected_square is None:
                        if (row, col) in board_state:
                            selected_square = (row, col)
                            if my_turn: # Only request legal moves if it's our turn
                                send_secure(client, f"GET_LEGAL_MOVES:{row},{col}")
                    else:
                        if my_turn:
                            move = f"{selected_square[0]},{selected_square[1]}->{row},{col}"
                            send_secure(client, f"MOVE:{move}")
                        else: # It's not our turn, so this is a premove
                            premove = (selected_square, (row, col))
                        
                        selected_square = None
                        legal_moves_for_selected = []

        win.fill(NAVY_BLUE)
        if ui_mode == "auth": draw_auth_ui(win)
        elif ui_mode == "menu": draw_menu_ui(win)
        elif ui_mode == "room": draw_room_ui(win)
        elif ui_mode == "waiting": draw_waiting_ui(win)
        elif ui_mode == "end": draw_end_game_ui(win)
        elif ui_mode == "history_board":
            draw_board(win)
            draw_history_ui(win)
        elif ui_mode == "game": draw_board(win)
        pygame.display.flip()

if __name__ == "__main__":
    main()