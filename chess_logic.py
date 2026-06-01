__author__ = 'lahav pelts'

import chess

class ChessGame:
    def __init__(self):
        self.board = chess.Board()

    def validate_move(self, move: str) -> bool:
        """
        Validate and apply a move in 'r1,c1->r2,c2' format.
        Returns True if the move was legal and applied, False otherwise.
        """
        try:
            start, end = move.split("->")
            r1, c1 = map(int, start.split(","))
            r2, c2 = map(int, end.split(","))

            cols = "abcdefgh"
            rows = "87654321"
            uci_move = f"{cols[c1]}{rows[r1]}{cols[c2]}{rows[r2]}"

            # Auto-promote pawns to queen
            piece = self.board.piece_at(chess.parse_square(uci_move[:2]))
            if (piece and piece.piece_type == chess.PAWN and r2 in (0, 7)):
                uci_move += "q"

            chess_move = chess.Move.from_uci(uci_move)
            if chess_move in self.board.legal_moves:
                self.board.push(chess_move)
                return True
            return False
        except Exception as e:
            print(f"[CHESS] Validation error: {e}")
            return False

    def get_legal_moves_for_square(self, from_square: int) -> list[int]:
        """Return a list of destination square indices for all legal moves from from_square."""
        return [
            move.to_square
            for move in self.board.legal_moves
            if move.from_square == from_square
        ]

    def is_game_over(self) -> bool:
        return self.board.is_game_over()

    def is_checkmate(self) -> bool:
        return self.board.is_checkmate()

    def get_result(self) -> str:
        return self.board.result()

    def get_fen(self) -> str:
        return self.board.fen()