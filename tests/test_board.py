__author__ = 'lahav pelts'

import random

import chess
import pytest

from board import apply_move, setup_board
from chess_logic import ChessGame


def as_drawn(board: chess.Board) -> dict:
    """What the client should show for this position."""
    return {(7 - chess.square_rank(sq), chess.square_file(sq)): piece.symbol()
            for sq, piece in board.piece_map().items()}


def as_message(move: chess.Move) -> str:
    row = lambda sq: 7 - chess.square_rank(sq)
    col = chess.square_file
    return (f"{row(move.from_square)},{col(move.from_square)}->"
            f"{row(move.to_square)},{col(move.to_square)}")


@pytest.mark.parametrize("name, moves", [
    ("short castling", "e2e4 e7e5 g1f3 g8f6 f1c4 f8c5 e1g1 e8g8"),
    ("long castling", "d2d4 d7d5 b1c3 b8c6 c1f4 c8f5 d1d2 d8d7 e1c1 e8c8"),
    ("en passant", "e2e4 a7a6 e4e5 d7d5 e5d6"),
    ("promotion", "a2a4 b7b5 a4b5 a7a6 b5a6 b8c6 a6a7 a8b8 a7b8q"),
])
def test_special_moves_are_drawn_right(name, moves):
    game, state = ChessGame(), setup_board()
    for uci in moves.split():
        message = as_message(chess.Move.from_uci(uci))
        assert game.validate_move(message)
        apply_move(state, message)
    assert state == as_drawn(game.board), name


def test_client_and_server_agree_after_every_move_of_200_random_games():
    rng = random.Random(2230)
    seen = {"castling": 0, "en passant": 0, "promotion": 0}
    for _ in range(200):
        game, state = ChessGame(), setup_board()
        while not game.is_game_over() and len(game.board.move_stack) < 200:
            move = rng.choice([m for m in game.board.legal_moves if m.promotion in (None, chess.QUEEN)])
            seen["castling"] += game.board.is_castling(move)
            seen["en passant"] += game.board.is_en_passant(move)
            seen["promotion"] += move.promotion is not None
            message = as_message(move)
            assert game.validate_move(message)
            apply_move(state, message)
            assert state == as_drawn(game.board)
    assert all(seen.values()), seen  # the games really did contain all three
