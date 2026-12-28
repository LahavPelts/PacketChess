__author__ = 'lahav pelts'

# The board the client draws: a dict from (row, col) to a piece letter. Uppercase is white.


def setup_board() -> dict:
    state = {}
    back_row = ["R", "N", "B", "Q", "K", "B", "N", "R"]
    for c in range(8):
        state[(0, c)] = back_row[c].lower()
        state[(1, c)] = "p"
        state[(6, c)] = "P"
        state[(7, c)] = back_row[c]
    return state


def apply_move(state: dict, move: str) -> None:
    """Play a move like "6,4->4,4". The server already checked it, so this only has to draw it right."""
    start, end = (tuple(map(int, square.split(","))) for square in move.split("->"))
    piece = state.pop(start, None)
    if piece is None:
        return
    (row, col), (end_row, end_col) = start, end

    if piece in "Kk" and abs(end_col - col) == 2:
        # Castling: the rook jumps to the other side of the king
        rook_from, rook_to = (7, end_col - 1) if end_col > col else (0, end_col + 1)
        state[(row, rook_to)] = state.pop((row, rook_from))
    elif piece in "Pp" and end_col != col and end not in state:
        # En passant: the captured pawn is beside the start square, not on the end square
        state.pop((row, end_col), None)
    elif piece in "Pp" and end_row in (0, 7):
        # The server always promotes to a queen
        piece = "Q" if piece == "P" else "q"

    state[end] = piece
