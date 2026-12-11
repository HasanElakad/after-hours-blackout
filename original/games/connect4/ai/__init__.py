"""The AI opponents from the Game Trees lecture.

ALGORITHMS maps the name shown on the start screen to that algorithm's
choose_move(board, ai_player) -> column function. Every algorithm has the
same interface, so the UI can treat them all the same way.

SEARCHES maps the same names to each algorithm's search() function, which
also reports how much work it did: (column, value, count). The count is
nodes visited for Minimax and Alpha-Beta, and simulations for MCTS. The UI
uses it to show how the algorithms compare.
"""

from . import alphabeta, mcts, minimax

ALGORITHMS = {
    "Minimax": minimax.choose_move,
    "Alpha-Beta": alphabeta.choose_move,
    "MCTS": mcts.choose_move,
}

SEARCHES = {
    "Minimax": minimax.search,
    "Alpha-Beta": alphabeta.search,
    "MCTS": mcts.search,
}

COUNT_NAMES = {
    "Minimax": "nodes",
    "Alpha-Beta": "nodes",
    "MCTS": "simulations",
}
