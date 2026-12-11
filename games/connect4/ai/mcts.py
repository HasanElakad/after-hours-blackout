"""Monte-Carlo Tree Search (MCTS) with UCB1, as in the Game Trees lecture.

Instead of a heuristic, MCTS estimates how good a move is by playing many
random games from it. Each iteration has four phases:
  1. Selection:       from the root, keep moving to the child with the
                      highest UCB1 score until a node still has untried moves.
  2. Expansion:       add ONE new child for one of those untried moves.
  3. Simulation:      play random moves from there to the end of the game.
  4. Backpropagation: walk back up to the root, adding 1 visit to every
                      node and 1 win to nodes whose mover won (0.5 for a draw).

UCB1 = wins / visits + C * sqrt(ln(parent visits) / visits)
       (exploitation)   (exploration: try rarely visited moves too)
Unvisited children score infinity, so they are tried first.

Wins in a node are counted for the player who made the move INTO that node,
so a parent picking its best child always picks the best move for the
player whose turn it is. The search stops after TIME_LIMIT seconds or
MAX_ITERATIONS iterations, whichever comes first, and plays the root child
with the MOST visits (the most robust choice).
"""

import math
import random
import time

from ..game import Board, other_player

TIME_LIMIT = 1.0         # seconds
MAX_ITERATIONS = 2000
EXPLORATION = 1.41       # C in UCB1 (about sqrt(2))


class Node:
    """One position in the MCTS tree.

    Stores the move that led here, who made it, the moves not yet expanded,
    the children, and the statistics (visits, wins) used by UCB1. The board
    itself is not stored: it is rebuilt by replaying moves from the root.
    """

    def __init__(self, parent: "Node | None", move: int | None,
                 player: int, board: Board) -> None:
        # Create a node for the position on `board` after `player` moved.
        self.parent = parent
        self.move = move               # column played to reach this node
        self.player = player           # who played that move
        self.children: list[Node] = []
        self.visits = 0
        self.wins = 0.0                # from `player`'s point of view
        self.winner = player if board.last_move_won() else None
        self.terminal = self.winner is not None or board.is_full()
        self.untried_moves = [] if self.terminal else board.legal_moves()

    def ucb1(self) -> float:
        # UCB1 score used by the parent during Selection.
        if self.visits == 0:
            return math.inf            # unvisited children are tried first
        exploit = self.wins / self.visits
        explore = math.sqrt(math.log(self.parent.visits) / self.visits)
        return exploit + EXPLORATION * explore

    def select_child(self) -> "Node":
        # Selection step: the child with the highest UCB1 score.
        return max(self.children, key=lambda child: child.ucb1())

    def expand(self, board: Board, rng: random.Random) -> "Node":
        # Expansion step: play one random untried move on `board`.
        col = self.untried_moves.pop(rng.randrange(len(self.untried_moves)))
        mover = other_player(self.player)
        board.drop(col, mover)
        child = Node(self, col, mover, board)
        self.children.append(child)
        return child


def simulate(board: Board, node: Node, rng: random.Random) -> int | None:
    # Simulation step: random moves until the game ends.
    # Returns the winning player, or None for a draw.
    if node.terminal:
        return node.winner
    player = node.player
    while True:
        player = other_player(player)
        board.drop(rng.choice(board.legal_moves()), player)
        if board.last_move_won():
            return player
        if board.is_full():
            return None


def backpropagate(node: Node | None, winner: int | None) -> None:
    # Backpropagation step: update visits and wins up to the root.
    while node is not None:
        node.visits += 1
        if winner is None:
            node.wins += 0.5           # a draw is half a win for both
        elif winner == node.player:
            node.wins += 1
        node = node.parent


def build_tree(board: Board, ai_player: int,
               time_limit: float = TIME_LIMIT,
               max_iterations: int = MAX_ITERATIONS,
               rng: random.Random | None = None) -> Node:
    # Run MCTS iterations from `board` and return the root of the tree.
    # The root's "player" is the opponent: they moved last, AI moves next.
    rng = rng or random.Random()
    root = Node(None, None, other_player(ai_player), board)
    deadline = time.perf_counter() + time_limit
    for _ in range(max_iterations):
        if time.perf_counter() >= deadline:
            break
        work = board.copy()
        node = root
        while not node.untried_moves and node.children:    # 1. Selection
            node = node.select_child()
            work.drop(node.move, node.player)
        if node.untried_moves:                              # 2. Expansion
            node = node.expand(work, rng)
        winner = simulate(work, node, rng)                  # 3. Simulation
        backpropagate(node, winner)                         # 4. Backprop
    return root


def most_visited_child(root: Node) -> Node:
    # Final move choice: the root child with the most visits. Visits are
    # steadier than win rate, which can be high just from a few lucky games.
    return max(root.children, key=lambda child: child.visits)


def search(board: Board, ai_player: int,
           time_limit: float = TIME_LIMIT,
           max_iterations: int = MAX_ITERATIONS,
           rng: random.Random | None = None) -> tuple[int, float, int]:
    # Run MCTS; return (best column, its win rate, iterations run).
    # Raises ValueError if there is no legal move (the game is over).
    if not board.legal_moves():
        raise ValueError("No legal moves: the board is full")
    root = build_tree(board, ai_player, time_limit, max_iterations, rng)
    if not root.children:
        # Out of time before the first iteration: any legal move will do.
        return board.legal_moves()[0], 0.0, 0
    best = most_visited_child(root)
    return best.move, best.wins / best.visits, root.visits


def choose_move(board: Board, ai_player: int) -> int:
    # Shared interface for all algorithms: return the column to play.
    return search(board, ai_player)[0]
