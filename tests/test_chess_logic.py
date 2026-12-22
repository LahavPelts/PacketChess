__author__ = 'lahav pelts'

import chess

from chess_logic import ChessGame


def test_legal_opening_move_is_accepted():
    game = ChessGame()
    assert game.validate_move("6,4->4,4")  # e2 -> e4
    assert game.board.piece_at(chess.E4).piece_type == chess.PAWN


def test_illegal_move_is_rejected():
    game = ChessGame()
    assert not game.validate_move("6,4->3,4")  # pawn can't jump three squares


def test_garbage_input_is_rejected():
    game = ChessGame()
    assert not game.validate_move("not a move")


def test_legal_moves_for_a_knight():
    game = ChessGame()
    targets = set(game.get_legal_moves_for_square(chess.G1))
    assert targets == {chess.F3, chess.H3}


def test_fools_mate_is_checkmate():
    game = ChessGame()
    for move in ["6,5->5,5", "1,4->3,4", "6,6->4,6", "0,3->4,7"]:  # f3 e5 g4 Qh4#
        assert game.validate_move(move)
    assert game.is_checkmate()
    assert game.get_result() == "0-1"
