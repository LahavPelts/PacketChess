#python client.py

import socket
import pygame
import threading
import sys
import base64
import os
import hashlib

# Pygame Setup
WIDTH, HEIGHT = 900, 600
BOARD_SIZE = 600
PANEL_WIDTH = WIDTH - BOARD_SIZE
ROWS, COLS = 8, 8
SQUARE_SIZE = BOARD_SIZE // COLS
WHITE_COLOR = (240, 217, 181)
BROWN_COLOR = (181, 136, 99)
SELECTED_COLOR = (130, 151, 105)
NAVY_BLUE = (0, 0, 40)
LIGHT_TEXT = (220, 220, 255)
GOLD_TEXT = (255, 215, 0)
LEGAL_MOVE_HINT_COLOR = (180, 255, 180, 100)
PREMOVE_COLOR = (255, 165, 0, 100)
PANEL_COLOR = (20, 20, 50)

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
match_history_list = []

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

def draw_history_list_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Match History", (WIDTH // 2, 30), GOLD_TEXT, center=True)
    
    y_offset = 80
    match_buttons = []
    for i, match in enumerate(match_history_list):
        if y_offset > HEIGHT - 100: break # Don't draw off screen
        match_text = f"{match['result'].upper()} vs {match['opponent']} - {match['timestamp'][:10]}"
        rect = pygame.Rect(50, y_offset, 500, 35)
        draw_button(win, rect, "") # Draw empty button bg
        draw_text(win, match_text, (60, y_offset + 5), font=SMALL_FONT)
        match_buttons.append((rect, match['timestamp']))
        y_offset += 45

    back_btn = pygame.Rect(200, HEIGHT - 60, 200, 40)
    draw_button(win, back_btn, "Back to Lobby")
    return back_btn, match_buttons

def draw_history_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Match History", (WIDTH // 2, 50), GOLD_TEXT, center=True)
    draw_text(win, f"Moves: {history_index}/{len(history_moves)}", (WIDTH // 2, 100), LIGHT_TEXT, center=True)
    draw_text(win, "Use LEFT/RIGHT arrows to navigate", (WIDTH // 2, 140), color=LIGHT_TEXT, font=SMALL_FONT, center=True)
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
    global my_turn, player_color, history_mode, history_moves, history_index, ui_mode, auth_message, menu_message, end_game_message, player_stats, legal_moves_for_selected, premove, match_history_list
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
            elif "DRAW_OFFERED" in message:
                end_game_message = "Opponent offered a draw. Accept?"
                ui_mode = "draw_offer"
            elif "DRAW_OFFERED_SENT" in message:
                end_game_message = "Draw offer sent. Waiting for response..."
            elif "GAME_OVER" in message:
                end_game_message = message.split(":", 1)[1]
                ui_mode = "end"
            elif "LEGAL_MOVES" in message:
                payload = message.split(":", 1)[1]
                if not payload:
                    legal_moves_for_selected = []
                else:
                    legal_moves_for_selected = [tuple(map(int, m.split(','))) for m in payload.split('|')]
            elif "HISTORY_LIST:" in message:
                payload = message.split(":", 1)[1]
                match_history_list = []
                if payload:
                    for item in payload.split("|"):
                        opponent, result, timestamp = item.split(",")
                        match_history_list.append({"opponent": opponent, "result": result, "timestamp": timestamp})
                ui_mode = "history_list"
            elif "HISTORY_GAME:" in message:
                payload = message.split(":", 1)[1]
                history_moves = [m for m in payload.split("|") if m]
                history_index = 0  # Start from move 0 (initial position)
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
            
            # Check if this square is a legal move destination
            if ui_mode == "game" and selected_square and (board_row, board_col) in legal_moves_for_selected:
                color = LEGAL_MOVE_COLOR
            elif selected_square == (board_row, board_col):
                color = SELECTED_COLOR
            
            pygame.draw.rect(win, color, (display_col * SQUARE_SIZE, display_row * SQUARE_SIZE, SQUARE_SIZE, SQUARE_SIZE))
            
            # Highlight premove (only in live game, not history)
            if ui_mode == "game" and premove and ((board_row, board_col) == premove[0] or (board_row, board_col) == premove[1]):
                s = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
                s.fill(PREMOVE_COLOR)
                win.blit(s, (display_col * SQUARE_SIZE, display_row * SQUARE_SIZE))

            if (board_row, board_col) in board_state:
                piece = board_state[(board_row, board_col)]
                text_color = (255, 255, 255) if piece.isupper() else (0, 0, 0)
                text = PIECE_FONT.render(piece.upper(), True, text_color)
                win.blit(text, (display_col * SQUARE_SIZE + (SQUARE_SIZE - text.get_width()) // 2, display_row * SQUARE_SIZE + (SQUARE_SIZE - text.get_height()) // 2))
    return None

def draw_game_panel(win):
    # Draw side panel background
    pygame.draw.rect(win, PANEL_COLOR, (BOARD_SIZE, 0, PANEL_WIDTH, HEIGHT))
    pygame.draw.line(win, GOLD_TEXT, (BOARD_SIZE, 0), (BOARD_SIZE, HEIGHT), 3)
    
    # Draw game info
    panel_center = BOARD_SIZE + PANEL_WIDTH // 2
    draw_text(win, "Game Info", (panel_center, 20), GOLD_TEXT, center=True, font=UI_FONT)
    
    y_offset = 70
    color_text = f"You: {player_color}"
    draw_text(win, color_text, (BOARD_SIZE + 15, y_offset), LIGHT_TEXT, font=SMALL_FONT)
    y_offset += 40
    
    turn_text = f"Turn: {'Your Turn' if my_turn else 'Waiting...'}"
    turn_color = (100, 255, 100) if my_turn else (255, 100, 100)
    draw_text(win, turn_text, (BOARD_SIZE + 15, y_offset), turn_color, font=SMALL_FONT)
    y_offset += 70
    
    draw_text(win, "Controls", (panel_center, y_offset), GOLD_TEXT, center=True, font=UI_FONT)
    y_offset += 40
    
    controls_text = [
        "Click: Select",
        "Click: Move",
        "ESC: Clear"
    ]
    for control in controls_text:
        draw_text(win, control, (BOARD_SIZE + 15, y_offset), LIGHT_TEXT, font=SMALL_FONT)
        y_offset += 35
    
    # Action buttons
    resign_btn = pygame.Rect(BOARD_SIZE + 15, HEIGHT - 110, (PANEL_WIDTH - 30) // 2 - 5, 40)
    draw_btn = pygame.Rect(BOARD_SIZE + 15 + (PANEL_WIDTH - 30) // 2 + 5, HEIGHT - 110, (PANEL_WIDTH - 30) // 2 - 5, 40)
    
    draw_button(win, resign_btn, "Resign")
    draw_button(win, draw_btn, "Offer Draw")
    
    return resign_btn, draw_btn

def get_square_under_mouse(pos):
    x, y = pos
    row = y // SQUARE_SIZE
    col = x // SQUARE_SIZE
    return to_board_coords(row, col)

def draw_draw_offer_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Draw Offer", (WIDTH // 2, 150), GOLD_TEXT, center=True)
    draw_text(win, "Opponent offered a draw", (WIDTH // 2, 220), LIGHT_TEXT, center=True)
    accept_btn = pygame.Rect(150, 300, 140, 40)
    decline_btn = pygame.Rect(410, 300, 140, 40)
    draw_button(win, accept_btn, "Accept")
    draw_button(win, decline_btn, "Decline")
    return accept_btn, decline_btn

def main():
    global selected_square, history_index, history_mode, auth_username, auth_password, auth_field, ui_mode, room_code, room_action, menu_message, legal_moves_for_selected, premove, history_moves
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
                        send_secure(client, "HISTORY_LIST_REQUEST")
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
            elif ui_mode == "history_list":
                back_btn, match_buttons = draw_history_list_ui(win)
                if event.type == pygame.MOUSEBUTTONDOWN:
                    if back_btn.collidepoint(event.pos):
                        ui_mode = "menu"
                        match_history_list = []
                    else:
                        for rect, timestamp in match_buttons:
                            if rect.collidepoint(event.pos):
                                send_secure(client, f"HISTORY_GAME_REQUEST:{timestamp}")
                                break
            elif ui_mode == "history_board":
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_LEFT and history_index > 0:
                        history_index -= 1
                        load_history_position(history_index)
                    elif event.key == pygame.K_RIGHT and history_index < len(history_moves):
                        history_index += 1
                        load_history_position(history_index)
                    elif event.key == pygame.K_ESCAPE:
                        ui_mode = "menu"
                        history_moves = []
                        history_index = 0
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    prev_btn = pygame.Rect(BOARD_SIZE + 15, HEIGHT - 100, PANEL_WIDTH - 30, 35)
                    next_btn = pygame.Rect(BOARD_SIZE + 15, HEIGHT - 55, PANEL_WIDTH - 30, 35)
                    if prev_btn.collidepoint(event.pos) and history_index > 0:
                        history_index -= 1
                        load_history_position(history_index)
                    elif next_btn.collidepoint(event.pos) and history_index < len(history_moves):
                        history_index += 1
                        load_history_position(history_index)
            elif ui_mode == "draw_offer":
                if event.type == pygame.MOUSEBUTTONDOWN:
                    accept_btn, decline_btn = draw_draw_offer_ui(win)
                    if accept_btn.collidepoint(event.pos):
                        send_secure(client, "ACCEPT_DRAW")
                    elif decline_btn.collidepoint(event.pos):
                        send_secure(client, "DECLINE_DRAW")

            elif ui_mode == "game":
                if event.type == pygame.MOUSEBUTTONDOWN:
                    # Always get button positions
                    resign_btn, draw_btn = draw_game_panel(win)
                    
                    # Check if clicking on buttons first (always clickable)
                    if resign_btn.collidepoint(event.pos):
                        send_secure(client, "RESIGN")
                        continue
                    elif draw_btn.collidepoint(event.pos):
                        send_secure(client, "OFFER_DRAW")
                        continue
                    
                    # Only process board clicks if clicking on board area
                    if event.pos[0] < BOARD_SIZE:
                        row, col = get_square_under_mouse(event.pos)
                        
                        if selected_square is None:
                            # Selecting a piece
                            if (row, col) in board_state:
                                selected_square = (row, col)
                                legal_moves_for_selected = []  # Clear previous moves
                                if my_turn:  # Only request legal moves if it's our turn
                                    send_secure(client, f"GET_LEGAL_MOVES:{row},{col}")
                        else:
                            # Making a move or clicking another piece
                            if (row, col) == selected_square:
                                # Deselect if clicking same square
                                selected_square = None
                                legal_moves_for_selected = []
                            elif (row, col) in legal_moves_for_selected and my_turn:
                                # Valid move to a legal square
                                move = f"{selected_square[0]},{selected_square[1]}->{row},{col}"
                                send_secure(client, f"MOVE:{move}")
                                selected_square = None
                                legal_moves_for_selected = []
                            elif (row, col) in board_state:
                                # Clicking another piece - select it instead
                                selected_square = (row, col)
                                legal_moves_for_selected = []
                                if my_turn:
                                    send_secure(client, f"GET_LEGAL_MOVES:{row},{col}")
                            else:
                                # Clicking empty square when not a legal move and not our turn (premove)
                                if not my_turn and (row, col) != selected_square:
                                    premove = (selected_square, (row, col))
                                    selected_square = None
                                    legal_moves_for_selected = []
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        selected_square = None
                        legal_moves_for_selected = []
                        premove = None

        win.fill(NAVY_BLUE)
        if ui_mode == "auth": 
            draw_auth_ui(win)
        elif ui_mode == "menu": 
            draw_menu_ui(win)
        elif ui_mode == "room": 
            draw_room_ui(win)
        elif ui_mode == "waiting": 
            draw_waiting_ui(win)
        elif ui_mode == "draw_offer":
            draw_draw_offer_ui(win)
        elif ui_mode == "end": 
            draw_end_game_ui(win)
        elif ui_mode == "history_list": 
            draw_history_list_ui(win)
        elif ui_mode == "history_board":
            draw_board(win)
            # Draw history controls on side panel
            pygame.draw.rect(win, PANEL_COLOR, (BOARD_SIZE, 0, PANEL_WIDTH, HEIGHT))
            pygame.draw.line(win, GOLD_TEXT, (BOARD_SIZE, 0), (BOARD_SIZE, HEIGHT), 3)
            
            panel_center = BOARD_SIZE + PANEL_WIDTH // 2
            draw_text(win, "Match Replay", (panel_center, 20), GOLD_TEXT, center=True, font=UI_FONT)
            draw_text(win, f"Move: {history_index}/{len(history_moves)}", (BOARD_SIZE + 15, 80), LIGHT_TEXT, font=SMALL_FONT)
            draw_text(win, "LEFT/RIGHT: Navigate", (BOARD_SIZE + 15, 120), LIGHT_TEXT, font=SMALL_FONT)
            draw_text(win, "ESC: Back to Menu", (BOARD_SIZE + 15, 150), LIGHT_TEXT, font=SMALL_FONT)
            
            # Navigation buttons
            prev_btn = pygame.Rect(BOARD_SIZE + 15, HEIGHT - 100, PANEL_WIDTH - 30, 35)
            next_btn = pygame.Rect(BOARD_SIZE + 15, HEIGHT - 55, PANEL_WIDTH - 30, 35)
            draw_button(win, prev_btn, "◀ Previous")
            draw_button(win, next_btn, "Next ▶")
        elif ui_mode == "game": 
            draw_board(win)
            draw_game_panel(win)
        pygame.display.flip()
        clock.tick(60)

if __name__ == "__main__":
    main()