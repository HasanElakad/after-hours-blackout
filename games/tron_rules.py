"""Headless movement and collision rules shared by Tron."""

from typing import NamedTuple

COLS, ROWS = 38, 28
TICK_MS = 115
WIN_SCORE = 3
DIRECTIONS = ((0, -1), (1, 0), (0, 1), (-1, 0))


class Rider(NamedTuple):
    cell: tuple[int, int]
    heading: int
    trail: int


class State(NamedTuple):
    riders: tuple[Rider, Rider]

    @property
    def occupied(self):
        return self.riders[0].trail | self.riders[1].trail


def bit(cell):
    x, y = cell
    return 1 << (y * COLS + x)


def inside(cell):
    x, y = cell
    return 0 <= x < COLS and 0 <= y < ROWS


def start_round(round_number):
    row = ROWS // 2 - 2 + ((round_number - 1) % 3) * 2
    cells = ((6, row), (COLS - 7, ROWS - row))
    if round_number % 2 == 0:
        cells = (cells[0], (cells[1][0], cells[1][1] - 2))
    return State(tuple(Rider(cell, heading, bit(cell)) for cell, heading in zip(cells, (1, 3))))


def turns(heading):
    return heading, (heading - 1) % 4, (heading + 1) % 4


def step(cell, heading):
    dx, dy = DIRECTIONS[heading]
    return cell[0] + dx, cell[1] + dy


def advance(state, headings):
    """Resolve both moves against the same board before adding either trail."""
    destinations = tuple(step(rider.cell, heading) for rider, heading in zip(state.riders, headings))
    same_cell = destinations[0] == destinations[1]
    occupied = state.occupied
    crashed = tuple(same_cell or not inside(cell) or bool(occupied & bit(cell))
                    for cell in destinations)
    riders = tuple(
        rider if crashed[index] else Rider(destinations[index], headings[index],
                                          rider.trail | bit(destinations[index]))
        for index, rider in enumerate(state.riders)
    )
    return State(riders), crashed
