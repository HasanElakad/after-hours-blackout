"""Depth-limited Minimax (the plain baseline from the Game Trees lecture).

The AI is MAX and the human is MIN. We build the game tree DEFAULT_DEPTH
moves deep by trying each move with board.drop() and taking it back with
board.undo():
  - Terminal node: AI win = +large, human win = -large, draw = 0.
  - Depth limit reached: use the heuristic in ai/evaluation.py.
  - MAX node: value = maximum of its children.
  - MIN node: value = minimum of its children.
The root plays the column whose child has the best value. There is NO
pruning here, so every node down to the depth limit is visited.
"""

import math

from .evaluation import evaluate
from ..game import Board, other_player

DEFAULT_DEPTH = 4

# A win is worth WIN_SCORE plus the depth still left, so a win found sooner
# scores higher (and a loss found later scores less badly). This makes the
# AI take a win now instead of "some time later", and fight to delay a loss.
WIN_SCORE = 1_000_000

# Centre-first order. Minimax visits every child anyway; using the same
# order as Alpha-Beta means both break ties the same way.
MOVE_ORDER = (3, 2, 4, 1, 5, 0, 6)


def ordered_moves(board: Board) -> list[int]:
    # Legal columns, centre first.
    return [col for col in MOVE_ORDER if board.is_valid_move(col)]


def search(board: Board, ai_player: int,
           depth: int = DEFAULT_DEPTH) -> tuple[int, float, int]:
    # Run Minimax from the root; return (best column, its value, nodes).
    # Raises ValueError if there is no legal move (the game is over).
    board = board.copy()            # never change the caller's board
    moves = ordered_moves(board)
    if not moves:
        raise ValueError("No legal moves: the board is full")
    depth = max(1, depth)
    stats = {"nodes": 1}
    best_col, best_value = moves[0], -math.inf
    for col in moves:
        board.drop(col, ai_player)
        value = minimax(board, depth - 1, False, ai_player, stats)
        board.undo()
        if value > best_value:      # strictly better: keep the first best
            best_col, best_value = col, value
    return best_col, best_value, stats["nodes"]


def minimax(board: Board, depth: int, maximizing: bool, ai_player: int,
            stats: dict[str, int]) -> float:
    # Value of the current node. maximizing=True means it is the AI's turn.
    stats["nodes"] += 1

    # Terminal test. The player who made the LAST move is the only one
    # who can have just won: if it is now MAX's turn, MIN just moved.
    if board.last_move_won():
        return -(WIN_SCORE + depth) if maximizing else WIN_SCORE + depth
    if board.is_full():
        return 0
    if depth == 0:
        return evaluate(board, ai_player)

    player = ai_player if maximizing else other_player(ai_player)
    if maximizing:
        best = -math.inf
        for col in ordered_moves(board):
            board.drop(col, player)
            best = max(best, minimax(board, depth - 1, False,
                                     ai_player, stats))
            board.undo()
    else:
        best = math.inf
        for col in ordered_moves(board):
            board.drop(col, player)
            best = min(best, minimax(board, depth - 1, True,
                                     ai_player, stats))
            board.undo()
    return best


def choose_move(board: Board, ai_player: int) -> int:
    # Shared interface for all algorithms: return the column to play.
    return search(board, ai_player)[0]
