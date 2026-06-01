__author__ = 'lahav pelts'


# python client.py
 
import socket
import pygame
import threading
import sys
import base64
import os
import hashlib
 
# ── Window / board constants ──────────────────────────────────────────────────
WIDTH, HEIGHT   = 900, 600
BOARD_SIZE      = 600
PANEL_WIDTH     = WIDTH - BOARD_SIZE
ROWS, COLS      = 8, 8
SQUARE_SIZE     = BOARD_SIZE // COLS
 
# Colors
WHITE_COLOR          = (240, 217, 181)
BROWN_COLOR          = (181, 136,  99)
SELECTED_COLOR       = (130, 151, 105)
LEGAL_MOVE_COLOR     = (100, 200, 100)   # FIX: was LEGAL_MOVE_HINT_COLOR (undefined reference in draw_board)
NAVY_BLUE            = (  0,   0,  40)
LIGHT_TEXT           = (220, 220, 255)
GOLD_TEXT            = (255, 215,   0)
PREMOVE_COLOR        = (255, 165,   0, 100)
PANEL_COLOR          = ( 20,  20,  50)
 
# ── Network setup ─────────────────────────────────────────────────────────────
SERVER_PORT = 5555
 
# Ask for the server IP at startup.
# Press Enter with no input to use localhost (same-machine testing).
_ip_input = input("Enter server IP (or press Enter for localhost): ").strip()
SERVER_HOST = _ip_input if _ip_input else '127.0.0.1'
 
client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
try:
    client.connect((SERVER_HOST, SERVER_PORT))
    print(f"[CLIENT] Connected to {SERVER_HOST}:{SERVER_PORT}")
except ConnectionRefusedError:
    print(f"[CLIENT] Connection failed. Is the server running at {SERVER_HOST}:{SERVER_PORT}?")
    sys.exit()
 
# Flag set by listen_to_server when the socket dies mid-game;
# the main loop checks this to trigger a reconnect.
needs_reconnect = False
 
# ── Game state ────────────────────────────────────────────────────────────────
selected_square          = None
my_turn                  = False
player_color             = None
history_moves: list[str] = []
history_index            = 0
premove                  = None
legal_moves_for_selected: list[tuple] = []
match_history_list: list[dict] = []
 
ui_mode       = "auth"
auth_username = ""
auth_password = ""
auth_message  = ""
auth_field    = "username"
room_code     = ""
room_action   = None
menu_message  = ""
end_game_message = ""
player_stats  = {"wins": 0, "losses": 0, "draws": 0}
 
# ── Encryption helpers ────────────────────────────────────────────────────────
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
 
 
def send_secure(sock: socket.socket, message: str) -> None:
    salt = os.urandom(16)
    nonce = os.urandom(8)
    key = _derive_key(salt)
    ciphertext = _xor_stream(message.encode("utf-8"), key, nonce)
    payload = (
        f"{base64.b64encode(salt).decode()}."
        f"{base64.b64encode(nonce).decode()}."
        f"{base64.b64encode(ciphertext).decode()}\n"
    )
    sock.sendall(payload.encode("utf-8"))
 
 
def recv_secure(sock: socket.socket) -> str | None:
    data = b""
    while b"\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            return None
        data += chunk
    line, _, _ = data.partition(b"\n")
    salt_b64, nonce_b64, ct_b64 = line.decode("utf-8").split(".", 2)
    salt       = base64.b64decode(salt_b64)
    nonce      = base64.b64decode(nonce_b64)
    ciphertext = base64.b64decode(ct_b64)
    key = _derive_key(salt)
    return _xor_stream(ciphertext, key, nonce).decode("utf-8")
 
 
# ── Fonts ─────────────────────────────────────────────────────────────────────
pygame.font.init()
PIECE_FONT = pygame.font.SysFont("Arial", 40, bold=True)
UI_FONT    = pygame.font.SysFont("Arial", 28, bold=True)
SMALL_FONT = pygame.font.SysFont("Arial", 18)
 
 
# ── Shared drawing helpers ────────────────────────────────────────────────────
def draw_text(win, text, pos, color=LIGHT_TEXT, font=None, center=False):
    if font is None:
        font = UI_FONT
    surf = font.render(text, True, color)
    x, y = pos
    if center:
        x -= surf.get_width() // 2
    win.blit(surf, (x, y))
 
 
def draw_button(win, rect, text):
    pygame.draw.rect(win, (70, 70, 90), rect, border_radius=8)
    draw_text(win, text, (rect.centerx, rect.y + 5), font=UI_FONT, center=True)
 
 
def draw_input_box(win, rect, text, active):
    color = (90, 90, 110) if active else (50, 50, 70)
    pygame.draw.rect(win, color, rect, border_radius=8)
    draw_text(win, text, (rect.x + 10, rect.y + 5), font=UI_FONT)
 
 
# ── Screen draw functions ─────────────────────────────────────────────────────
def draw_auth_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "PacketChess", (WIDTH // 2, 50), GOLD_TEXT, center=True)
    user_rect  = pygame.Rect(150, 150, 300, 40)
    pass_rect  = pygame.Rect(150, 210, 300, 40)
    login_btn  = pygame.Rect(150, 280, 140, 40)
    signup_btn = pygame.Rect(310, 280, 140, 40)
    draw_input_box(win, user_rect, f"User: {auth_username}", auth_field == "username")
    draw_input_box(win, pass_rect, f"Pass: {'*' * len(auth_password)}", auth_field == "password")
    draw_button(win, login_btn,  "Login")
    draw_button(win, signup_btn, "Sign Up")
    if auth_message:
        draw_text(win, auth_message, (WIDTH // 2, 340), (255, 100, 100), center=True)
    return login_btn, signup_btn, user_rect, pass_rect
 
 
def draw_menu_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Lobby", (WIDTH // 2, 50), GOLD_TEXT, center=True)
    stats = f"W: {player_stats['wins']} | L: {player_stats['losses']} | D: {player_stats['draws']}"
    draw_text(win, stats, (WIDTH // 2, 100), LIGHT_TEXT, font=SMALL_FONT, center=True)
    # Show last match result if we just came back from a game
    if end_game_message:
        draw_text(win, end_game_message, (WIDTH // 2, 130), (180, 255, 180), font=SMALL_FONT, center=True)
    queue_btn  = pygame.Rect(200, 160, 200, 40)
    create_btn = pygame.Rect(200, 220, 200, 40)
    join_btn   = pygame.Rect(200, 280, 200, 40)
    hist_btn   = pygame.Rect(200, 340, 200, 40)
    draw_button(win, queue_btn,  "Join Queue")
    draw_button(win, create_btn, "Create Room")
    draw_button(win, join_btn,   "Join Room")
    draw_button(win, hist_btn,   "History")
    if menu_message:
        draw_text(win, menu_message, (WIDTH // 2, 400), (255, 100, 100), center=True)
    return queue_btn, create_btn, join_btn, hist_btn
 
 
def draw_room_ui(win):
    win.fill(NAVY_BLUE)
    action_text = "Create Room" if room_action == "create" else "Join Room"
    draw_text(win, action_text, (WIDTH // 2, 100), GOLD_TEXT, center=True)
    code_rect  = pygame.Rect(150, 200, 300, 40)
    submit_btn = pygame.Rect(150, 270, 140, 40)
    back_btn   = pygame.Rect(310, 270, 140, 40)
    draw_input_box(win, code_rect, f"Code: {room_code}", True)
    draw_button(win, submit_btn, "Submit")
    draw_button(win, back_btn,   "Back")
    return submit_btn, back_btn, code_rect
 
 
def draw_waiting_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Waiting for opponent...", (WIDTH // 2, 250), LIGHT_TEXT, center=True)
 
 
def draw_end_game_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Game Over",       (WIDTH // 2, 150), GOLD_TEXT,  center=True)
    draw_text(win, end_game_message,  (WIDTH // 2, 220), LIGHT_TEXT, center=True)
    back_btn = pygame.Rect(200, 300, 200, 40)
    draw_button(win, back_btn, "Back to Lobby")
    return back_btn
 
 
def draw_history_list_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Match History", (WIDTH // 2, 30), GOLD_TEXT, center=True)
    y_offset = 80
    match_buttons = []
    for match in match_history_list:
        if y_offset > HEIGHT - 100:
            break
        match_text = f"{match['result'].upper()} vs {match['opponent']} - {match['timestamp'][:10]}"
        rect = pygame.Rect(50, y_offset, 500, 35)
        draw_button(win, rect, "")
        draw_text(win, match_text, (60, y_offset + 5), font=SMALL_FONT)
        match_buttons.append((rect, match["timestamp"]))
        y_offset += 45
    back_btn = pygame.Rect(200, HEIGHT - 60, 200, 40)
    draw_button(win, back_btn, "Back to Lobby")
    return back_btn, match_buttons
 
 
def draw_draw_offer_ui(win):
    win.fill(NAVY_BLUE)
    draw_text(win, "Draw Offer",              (WIDTH // 2, 150), GOLD_TEXT,  center=True)
    draw_text(win, "Opponent offered a draw", (WIDTH // 2, 220), LIGHT_TEXT, center=True)
    accept_btn  = pygame.Rect(150, 300, 140, 40)
    decline_btn = pygame.Rect(410, 300, 140, 40)
    draw_button(win, accept_btn,  "Accept")
    draw_button(win, decline_btn, "Decline")
    return accept_btn, decline_btn
 
 
def draw_game_panel(win):
    """Draw the right-side info panel. Returns (resign_btn, draw_btn)."""
    pygame.draw.rect(win, PANEL_COLOR, (BOARD_SIZE, 0, PANEL_WIDTH, HEIGHT))
    pygame.draw.line(win, GOLD_TEXT, (BOARD_SIZE, 0), (BOARD_SIZE, HEIGHT), 3)
 
    panel_center = BOARD_SIZE + PANEL_WIDTH // 2
    draw_text(win, "Game Info", (panel_center, 20), GOLD_TEXT, center=True)
 
    y = 70
    draw_text(win, f"You: {player_color}", (BOARD_SIZE + 15, y), LIGHT_TEXT, font=SMALL_FONT)
    y += 40
    turn_text  = "Your Turn" if my_turn else "Waiting..."
    turn_color = (100, 255, 100) if my_turn else (255, 100, 100)
    draw_text(win, f"Turn: {turn_text}", (BOARD_SIZE + 15, y), turn_color, font=SMALL_FONT)
    y += 70
 
    draw_text(win, "Controls", (panel_center, y), GOLD_TEXT, center=True)
    y += 40
    for line in ("Click: Select piece", "Click: Move piece", "ESC: Clear selection"):
        draw_text(win, line, (BOARD_SIZE + 15, y), LIGHT_TEXT, font=SMALL_FONT)
        y += 30
 
    half = (PANEL_WIDTH - 30) // 2
    resign_btn = pygame.Rect(BOARD_SIZE + 15,          HEIGHT - 110, half - 5, 40)
    draw_btn   = pygame.Rect(BOARD_SIZE + 15 + half + 5, HEIGHT - 110, half - 5, 40)
    draw_button(win, resign_btn, "Resign")
    draw_button(win, draw_btn,   "Offer Draw")
    return resign_btn, draw_btn
 
 
# ── Board helpers ─────────────────────────────────────────────────────────────
def setup_board() -> dict:
    state = {}
    back_row = ["R", "N", "B", "Q", "K", "B", "N", "R"]
    for c in range(8):
        state[(0, c)] = back_row[c].lower()  # black pieces
        state[(1, c)] = "p"                   # black pawns
        state[(6, c)] = "P"                   # white pawns
        state[(7, c)] = back_row[c]           # white pieces
    return state
 
 
board_state = setup_board()
 
 
def reset_board():
    global board_state
    board_state = setup_board()
 
 
def is_flipped() -> bool:
    return player_color == "BLACK"
 
 
def to_board_coords(display_row: int, display_col: int) -> tuple[int, int]:
    if is_flipped():
        return 7 - display_row, 7 - display_col
    return display_row, display_col
 
 
def apply_move(move: str) -> None:
    start_str, end_str = move.split("->")
    start = tuple(map(int, start_str.split(",")))
    end   = tuple(map(int, end_str.split(",")))
    if start in board_state:
        board_state[end] = board_state.pop(start)
 
 
def load_history_position(index: int) -> None:
    reset_board()
    for move in history_moves[:index]:
        apply_move(move)
 
 
def get_square_under_mouse(pos: tuple) -> tuple[int, int]:
    x, y = pos
    row = y // SQUARE_SIZE
    col = x // SQUARE_SIZE
    return to_board_coords(row, col)
 
 
# ── Board renderer ────────────────────────────────────────────────────────────
def draw_board(win) -> None:
    for display_row in range(ROWS):
        for display_col in range(COLS):
            board_row, board_col = to_board_coords(display_row, display_col)
            base_color = WHITE_COLOR if (display_row + display_col) % 2 == 0 else BROWN_COLOR
 
            # Determine square color
            if ui_mode == "game" and selected_square == (board_row, board_col):
                color = SELECTED_COLOR
            elif ui_mode == "game" and (board_row, board_col) in legal_moves_for_selected:
                color = LEGAL_MOVE_COLOR  # FIX: was undefined LEGAL_MOVE_HINT_COLOR
            else:
                color = base_color
 
            pygame.draw.rect(win, color,
                             (display_col * SQUARE_SIZE, display_row * SQUARE_SIZE,
                              SQUARE_SIZE, SQUARE_SIZE))
 
            # Premove highlight (semi-transparent orange)
            if ui_mode == "game" and premove and (
                (board_row, board_col) == premove[0] or
                (board_row, board_col) == premove[1]
            ):
                surf = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
                surf.fill(PREMOVE_COLOR)
                win.blit(surf, (display_col * SQUARE_SIZE, display_row * SQUARE_SIZE))
 
            # Draw piece letter
            if (board_row, board_col) in board_state:
                piece = board_state[(board_row, board_col)]
                text_color = (255, 255, 255) if piece.isupper() else (0, 0, 0)
                text_surf = PIECE_FONT.render(piece.upper(), True, text_color)
                win.blit(text_surf, (
                    display_col * SQUARE_SIZE + (SQUARE_SIZE - text_surf.get_width())  // 2,
                    display_row * SQUARE_SIZE + (SQUARE_SIZE - text_surf.get_height()) // 2,
                ))
 
 
# ── History board panel ───────────────────────────────────────────────────────
def draw_history_board_ui(win):
    draw_board(win)
    pygame.draw.rect(win, PANEL_COLOR, (BOARD_SIZE, 0, PANEL_WIDTH, HEIGHT))
    pygame.draw.line(win, GOLD_TEXT, (BOARD_SIZE, 0), (BOARD_SIZE, HEIGHT), 3)
 
    panel_center = BOARD_SIZE + PANEL_WIDTH // 2
    draw_text(win, "Match Replay",    (panel_center, 20), GOLD_TEXT, center=True)
    draw_text(win, f"Move: {history_index}/{len(history_moves)}",
              (BOARD_SIZE + 15, 80),  LIGHT_TEXT, font=SMALL_FONT)
    draw_text(win, "LEFT/RIGHT: Navigate", (BOARD_SIZE + 15, 120), LIGHT_TEXT, font=SMALL_FONT)
    draw_text(win, "ESC: Back to Menu",    (BOARD_SIZE + 15, 150), LIGHT_TEXT, font=SMALL_FONT)
 
    prev_btn = pygame.Rect(BOARD_SIZE + 15, HEIGHT - 100, PANEL_WIDTH - 30, 35)
    next_btn = pygame.Rect(BOARD_SIZE + 15, HEIGHT - 55,  PANEL_WIDTH - 30, 35)
    draw_button(win, prev_btn, "◀ Previous")
    draw_button(win, next_btn, "Next ▶")
    return prev_btn, next_btn
 
 
# ── Reconnect helper ──────────────────────────────────────────────────────────
def reconnect() -> bool:
    """
    Close the old socket, open a fresh one, and restart the listener thread.
    Returns True on success, False if the server is unreachable.
    Called from the main thread when returning to lobby after a game ends.
    """
    global client, needs_reconnect
    try:
        client.close()
    except OSError:
        pass
    new_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        new_sock.connect((SERVER_HOST, SERVER_PORT))
    except ConnectionRefusedError:
        print("[CLIENT] Reconnect failed. Is the server running?")
        return False
    client = new_sock
    needs_reconnect = False
    threading.Thread(target=listen_to_server, daemon=True).start()
    return True
 
 
# ── Server listener (background thread) ──────────────────────────────────────
def listen_to_server():
    global my_turn, player_color, history_moves, history_index, ui_mode
    global auth_message, menu_message, end_game_message, player_stats
    global legal_moves_for_selected, premove, match_history_list, needs_reconnect
 
    while True:
        try:
            message = recv_secure(client)
            if not message:
                # Server closed the socket (normal after game_session ends)
                needs_reconnect = True
                break
 
            if message.startswith("START_GAME:"):
                player_color = message.split(":")[1]
                my_turn      = (player_color == "WHITE")
                reset_board()
                ui_mode = "game"
 
            elif message in ("WAITING_FOR_OPPONENT", "WAITING_FOR_ROOM"):
                ui_mode = "waiting"
 
            elif message.startswith("AUTH_OK:"):
                auth_message = ""
                ui_mode = "menu"
                try:
                    parts = message.split(":")[1].split(",")
                    player_stats["wins"], player_stats["losses"], player_stats["draws"] = map(int, parts)
                except (IndexError, ValueError):
                    pass
 
            elif message == "AUTH_FAIL":
                auth_message = "Login failed. Check credentials."
 
            elif message == "ROOM_EXISTS":
                menu_message = "Room code already taken."
                ui_mode = "menu"
 
            elif message == "ROOM_NOT_FOUND":
                menu_message = "Room not found."
                ui_mode = "menu"
 
            elif message.startswith("OPPONENT_MOVE:"):
                move = message.split(":", 1)[1]
                apply_move(move)
                my_turn = True
                legal_moves_for_selected = []
                # Execute stored premove
                if premove:
                    start_sq, end_sq = premove
                    send_secure(client,
                                f"MOVE:{start_sq[0]},{start_sq[1]}->{end_sq[0]},{end_sq[1]}")
                    premove = None
 
            elif message.startswith("MOVE_VALID:"):
                move = message.split(":", 1)[1]
                apply_move(move)
                my_turn = False
 
            elif message == "MOVE_INVALID":
                pass  # Could show a flash indicator here
 
            elif message == "DRAW_OFFERED":
                ui_mode = "draw_offer"
 
            elif message == "DRAW_OFFERED_SENT":
                end_game_message = "Draw offer sent. Waiting for response..."
 
            elif message == "DRAW_DECLINED":
                # FIX: was not handled — return to game from draw_offer_sent state
                end_game_message = ""
                ui_mode = "game"
 
            elif message.startswith("GAME_OVER:"):
                end_game_message = message.split(":", 1)[1]
                ui_mode = "end"
 
            elif message.startswith("LEGAL_MOVES:"):
                payload = message.split(":", 1)[1]
                if not payload:
                    legal_moves_for_selected = []
                else:
                    legal_moves_for_selected = [
                        tuple(map(int, m.split(","))) for m in payload.split("|")
                    ]
 
            elif message.startswith("HISTORY_LIST:"):
                payload = message.split(":", 1)[1]
                match_history_list = []
                if payload:
                    for item in payload.split("|"):
                        opponent, result, timestamp = item.split(",")
                        match_history_list.append(
                            {"opponent": opponent, "result": result, "timestamp": timestamp}
                        )
                ui_mode = "history_list"
 
            elif message.startswith("HISTORY_GAME:"):
                payload = message.split(":", 1)[1]
                history_moves = [m for m in payload.split("|") if m]
                history_index = 0
                load_history_position(history_index)
                ui_mode = "history_board"
 
        except (ConnectionError, ValueError, OSError):
            print("[CLIENT] Disconnected from server.")
            needs_reconnect = True
            break
 
 
threading.Thread(target=listen_to_server, daemon=True).start()
 
 
# ── Main loop ─────────────────────────────────────────────────────────────────
def main():
    global selected_square, history_index, auth_username, auth_password, auth_field
    global ui_mode, room_code, room_action, menu_message, end_game_message, legal_moves_for_selected, premove
    global history_moves, match_history_list, needs_reconnect
 
    pygame.init()
    win   = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("PacketChess")
    clock = pygame.time.Clock()
 
    while True:
        # ── Event handling ────────────────────────────────────────────────────
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
 
            # Auth screen
            if ui_mode == "auth":
                if event.type == pygame.MOUSEBUTTONDOWN:
                    # Determine rects without redrawing
                    user_rect  = pygame.Rect(150, 150, 300, 40)
                    pass_rect  = pygame.Rect(150, 210, 300, 40)
                    login_btn  = pygame.Rect(150, 280, 140, 40)
                    signup_btn = pygame.Rect(310, 280, 140, 40)
                    if user_rect.collidepoint(event.pos):
                        auth_field = "username"
                    elif pass_rect.collidepoint(event.pos):
                        auth_field = "password"
                    elif login_btn.collidepoint(event.pos):
                        send_secure(client, f"AUTH:{auth_username}:{auth_password}")
                    elif signup_btn.collidepoint(event.pos):
                        send_secure(client, f"SIGNUP:{auth_username}:{auth_password}")
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_BACKSPACE:
                        if auth_field == "username":
                            auth_username = auth_username[:-1]
                        else:
                            auth_password = auth_password[:-1]
                    elif event.key == pygame.K_TAB:
                        auth_field = "password" if auth_field == "username" else "username"
                    elif event.key == pygame.K_RETURN:
                        send_secure(client, f"AUTH:{auth_username}:{auth_password}")
                    else:
                        if auth_field == "username":
                            auth_username += event.unicode
                        else:
                            auth_password += event.unicode
 
            # Lobby / menu
            elif ui_mode == "menu":
                if event.type == pygame.MOUSEBUTTONDOWN:
                    queue_btn  = pygame.Rect(200, 160, 200, 40)
                    create_btn = pygame.Rect(200, 220, 200, 40)
                    join_btn   = pygame.Rect(200, 280, 200, 40)
                    hist_btn   = pygame.Rect(200, 340, 200, 40)
                    if queue_btn.collidepoint(event.pos):
                        menu_message = ""
                        end_game_message = ""
                        send_secure(client, "QUEUE")
                    elif create_btn.collidepoint(event.pos):
                        end_game_message = ""
                        ui_mode, room_action, room_code, menu_message = "room", "create", "", ""
                    elif join_btn.collidepoint(event.pos):
                        end_game_message = ""
                        ui_mode, room_action, room_code, menu_message = "room", "join", "", ""
                    elif hist_btn.collidepoint(event.pos):
                        send_secure(client, "HISTORY_LIST_REQUEST")
 
            # Private room code entry
            elif ui_mode == "room":
                if event.type == pygame.MOUSEBUTTONDOWN:
                    submit_btn = pygame.Rect(150, 270, 140, 40)
                    back_btn   = pygame.Rect(310, 270, 140, 40)
                    if submit_btn.collidepoint(event.pos):
                        cmd = "CREATE_ROOM" if room_action == "create" else "JOIN_ROOM"
                        send_secure(client, f"{cmd}:{room_code}")
                    elif back_btn.collidepoint(event.pos):
                        ui_mode = "menu"
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_BACKSPACE:
                        room_code = room_code[:-1]
                    elif event.key == pygame.K_RETURN:
                        cmd = "CREATE_ROOM" if room_action == "create" else "JOIN_ROOM"
                        send_secure(client, f"{cmd}:{room_code}")
                    else:
                        room_code += event.unicode
 
            # Game over screen
            elif ui_mode == "end":
                if event.type == pygame.MOUSEBUTTONDOWN:
                    back_btn = pygame.Rect(200, 300, 200, 40)
                    if back_btn.collidepoint(event.pos):
                        # The server closed the socket after the game ended.
                        # Reconnect with a fresh socket, re-authenticate silently,
                        # then land in the menu with updated stats.
                        if reconnect():
                            # Re-authenticate using the stored credentials so the
                            # server knows who we are and can serve updated stats.
                            send_secure(client, f"AUTH:{auth_username}:{auth_password}")
                            # ui_mode will flip to "menu" once AUTH_OK arrives
                        else:
                            menu_message = "Could not reconnect to server."
                            ui_mode = "menu"
 
            # Match history list
            elif ui_mode == "history_list":
                if event.type == pygame.MOUSEBUTTONDOWN:
                    back_btn = pygame.Rect(200, HEIGHT - 60, 200, 40)
                    if back_btn.collidepoint(event.pos):
                        ui_mode = "menu"
                        match_history_list = []
                    else:
                        y_offset = 80
                        for match in match_history_list:
                            if y_offset > HEIGHT - 100:
                                break
                            rect = pygame.Rect(50, y_offset, 500, 35)
                            if rect.collidepoint(event.pos):
                                send_secure(client, f"HISTORY_GAME_REQUEST:{match['timestamp']}")
                                break
                            y_offset += 45
 
            # History board replay
            elif ui_mode == "history_board":
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_LEFT and history_index > 0:
                        history_index -= 1
                        load_history_position(history_index)
                    elif event.key == pygame.K_RIGHT and history_index < len(history_moves):
                        history_index += 1
                        load_history_position(history_index)
                    elif event.key == pygame.K_ESCAPE:
                        ui_mode       = "menu"
                        history_moves = []
                        history_index = 0
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    prev_btn = pygame.Rect(BOARD_SIZE + 15, HEIGHT - 100, PANEL_WIDTH - 30, 35)
                    next_btn = pygame.Rect(BOARD_SIZE + 15, HEIGHT - 55,  PANEL_WIDTH - 30, 35)
                    if prev_btn.collidepoint(event.pos) and history_index > 0:
                        history_index -= 1
                        load_history_position(history_index)
                    elif next_btn.collidepoint(event.pos) and history_index < len(history_moves):
                        history_index += 1
                        load_history_position(history_index)
 
            # Draw offer dialog
            elif ui_mode == "draw_offer":
                if event.type == pygame.MOUSEBUTTONDOWN:
                    accept_btn  = pygame.Rect(150, 300, 140, 40)
                    decline_btn = pygame.Rect(410, 300, 140, 40)
                    if accept_btn.collidepoint(event.pos):
                        send_secure(client, "ACCEPT_DRAW")
                        ui_mode = "game"
                    elif decline_btn.collidepoint(event.pos):
                        send_secure(client, "DECLINE_DRAW")
                        ui_mode = "game"
 
            # Live game
            elif ui_mode == "game":
                if event.type == pygame.MOUSEBUTTONDOWN:
                    # FIX: compute button rects directly instead of calling draw_game_panel
                    half = (PANEL_WIDTH - 30) // 2
                    resign_btn = pygame.Rect(BOARD_SIZE + 15,           HEIGHT - 110, half - 5, 40)
                    offer_btn  = pygame.Rect(BOARD_SIZE + 15 + half + 5, HEIGHT - 110, half - 5, 40)
 
                    if resign_btn.collidepoint(event.pos):
                        send_secure(client, "RESIGN")
                    elif offer_btn.collidepoint(event.pos):
                        send_secure(client, "OFFER_DRAW")
                    elif event.pos[0] < BOARD_SIZE:
                        row, col = get_square_under_mouse(event.pos)
 
                        if selected_square is None:
                            if (row, col) in board_state:
                                selected_square = (row, col)
                                legal_moves_for_selected = []
                                if my_turn:
                                    send_secure(client, f"GET_LEGAL_MOVES:{row},{col}")
                        else:
                            if (row, col) == selected_square:
                                selected_square          = None
                                legal_moves_for_selected = []
                            elif my_turn and (row, col) in legal_moves_for_selected:
                                r1, c1 = selected_square
                                send_secure(client, f"MOVE:{r1},{c1}->{row},{col}")
                                selected_square          = None
                                legal_moves_for_selected = []
                            elif (row, col) in board_state:
                                # Re-select another piece
                                selected_square          = (row, col)
                                legal_moves_for_selected = []
                                if my_turn:
                                    send_secure(client, f"GET_LEGAL_MOVES:{row},{col}")
                            elif not my_turn:
                                # Store premove
                                premove         = (selected_square, (row, col))
                                selected_square = None
                                legal_moves_for_selected = []
 
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        selected_square          = None
                        legal_moves_for_selected = []
                        premove                  = None
 
        # ── Rendering (one draw per frame) ────────────────────────────────────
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
            draw_history_board_ui(win)
        elif ui_mode == "game":
            draw_board(win)
            draw_game_panel(win)
 
        pygame.display.flip()
        clock.tick(60)
 
 
if __name__ == "__main__":
    main()
 