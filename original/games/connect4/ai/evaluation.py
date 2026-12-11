"""Shared heuristic evaluation function for depth-limited search.

Lecture idea: when Minimax or Alpha-Beta reach their depth limit, the
position is not finished, so we ESTIMATE how good it is for the AI instead
of searching further. Positive numbers are good for the AI, negative
numbers are good for the opponent.

How the estimate works:
  - Look at every window of 4 cells (horizontal, vertical, both diagonals).
  - AI pattern in a window:       4 = +100, 3 + 1 empty = +5, 2 + 2 empty = +2
  - Opponent pattern in a window: 4 = -100, 3 + 1 empty = -4, 2 + 2 empty = -2
  - +3 for every AI disc in the centre column (it is part of the most lines).
"""

from ..game import COLS, EMPTY, WINDOWS, Board, other_player

CENTER_COL = COLS // 2
CENTER_BONUS = 3

# Score for (my discs, empty cells) in one window. Any other mix scores 0.
AI_SCORES = {(4, 0): 100, (3, 1): 5, (2, 2): 2}
OPPONENT_SCORES = {(4, 0): -100, (3, 1): -4, (2, 2): -2}


def score_window(cells: list[int], ai_player: int) -> int:
    # Score one window of 4 cell values from the AI's point of view.
    empty = cells.count(EMPTY)
    mine = cells.count(ai_player)
    theirs = cells.count(other_player(ai_player))
    if mine and theirs:
        return 0                # blocked for both players: worth nothing
    if mine:
        return AI_SCORES.get((mine, empty), 0)
    return OPPONENT_SCORES.get((theirs, empty), 0)


def evaluate(board: Board, ai_player: int) -> int:
    # Heuristic value of the whole board for ai_player (higher = better).
    grid = board.grid
    score = 0
    for window in WINDOWS:
        cells = [grid[row][col] for row, col in window]
        score += score_window(cells, ai_player)
    center_discs = sum(1 for row in grid if row[CENTER_COL] == ai_player)
    return score + CENTER_BONUS * center_discs
