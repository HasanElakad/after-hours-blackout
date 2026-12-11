"""Run a bundled Pygame game on a software screen inside the native arcade."""

from importlib import import_module
import os
from time import sleep
from unittest.mock import patch


def run_game(module_name, arcade):
    previous_driver = os.environ.get('SDL_VIDEODRIVER')
    os.environ['SDL_VIDEODRIVER'] = 'dummy'
    try:
        os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
        import pygame
        module = import_module('games.' + module_name)
        keys = {
            0: pygame.K_a, 1: pygame.K_s, 2: pygame.K_d, 9: pygame.K_v,
            13: pygame.K_w, 15: pygame.K_r, 24: pygame.K_EQUALS, 27: pygame.K_MINUS,
            35: pygame.K_p, 36: pygame.K_RETURN, 46: pygame.K_m, 48: pygame.K_TAB,
            49: pygame.K_SPACE, 53: pygame.K_ESCAPE, 76: pygame.K_KP_ENTER,
            123: pygame.K_LEFT, 124: pygame.K_RIGHT, 125: pygame.K_DOWN, 126: pygame.K_UP,
        }
        mouse = (-1, -1)
        ticks = pygame.time.get_ticks
        paused_ms = 0

        def screen_pos(x, y):
            surface = pygame.display.get_surface()
            if surface is None:
                return -1, -1
            width, height = surface.get_size()
            x,y = arcade.ui_point(x,y)
            left, top, drawn_w, drawn_h = arcade.game_rect(*arcade.ui_size(), width, height)
            if left <= x < left + drawn_w and top <= y < top + drawn_h:
                return int((x-left)*width/drawn_w), int((y-top)*height/drawn_h)
            return -1, -1

        def events():
            nonlocal mouse, paused_ms
            result = []
            while arcade.running and arcade.mode == 'game':
                arcade.tick_cabinet()
                if arcade.mode!='game':
                    break
                for event in arcade.window.events():
                    kind = event[0]
                    if arcade.owner_hotkey(event):
                        continue
                    pause_menu = arcade.online and arcade.online.screen in ('pause','owner')
                    if kind in ('quit','fullscreen') or pause_menu or (arcade.online and kind in ('down', 'up') and event[1] == 53):
                        arcade.event(event)
                        if not arcade.running or arcade.mode != 'game':
                            break
                    elif kind in ('down', 'up') and event[1] in keys:
                        event_type = pygame.KEYDOWN if kind == 'down' else pygame.KEYUP
                        result.append(pygame.event.Event(event_type, key=keys[event[1]]))
                    elif kind in ('pointer', 'click'):
                        mouse = screen_pos(*event[1:])
                        if kind == 'click' and mouse[0] >= 0:
                            result.append(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=mouse))
                    elif kind == 'blur':
                        mouse = (-1, -1)
                if not arcade.running or arcade.mode != 'game':
                    break
                if not arcade.online or arcade.online.screen not in ('pause','owner'):
                    return result
                result.clear()
                start = ticks()
                arcade.render(*arcade.window.size())
                arcade.window.swap()
                sleep(1/60)
                paused_ms += ticks()-start
            return [pygame.event.Event(pygame.QUIT)]

        def flip():
            if arcade.running and arcade.mode == 'game':
                surface = pygame.display.get_surface()
                width, height = surface.get_size()
                arcade.present_game_frame(width, height, pygame.image.tobytes(surface, 'RGBA', True))

        try:
            with (patch.object(pygame.event, 'get', events),
                  patch.object(pygame.display, 'flip', flip),
                  patch.object(pygame.time, 'get_ticks', lambda: ticks()-paused_ms),
                  patch.object(pygame.mouse, 'get_pos', lambda: mouse)):
                module.main()
        finally:
            pygame.quit()
    finally:
        if previous_driver is None:
            os.environ.pop('SDL_VIDEODRIVER', None)
        else:
            os.environ['SDL_VIDEODRIVER'] = previous_driver
