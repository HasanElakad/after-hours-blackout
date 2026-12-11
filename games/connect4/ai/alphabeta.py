"""Alpha-Beta Pruning: Minimax that skips branches which cannot matter.

Same game tree, terminal values and heuristic as ai/minimax.py, plus:
  - alpha = best value MAX (the AI) can already guarantee on this path.
  - beta  = best value MIN (the human) can already guarantee on this path.
  - Start with alpha = -infinity and beta = +infinity.
  - MAX node: alpha = max(alpha, value).  MIN node: beta = min(beta, value).
  - As soon as alpha >= beta, the other player would never let the game
    reach this node, so the remaining children are pruned (not visited).
Pruning works best when good moves are tried first, so moves are ordered
centre-first (3, 2, 4, 1, 5, 0, 6). The root gets exactly the same best
value as Minimax at the same depth; it just visits far fewer nodes, which
is why it can afford DEFAULT_DEPTH = 6 instead of 4.
"""

import math

from .evaluation import evaluate
from .minimax import WIN_SCORE, ordered_moves
from ..game import Board, other_player

DEFAULT_DEPTH = 6


def search(board: Board, ai_player: int,
           depth: int = DEFAULT_DEPTH) -> tuple[int, float, int]:
    # Run Alpha-Beta from the root; return (best column, its value, nodes).
    # Raises ValueError if there is no legal move (the game is over).
    board = board.copy()            # never change the caller's board
    moves = ordered_moves(board)
    if not moves:
        raise ValueError("No legal moves: the board is full")
    depth = max(1, depth)
    stats = {"nodes": 1}
    alpha, beta = -math.inf, math.inf
    best_col, best_value = moves[0], -math.inf
    for col in moves:
        board.drop(col, ai_player)
        value = alphabeta(board, depth - 1, alpha, beta, False,
                          ai_player, stats)
        board.undo()
        if value > best_value:      # strictly better: keep the first best
            best_col, best_value = col, value
        alpha = max(alpha, value)   # the root is a MAX node
    return best_col, best_value, stats["nodes"]


def alphabeta(board: Board, depth: int, alpha: float, beta: float,
              maximizing: bool, ai_player: int,
              stats: dict[str, int]) -> float:
    # Value of the current node, searching only inside the (alpha, beta)
    # window. maximizing=True means it is the AI's turn.
    stats["nodes"] += 1

    # Terminal test, exactly as in Minimax: only the last mover can win.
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
            best = max(best, alphabeta(board, depth - 1, alpha, beta, False,
                                       ai_player, stats))
            board.undo()
            alpha = max(alpha, best)
            if alpha >= beta:       # MIN will avoid this node: prune
                break
    else:
        best = math.inf
        for col in ordered_moves(board):
            board.drop(col, player)
            best = min(best, alphabeta(board, depth - 1, alpha, beta, True,
                                       ai_player, stats))
            board.undo()
            beta = min(beta, best)
            if alpha >= beta:       # MAX will avoid this node: prune
                break
    return best


def choose_move(board: Board, ai_player: int) -> int:
    # Shared interface for all algorithms: return the column to play.
    return search(board, ai_player)[0]
