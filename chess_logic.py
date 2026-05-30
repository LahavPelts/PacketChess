import chess

class ChessGame:
    def __init__(self):
        self.board = chess.Board()

    def validate_move(self, move):
        # Convert "r1,c1->r2,c2" to standard UCI format (e.g., "e2e4")
        try:
            start, end = move.split("->")
            r1, c1 = map(int, start.split(","))
            r2, c2 = map(int, end.split(","))
            
            # Map Pygame coords to chess coords (col 0-7 -> a-h, row 0-7 -> 8-1)
            cols = "abcdefgh"
            rows = "87654321"
            
            uci_move = f"{cols[c1]}{rows[r1]}{cols[c2]}{rows[r2]}"
            
            # Check for pawn promotion (default to queen for simplicity)
            if (self.board.piece_at(chess.parse_square(uci_move[:2])) and 
                self.board.piece_at(chess.parse_square(uci_move[:2])).piece_type == chess.PAWN and 
                r2 in (0, 7)):
                uci_move += "q"

            chess_move = chess.Move.from_uci(uci_move)
            if chess_move in self.board.legal_moves:
                self.board.push(chess_move)
                return True
            return False
        except Exception as e:
            print(f"Validation error: {e}")
            return False

    def get_legal_moves_for_square(self, from_square):
        legal_moves = []
        for move in self.board.legal_moves:
            if move.from_square == from_square:
                legal_moves.append(move.to_square)
        return legal_moves

    def is_game_over(self):
        return self.board.is_game_over()

    def is_checkmate(self):
        return self.board.is_checkmate()

    def get_result(self):
        return self.board.result()

    def get_fen(self):
        return self.board.fen()
