"""Tron, a simultaneous-turn lightcycle game."""

from array import array
from functools import lru_cache
from math import pi, sin

import pygame


try:
    from .tron_rules import COLS, ROWS, TICK_MS, WIN_SCORE, DIRECTIONS, Rider, State, advance, bit, inside, start_round, step, turns
except ImportError:
    from tron_rules import COLS, ROWS, TICK_MS, WIN_SCORE, DIRECTIONS, Rider, State, advance, bit, inside, start_round, step, turns

TILE = 19
FIELD = pygame.Rect(59, 101, COLS * TILE, ROWS * TILE)
SIZE = (840, 710)

ALL = (1 << (COLS * ROWS)) - 1
LEFT = sum(1 << (row * COLS) for row in range(ROWS))
RIGHT = LEFT << (COLS - 1)
CYAN = (93, 248, 226)
PINK = (255, 89, 151)
INK = (245, 239, 255)
MUTED = (174, 161, 200)
DARK = (13, 9, 24)
COLORS = (CYAN, PINK)


def expand(frontier):
    return (((frontier & ~RIGHT) << 1) | ((frontier & ~LEFT) >> 1)
            | (frontier << COLS) | (frontier >> COLS)) & ALL


@lru_cache(maxsize=4096)
def territory(state):
    """Two BFS waves claim open cells by earliest arrival; ties stay neutral."""
    frontier = [bit(rider.cell) for rider in state.riders]
    visited = frontier.copy()
    claimed = [0, 0]
    open_cells = ALL ^ state.occupied
    while frontier[0] or frontier[1]:
        frontier = [expand(frontier[i]) & open_cells & ~visited[i] for i in range(2)]
        fresh = [frontier[i] & ~(visited[1 - i] | frontier[1 - i]) for i in range(2)]
        for i in range(2):
            claimed[i] |= fresh[i]
            visited[i] |= frontier[i]
    return tuple(claimed)


def choose_turn(state, player, depth=3):
    """Depth-limited minimax for pure moves, with alpha-beta pruning."""
    opponent = 1 - player

    def search(position, remaining, alpha, beta):
        if remaining == 0:
            claims = territory(position)
            return claims[player].bit_count() - claims[opponent].bit_count(), None

        best, choice = -10000, position.riders[player].heading
        for move in turns(position.riders[player].heading):
            worst = beta
            for reply in turns(position.riders[opponent].heading):
                pair = (move, reply) if player == 0 else (reply, move)
                after, crashed = advance(position, pair)
                if crashed[player] and crashed[opponent]:
                    value = 0
                elif crashed[player]:
                    value = -2000 - remaining
                elif crashed[opponent]:
                    value = 2000 + remaining
                else:
                    value, _ = search(after, remaining - 1, alpha, worst)
                worst = min(worst, value)
                if worst <= alpha:
                    break
            if worst > best:
                best, choice = worst, move
            alpha = max(alpha, best)
            if alpha >= beta:
                break
        return best, choice

    return search(state, depth, -10000, 10000)[1]


def safe_turns(state, player):
    rider = state.riders[player]
    occupied = state.occupied
    for heading in turns(rider.heading):
        cell = step(rider.cell, heading)
        if inside(cell) and not occupied & bit(cell):
            yield heading, cell


def reflex_turn(state, player):
    """Keep going straight when safe; otherwise take the first clear turn."""
    return next((heading for heading, _ in safe_turns(state, player)),
                state.riders[player].heading)


def bfs_turn(state, player):
    """Choose the move that gains the most territory with the rival in place."""
    riders = list(state.riders)
    rider = riders[player]
    best_turn, best_score = rider.heading, float("-inf")
    for heading, cell in safe_turns(state, player):
        riders[player] = Rider(cell, heading, rider.trail | bit(cell))
        claims = territory(State(tuple(riders)))
        score = claims[player].bit_count() - claims[1 - player].bit_count()
        if score > best_score:
            best_turn, best_score = heading, score
    return best_turn


OPPONENTS = (
    ("EASY / REFLEX", "Turns when the next tile is blocked.", reflex_turn),
    ("MEDIUM / BFS", "Picks the turn with the most open territory.", bfs_turn),
    ("HARD / MINIMAX", "Predicts possible replies three turns ahead.", choose_turn),
)
DEFAULT_OPPONENT = 1
AI_LEFT = pygame.Rect(230, 414, 44, 39)
AI_RIGHT = pygame.Rect(566, 414, 44, 39)


class Audio:
    def __init__(self):
        self.muted = False
        self.effects = {}
        if pygame.mixer.get_init() != (22050, -16, 1):
            return
        for name, notes in {
            "select": ((500, 620, .07),),
            "count": ((420, 420, .075),),
            "go": ((700, 1000, .16),),
            "turn": ((270, 390, .045),),
            "crash": ((230, 48, .31),),
            "win": ((523, 523, .10), (659, 659, .10), (784, 1047, .25)),
        }.items():
            samples = array("h")
            phase = 0.0
            for start, end, seconds in notes:
                length = round(22050 * seconds)
                for i in range(length):
                    fraction = i / length
                    phase += 2 * pi * (start + (end - start) * fraction) / 22050
                    envelope = min(1, fraction * 35, (1 - fraction) * 6)
                    wave = .65 * sin(phase) + .35 * (1 if sin(phase * 2) > 0 else -1)
                    samples.append(int(6600 * envelope * wave))
            self.effects[name] = pygame.mixer.Sound(buffer=samples)

    def play(self, name):
        if not self.muted and name in self.effects:
            self.effects[name].play()


class Match:
    def __init__(self, mode, now, opponent=DEFAULT_OPPONENT):
        self.mode = mode
        self.opponent = opponent
        self.scores = [0, 0]
        self.round = 1
        self.new_round(now)

    def new_round(self, now):
        self.state = start_round(self.round)
        self.queued = [rider.heading for rider in self.state.riders]
        self.paths = [[rider.cell] for rider in self.state.riders]
        self.phase = "ready"
        self.deadline = now + 2400
        self.count = 3
        self.crashed = (False, False)
        self.paused_at = None

    def steer(self, player, heading):
        if heading in turns(self.state.riders[player].heading):
            self.queued[player] = heading

    def toggle_pause(self, now):
        if self.phase not in ("ready", "live"):
            return
        if self.paused_at is None:
            self.paused_at = now
        else:
            self.deadline += now - self.paused_at
            self.paused_at = None

    def update(self, now, audio):
        if self.paused_at is not None:
            return
        if self.phase == "ready" and now < self.deadline:
            count = (self.deadline - now + 799) // 800
            if count != self.count:
                self.count = count
                audio.play("count")
        if now < self.deadline:
            return
        if self.phase == "ready":
            self.phase = "live"
            self.deadline = now + TICK_MS
            audio.play("go")
        elif self.phase == "live":
            if self.mode == "demo":
                self.queued[0] = choose_turn(self.state, 0, depth=2)
            if self.mode in ("solo", "demo"):
                self.queued[1] = OPPONENTS[self.opponent][2](self.state, 1)
            before = self.state
            self.state, self.crashed = advance(before, self.queued)
            for rider, path, crashed in zip(self.state.riders, self.paths, self.crashed):
                if not crashed:
                    path.append(rider.cell)
            if any(self.crashed):
                if self.crashed[0] != self.crashed[1]:
                    self.scores[int(self.crashed[0])] += 1
                self.phase = "finished" if WIN_SCORE in self.scores else "result"
                self.deadline = now + 1600
                audio.play("win" if self.phase == "finished" else "crash")
            else:
                self.deadline = now + TICK_MS
                if any(a.heading != b.heading for a, b in zip(before.riders, self.state.riders)):
                    audio.play("turn")
        elif self.phase == "result":
            self.round += 1
            self.new_round(now)
            audio.play("count")


def text(surface, font, content, x, y, color=INK, centered=False):
    image = font.render(content, True, color)
    surface.blit(image, image.get_rect(midtop=(x, y)) if centered else (x, y))


def paint_cells(surface, mask, color, inset=0):
    while mask:
        cell = mask & -mask
        y, x = divmod(cell.bit_length() - 1, COLS)
        pygame.draw.rect(surface, color, (FIELD.x + x*TILE + inset, FIELD.y + y*TILE + inset,
                                          TILE - 2*inset, TILE - 2*inset))
        mask ^= cell


def cell_center(cell):
    x, y = cell
    return FIELD.left + x * TILE + TILE // 2, FIELD.top + y * TILE + TILE // 2


def paint_trail(surface, path, color):
    points = [cell_center(cell) for cell in path]
    if len(points) < 2:
        return
    # Round each bend so even tight hairpins read as one continuous trail.
    for width, shade in ((13, tuple(v // 5 for v in color)),
                         (7, tuple(v // 2 for v in color)), (3, color)):
        pygame.draw.lines(surface, shade, False, points, width)
        for point in points:
            pygame.draw.circle(surface, shade, point, width // 2)


@lru_cache(maxsize=10)
def bike_sprite(color, heading, scale=1):
    """An original top-down bike with two wheels, fairings, and a cockpit."""
    bike = pygame.Surface((38, 26), pygame.SRCALPHA)
    pygame.draw.ellipse(bike, (*color, 30), (1, 3, 36, 20))
    pygame.draw.ellipse(bike, (*color, 56), (3, 5, 32, 16))
    tire = (10, 13, 26)
    for x in (4, 23):
        pygame.draw.rect(bike, tire, (x, 8, 11, 10), border_radius=3)
        pygame.draw.rect(bike, color, (x + 1, 9, 9, 8), 1, border_radius=2)
        pygame.draw.line(bike, INK, (x + 4, 13), (x + 7, 13), 2)

    body = ((9, 13), (13, 7), (20, 5), (27, 9), (31, 13),
            (27, 17), (20, 21), (13, 19))
    pygame.draw.polygon(bike, tire, body)
    pygame.draw.polygon(bike, color, body, 1)
    pygame.draw.polygon(bike, color, [(12, 12), (15, 8), (25, 9), (29, 12), (22, 12)])
    pygame.draw.polygon(bike, color, [(12, 14), (15, 18), (25, 17), (29, 14), (22, 14)])
    pygame.draw.ellipse(bike, (48, 60, 83), (15, 9, 10, 8))
    pygame.draw.circle(bike, INK, (23, 13), 3)
    pygame.draw.line(bike, color, (10, 11), (10, 15), 2)
    pygame.draw.line(bike, INK, (32, 11), (32, 15), 2)
    sprite = pygame.transform.rotate(bike, (1 - heading) * 90)
    if scale != 1:
        sprite = pygame.transform.scale_by(sprite, scale)
    return sprite


def paint_rider(surface, rider, color, crashed, now):
    center = cell_center(rider.cell)
    if crashed:
        radius = 8 + (now // 30) % 17
        pygame.draw.circle(surface, color, center, radius, 2)
        pygame.draw.circle(surface, INK, center, radius // 2, 1)
        for dx, dy in DIRECTIONS:
            spark = (center[0] + dx * radius, center[1] + dy * radius)
            pygame.draw.circle(surface, color, spark, 2)
        return
    sprite = bike_sprite(color, rider.heading)
    surface.blit(sprite, sprite.get_rect(center=center))


def make_board():
    surface = pygame.Surface(SIZE)
    surface.fill((8, 10, 23))
    for row in range(ROWS):
        for col in range(COLS):
            tile = (FIELD.x + col * TILE, FIELD.y + row * TILE, TILE, TILE)
            shade = (12, 22, 44) if (row // 4 + col // 4) % 2 else (9, 18, 38)
            pygame.draw.rect(surface, shade, tile)
    for col in range(COLS):
        x = FIELD.x + col * TILE
        shade = (30, 57, 86) if col % 4 == 0 else (19, 34, 60)
        pygame.draw.line(surface, shade, (x, FIELD.top), (x, FIELD.bottom - 1))
    for row in range(ROWS):
        y = FIELD.y + row * TILE
        shade = (30, 57, 86) if row % 4 == 0 else (19, 34, 60)
        pygame.draw.line(surface, shade, (FIELD.left, y), (FIELD.right - 1, y))

    pygame.draw.rect(surface, (25, 42, 70), FIELD.inflate(18, 18), 2, border_radius=4)
    pygame.draw.rect(surface, (75, 103, 145), FIELD.inflate(4, 4), 2)
    for x, direction, color in ((FIELD.left, 1, CYAN), (FIELD.right, -1, PINK)):
        for y in (FIELD.top - 5, FIELD.bottom + 3):
            pygame.draw.line(surface, color, (x, y), (x + 42 * direction, y), 2)
    for left, color in ((24, CYAN), (795, PINK)):
        for y in range(130, 610, 16):
            pygame.draw.rect(surface, tuple(v // 5 for v in color), (left, y, 12, 3))
    pygame.draw.line(surface, (40, 58, 87), (59, 642), (781, 642))
    return surface


def draw(surface, board, fonts, match, menu_index, opponent, now, show_ai, muted):
    body, small, title = fonts
    surface.blit(board, (0, 0))
    text(surface, title, "TRON", 58, 11, CYAN)
    pygame.draw.line(surface, CYAN, (59, 49), (139, 49), 2)
    pygame.draw.line(surface, PINK, (145, 49), (175, 49), 2)
    text(surface, small, "LIGHTCYCLE ARENA", 600, 33, MUTED)
    if not match or match.mode!="network":
        text(surface, small, "SOUND OFF" if muted else "SOUND ON", 600, 57, MUTED)

    if match is None:
        items = ("Solo vs AI", "Local two player", "Watch AI vs AI")
        for x, color, heading in ((110, CYAN, 1), (730, PINK, 3)):
            bike = bike_sprite(color, heading, scale=2)
            pygame.draw.line(surface, tuple(v // 3 for v in color), (x - 28, 395), (x + 28, 395), 2)
            surface.blit(bike, bike.get_rect(center=(x, 365)))
        overlay = pygame.Rect(161, 165, 518, 398)
        pygame.draw.rect(surface, DARK, overlay)
        pygame.draw.rect(surface, CYAN, overlay, 2)
        text(surface, body, "SELECT MODE", 420, 191, CYAN, True)
        for index, item in enumerate(items):
            selected = index == menu_index
            color = CYAN if selected else INK
            if selected:
                pygame.draw.rect(surface, (24, 50, 60), (232, 233 + index * 46, 376, 40))
            text(surface, body, item, 420, 240 + index * 46, color, True)
        pygame.draw.line(surface, (96, 62, 138), (204, 379), (635, 379))
        if menu_index == 1:
            text(surface, body, "Two human riders", 420, 416, MUTED, True)
        else:
            name, detail, _ = OPPONENTS[opponent]
            text(surface, small, "AI OPPONENT" if menu_index == 0 else "MINIMAX (2 TURNS) VS", 420, 395, MUTED, True)
            text(surface, body, name, 420, 420, PINK, True)
            mouse = pygame.mouse.get_pos()
            for rect, arrow in ((AI_LEFT, "<"), (AI_RIGHT, ">")):
                pygame.draw.rect(surface, (37, 22, 55), rect)
                pygame.draw.rect(surface, CYAN if rect.collidepoint(mouse) else PINK, rect, 1)
                text(surface, body, arrow, rect.centerx, rect.y + 5, INK, True)
            text(surface, small, detail, 420, 461, INK, True)
        text(surface, small, "UP/DOWN  MODE    LEFT/RIGHT  AI    ENTER  START", 420, 523, MUTED, True)
        text(surface, small, "ESC  BACK     M  MUTE", 59, 656, MUTED)
        return

    if show_ai:
        for mask, color in zip(territory(match.state), COLORS):
            paint_cells(surface, mask, tuple(channel // 6 for channel in color), 1)
    if match.mode in ("solo", "demo"):
        opponent_name = OPPONENTS[match.opponent][0]
        status = f"OPPONENT  {opponent_name}" if match.mode == "solo" else f"MINIMAX (2 TURNS) VS {opponent_name}"
        text(surface, small, status, 59, 55, MUTED)
    surface.set_clip(FIELD)
    for path, color in zip(match.paths, COLORS):
        paint_trail(surface, path, color)
    for i, rider in enumerate(match.state.riders):
        paint_rider(surface, rider, COLORS[i], match.crashed[i], now)
    surface.set_clip(None)

    names = {
        "solo": ("YOU", "AI"), "local": ("P1", "P2"), "demo": ("AI 1", "AI 2"), "network": ("P1", "P2")
    }[match.mode]
    text(surface, small, f"{names[0]}  {match.scores[0]}     ROUND {match.round} / FIRST TO {WIN_SCORE}",
         59, 76, CYAN)
    text(surface, small, f"{names[1]}  {match.scores[1]}", 704, 76, PINK)
    if match.mode == "local":
        switches = "WASD  P1     ARROWS  P2"
    elif match.mode == "solo":
        switches = "WASD / ARROWS  STEER"
    else:
        switches = "AI VS AI"
    if match.mode=="network":
        text(surface, small, "WASD / ARROWS  STEER    ESC  MENU    R  REMATCH", 59, 656, MUTED)
    else:
        text(surface, small, f"{switches}     SPACE  PAUSE     V  TERRITORY {('ON' if show_ai else 'OFF')}",
         59, 651, MUTED)
        text(surface, small, "R  REMATCH     TAB  MODES     M  MUTE     ESC  LIBRARY", 59, 675, MUTED)

    message = None
    if match.paused_at is not None:
        message, hint = "PAUSED", "ESC MENU" if match.mode=="network" else "SPACE TO RESUME"
    elif match.phase == "ready":
        message, hint = str(max(1, (match.deadline - now + 799)//800)), "GET READY"
    elif match.phase in ("result", "finished"):
        if all(match.crashed):
            message = "DOUBLE CRASH"
        else:
            winner = names[int(match.crashed[0])]
            message = f"{winner} WINS " + ("THE MATCH" if match.phase == "finished" else "THE ROUND")
        hint = ("R  REMATCH" if match.mode=="network" else "ENTER  REMATCH   /   TAB  MODES") if match.phase == "finished" else "NEXT ROUND"
    if message:
        box = pygame.Rect(164, 293, 512, 129)
        pygame.draw.rect(surface, DARK, box)
        pygame.draw.rect(surface, CYAN, box, 2)
        text(surface, title, message, 420, 310, INK, True)
        text(surface, small, hint, 420, 381, CYAN, True)


def main():
    pygame.mixer.pre_init(22050, -16, 1, 512)
    pygame.init()
    display = pygame.display.set_mode(SIZE)
    pygame.display.set_caption("Tron")
    fonts = (pygame.font.SysFont("arial", 24),
             pygame.font.SysFont("courier", 15, bold=True),
             pygame.font.SysFont("courier", 34, bold=True))
    audio = Audio()
    board = make_board()
    clock = pygame.time.Clock()
    moves = ({pygame.K_w: 0, pygame.K_d: 1, pygame.K_s: 2, pygame.K_a: 3},
             {pygame.K_UP: 0, pygame.K_RIGHT: 1, pygame.K_DOWN: 2, pygame.K_LEFT: 3})
    modes = ("solo", "local", "demo")
    menu_index, show_ai, match = 0, False, None
    opponent = DEFAULT_OPPONENT

    try:
        while True:
            now = pygame.time.get_ticks()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if match is None and menu_index != 1:
                        if AI_LEFT.collidepoint(event.pos):
                            opponent = (opponent - 1) % len(OPPONENTS)
                            audio.play("select")
                        elif AI_RIGHT.collidepoint(event.pos):
                            opponent = (opponent + 1) % len(OPPONENTS)
                            audio.play("select")
                if event.type != pygame.KEYDOWN:
                    continue
                key = event.key
                if key == pygame.K_ESCAPE:
                    return
                if key == pygame.K_m:
                    audio.muted = not audio.muted
                    if audio.muted and pygame.mixer.get_init():
                        pygame.mixer.stop()
                elif match is None:
                    if key in (pygame.K_UP, pygame.K_DOWN, pygame.K_w, pygame.K_s):
                        menu_index = (menu_index + (-1 if key in (pygame.K_UP, pygame.K_w) else 1)) % 3
                        audio.play("select")
                    elif menu_index != 1 and key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_a, pygame.K_d):
                        direction = -1 if key in (pygame.K_LEFT, pygame.K_a) else 1
                        opponent = (opponent + direction) % len(OPPONENTS)
                        audio.play("select")
                    elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        match = Match(modes[menu_index], now, opponent)
                        audio.play("count")
                elif key == pygame.K_TAB:
                    match = None
                    audio.play("select")
                elif key == pygame.K_v:
                    show_ai = not show_ai
                elif key == pygame.K_SPACE:
                    match.toggle_pause(now)
                elif key == pygame.K_r or (key == pygame.K_RETURN and match.phase == "finished"):
                    match = Match(match.mode, now, match.opponent)
                    audio.play("count")
                elif match.mode == "solo" and (key in moves[0] or key in moves[1]):
                    match.steer(0, moves[0][key] if key in moves[0] else moves[1][key])
                elif match.mode == "local":
                    for index, controls in enumerate(moves):
                        if key in controls:
                            match.steer(index, controls[key])

            if match is not None:
                match.update(now, audio)
            draw(display, board, fonts, match, menu_index, opponent, now, show_ai, audio.muted)
            pygame.display.flip()
            clock.tick(60)
    finally:
        territory.cache_clear()
        pygame.quit()


if __name__ == "__main__":
    main()
