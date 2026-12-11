"""Connect 4 rules: the Board class (no UI and no AI in here).

This is the "game state" from the Game Trees lecture. It knows:
  - the legal moves (the branches of the game tree),
  - how to make a move (drop) and take it back (undo),
  - how to recognise terminal positions (a win or a draw).

Coordinates: the grid is ROWS lists of COLS cells. Row 0 is the TOP row and
row ROWS - 1 is the BOTTOM row, so the grid looks the same as the board on
screen. A dropped disc falls to the lowest empty row of its column.
"""

ROWS = 6
COLS = 7
CONNECT = 4

EMPTY = 0
HUMAN = 1   # Red
AI = 2      # Yellow

SYMBOLS = {EMPTY: ".", HUMAN: "R", AI: "Y"}

# The four line directions as (row step, column step).
DIRECTIONS = (
    (0, 1),    # horizontal     -
    (1, 0),    # vertical       |
    (1, 1),    # diagonal down  \  (top-left to bottom-right)
    (-1, 1),   # diagonal up    /  (bottom-left to top-right)
)


def other_player(player: int) -> int:
    # Return the opponent of the given player (HUMAN <-> AI).
    return HUMAN if player == AI else AI


def _build_windows() -> list[tuple[tuple[int, int], ...]]:
    # List every group of 4 cells in a straight line (69 on a 7x6 board).
    windows = []
    for row in range(ROWS):
        for col in range(COLS):
            for d_row, d_col in DIRECTIONS:
                end_row = row + d_row * (CONNECT - 1)
                end_col = col + d_col * (CONNECT - 1)
                if 0 <= end_row < ROWS and 0 <= end_col < COLS:
                    windows.append(tuple((row + d_row * i, col + d_col * i)
                                         for i in range(CONNECT)))
    return windows


# Built once when the module loads. Shared with ai/evaluation.py so the
# geometry of "4 in a row" is written in exactly one place.
WINDOWS = _build_windows()


class Board:
    """A 7x6 Connect 4 board.

    Stores the grid, how many discs are in each column, and the list of
    columns played so far (so the last move can be undone). The search
    algorithms walk the game tree with drop() and undo() on ONE board,
    which is much faster than copying the board at every node.
    """

    def __init__(self) -> None:
        # Start with an empty grid.
        self.grid = [[EMPTY] * COLS for _ in range(ROWS)]
        self.heights = [0] * COLS          # number of discs in each column
        self.history: list[int] = []       # columns played, oldest first

    @classmethod
    def from_strings(cls, rows: list[str]) -> "Board":
        # Build a board from 6 text rows, top row first, using . R Y.
        # Handy for tests and for setting up positions to study.
        if len(rows) != ROWS or any(len(line) != COLS for line in rows):
            raise ValueError(f"Need {ROWS} rows of {COLS} characters")
        letters = {symbol: player for player, symbol in SYMBOLS.items()}
        board = cls()
        for col in range(COLS):
            # Read each column bottom-up so discs never float in mid-air.
            for row in range(ROWS - 1, -1, -1):
                char = rows[row][col]
                if char not in letters:
                    raise ValueError(f"Unknown symbol {char!r}")
                if letters[char] == EMPTY:
                    continue
                if board.heights[col] != ROWS - 1 - row:
                    raise ValueError(f"Floating disc in column {col}")
                board.drop(col, letters[char])
        return board

    def copy(self) -> "Board":
        # Return an independent copy: changing it never changes this board.
        new_board = Board()
        new_board.grid = [row[:] for row in self.grid]
        new_board.heights = self.heights[:]
        new_board.history = self.history[:]
        return new_board

    def is_valid_move(self, col: object) -> bool:
        # A move is legal if the column exists and is not full.
        return (isinstance(col, int) and 0 <= col < COLS
                and self.heights[col] < ROWS)

    def legal_moves(self) -> list[int]:
        # All columns that still have space, from left to right.
        return [col for col in range(COLS) if self.heights[col] < ROWS]

    def drop(self, col: int, player: int) -> int:
        # Drop a disc for player into col and return the row it lands in.
        # Raises ValueError for a full or non-existent column.
        if not self.is_valid_move(col):
            raise ValueError(f"Column {col} is full or does not exist")
        if player not in (HUMAN, AI):
            raise ValueError(f"Unknown player {player}")
        row = ROWS - 1 - self.heights[col]
        self.grid[row][col] = player
        self.heights[col] += 1
        self.history.append(col)
        return row

    def undo(self) -> int:
        # Take back the most recent move and return its column.
        if not self.history:
            raise ValueError("There is no move to undo")
        col = self.history.pop()
        self.heights[col] -= 1
        self.grid[ROWS - 1 - self.heights[col]][col] = EMPTY
        return col

    def last_move_won(self) -> bool:
        # Fast win test for search: only check lines through the last disc.
        if not self.history:
            return False
        col = self.history[-1]
        row = ROWS - self.heights[col]
        player = self.grid[row][col]
        for d_row, d_col in DIRECTIONS:
            in_line = (1 + self._count_line(row, col, d_row, d_col, player)
                       + self._count_line(row, col, -d_row, -d_col, player))
            if in_line >= CONNECT:
                return True
        return False

    def _count_line(self, row: int, col: int, d_row: int, d_col: int,
                    player: int) -> int:
        # Count the player's discs in a line, starting next to (row, col).
        count = 0
        row, col = row + d_row, col + d_col
        while 0 <= row < ROWS and 0 <= col < COLS \
                and self.grid[row][col] == player:
            count += 1
            row, col = row + d_row, col + d_col
        return count

    def winning_cells(self) -> list[tuple[int, int]]:
        # Cells of every 4-in-a-row on the board (empty list if none).
        # A line of 5 returns all 5 cells, so the UI highlights all of them.
        cells = set()
        for window in WINDOWS:
            first = self.grid[window[0][0]][window[0][1]]
            if first != EMPTY and all(self.grid[r][c] == first
                                      for r, c in window):
                cells.update(window)
        return sorted(cells)

    def winner(self) -> int | None:
        # Return HUMAN or AI if that player has 4 in a row, else None.
        for window in WINDOWS:
            first = self.grid[window[0][0]][window[0][1]]
            if first != EMPTY and all(self.grid[r][c] == first
                                      for r, c in window):
                return first
        return None

    def is_full(self) -> bool:
        # True when all 42 cells are filled.
        return len(self.history) == ROWS * COLS

    def is_draw(self) -> bool:
        # A draw is a full board where nobody has 4 in a row.
        return self.is_full() and self.winner() is None

    def is_game_over(self) -> bool:
        # Terminal node of the game tree: somebody won or the board is full.
        return self.winner() is not None or self.is_full()

    def __str__(self) -> str:
        # Text picture of the board (useful when a test fails).
        lines = ["".join(SYMBOLS[cell] for cell in row) for row in self.grid]
        lines.append("1234567")
        return "\n".join(lines)
