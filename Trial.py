#!/usr/bin/env python3
"""The offline After Hours arcade with a standalone blackout story."""
from dataclasses import replace
import math
import sys
from pathlib import Path
from random import Random
import time

from arcade import Arcade, B, Camera, E, ENTER, ESC, F, GL, MacWindow, P, rgb, smooth
from connect4_table import X as BAR_X, Z as BAR_Z
from light import Lighting, MaterialDraw
from midnight import MidnightMatch
from owner_access import OwnerShortcut, owner_proof
from multiplayer.avatars import Avatars, CharacterMesh
from multiplayer.client import Online
from multiplayer.security_client import SecurityClient, SecurityLink
from service_panels import PanelGame, puzzle_layout
from service_room import DOOR_Z, LABELS, PANELS, ServiceRoom
from worker_shift import BROOM, EXIT_Z, FLASHLIGHT, OUTAGES, SIDEARM, WorkerShift
from worker_hud import flashlight_slot, hearts as draw_hearts
from view_hands import ViewHands

ROOT = Path(__file__).resolve().parent
WARMUP = 120.0
HANDOFF = 1.45
DIALOGUE_TIMEOUT = 20.0
DIALOGUE = ('HERE, TAKE MY FLASHLIGHT',
            'THE SERVICE DOOR IS BEHIND THE LOUNGE',
            'I HEARD SCRATCHING BY THE BREAKER')
PAPER = rgb('f2e0ca')
MINT = rgb('93e6d5')
AMBER = rgb('ffc688')
RED = rgb('fa686a')
R, F_KEY = 15, 3
SLOT_KEYS = {18:BROOM,19:SIDEARM,20:FLASHLIGHT,83:BROOM,84:SIDEARM,85:FLASHLIGHT}


class Audio:
    def __init__(self, window):
        self.window = window
        self.effects = {}
        for name, volume in (('cut',.43),('shock',.76),('invite',.90),
                             ('mara-0',.93),('mara-1',.93),('mara-2',.93),
                             ('restore',.60),('click',.52),('rats',.35),
                             ('doorbell',.65),('paid',.45),('morph',.88),('reload',.71),('dry-fire',.69),
                             ('broom',.53),('blaster',.90),('hurt',.64),('lunge',.59),
                             ('theft-call',.89),('theft-pulse',.70),('broom-hit',.65)):
            file = ROOT/'assets'/(name+'.wav')
            if sys.platform=='win32':
                from ctypes import windll
                alias = 'arcade_'+name.replace('-','_')
                self.effects[name] = alias
                windll.winmm.mciSendStringW(f'open "{file}" type waveaudio alias {alias}',None,0,None)
                windll.winmm.mciSendStringW(f'setaudio {alias} volume to {int(volume*1000)}',None,0,None)
                continue
            handle = window.call(window.cls('NSSound'),'alloc',P)
            sound = window.call(handle,'initWithContentsOfFile:byReference:',
                                P,(P,B),window.string(str(file)),True)
            if not sound:
                raise RuntimeError(f'Cannot load sound: {file.name}')
            self.effects[name] = sound
            window.call(sound,'setVolume:',None,(F,),volume)

    def play(self,name):
        self.stop(name)
        if sys.platform=='win32':
            from ctypes import windll
            windll.winmm.mciSendStringW(f'play {self.effects[name]} from 0',None,0,None)
        else:
            self.window.call(self.effects[name],'play')

    def stop(self,name):
        if sys.platform=='win32':
            from ctypes import windll
            windll.winmm.mciSendStringW(f'stop {self.effects[name]}',None,0,None)
        else:
            self.window.call(self.effects[name],'stop')

    def close(self):
        for name in self.effects:
            self.stop(name)


class TrialDraw(MaterialDraw):
    def __init__(self,gl):
        super().__init__(gl)
        self.shaded = True


class TrialMenu(Online):
    def change_screen(self,screen):
        was_paused = self.screen=='pause' or (self.screen=='owner' and self.a.owner_back=='pause')
        super().change_screen(screen)
        paused = screen=='pause' or (screen=='owner' and self.a.owner_back=='pause')
        if self.room and self.a.security and paused!=was_paused:
            self.send('shift_pause',paused=paused)

    def connect(self,*,resume=False):
        if self.link:
            self.link.close()
        self.link = SecurityLink(self.session if resume else None)
        if not resume:
            self.change_screen('connecting')

    def open_room(self,pose=None,code=None):
        if not self.room:
            self.a.security = SecurityClient(self.a)
            self.a.start_worker()
        super().open_room(pose,code)

    def apply_state(self,packet):
        super().apply_state(packet)
        self.a.security.view(packet)

    def reset_room(self):
        super().reset_room()
        self.a.security = None

    def event(self,event):
        if self.screen=='edition' and event[0] in ('down','up') and event[1]==ESC:
            return True
        return super().event(event)

    def buttons(self):
        if self.screen=='edition':
            return [('ORIGINAL','original_mode'),('SECURITY','security_mode'),('QUIT','quit')]
        if self.screen=='title':
            return [('OFFLINE','worker'),('ONLINE','online'),('MODE SELECT','mode_select')]
        if self.screen=='intro':
            return [('START','start_mode'),('BACK','back')]
        if self.screen=='owner':
            return [('SKIP POWER OUTAGE','owner_power'),('WIN CURRENT ROUND','owner_win'),
                    ('REVIVE / FULL HEARTS','owner_heal'),('GO TO CHECKPOINT','owner_checkpoint'),
                    ('RESUME','owner_resume')]
        if self.screen=='pause':
            buttons = super().buttons()
            if self.a.mode=='midnight':
                buttons.insert(1,('LEAVE MATCH','leave_match'))
            if self.a.owner_shortcut.enabled and self.a.worker:
                buttons.insert(1,('OWNER TOOLS','open_owner'))
            return buttons
        return super().buttons()

    def select(self,action):
        if self.screen=='owner' and action.startswith('owner_'):
            self.a.owner_action(action)
            return
        if action=='open_owner' and self.screen=='pause' and self.a.owner_shortcut.enabled:
            self.a.open_owner_menu()
            return
        if action=='leave_match':
            self.change_screen(None)
            self.a.leave_match()
            return
        if action=='original_mode':
            self.a.next_mode = 'original'
            self.a.running = False
            return
        if action=='security_mode':
            self.change_screen('title')
            return
        if action=='mode_select':
            self.change_screen('edition')
            return
        if action=='quit':
            self.a.running = False
            return
        if action in ('worker','offline'):
            self.intro_mode = action
            self.change_screen('intro')
            return
        if action=='start_mode':
            if self.intro_mode=='worker':
                self.a.start_worker()
            else:
                self.a.new_shift()
            super().select('offline')
            return
        super().select(action)

    def button_bounds(self,index):
        if self.screen=='owner':
            w,h = self.a.ui_size()
            y = h/2-87+index*44
            return w/2-173,y,w/2+173,y+37
        if self.screen=='intro':
            w,h = self.a.ui_size()
            y = h/2+119+index*41
            return w/2-113,y,w/2+113,y+36
        return super().button_bounds(index)

    def draw_menu(self,w,h):
        if self.screen=='edition':
            d,gl = self.a.d,self.a.gl
            gl.Enable(3042)
            gl.BlendFunc(770,771)
            d.rect(0,0,w,h,rgb('10101b',.81))
            d.words('AFTER HOURS',w/2,h*.208,5.3,PAPER,align='center')
            d.words('CHOOSE YOUR MODE',w/2,h*.324,1.8,MINT,align='center')
            for i,(label,_) in enumerate(self.buttons()):
                x,y,r,b = self.button_bounds(i)
                d.rect(x,y,r-x,b-y,rgb('43314c') if i==self.selected else rgb('232337'))
                d.rect(x,y,3,b-y,MINT if i==self.selected else rgb('777388'))
                d.words(label,w/2,y+11,1.8,PAPER,align='center')
            gl.Disable(3042)
            return
        if self.screen=='owner':
            self.draw_owner_menu(w,h)
            return
        if self.screen!='intro':
            super().draw_menu(w,h)
            return
        d,gl = self.a.d,self.a.gl
        worker = self.intro_mode=='worker'
        gl.Enable(3042)
        gl.BlendFunc(770,771)
        d.rect(0,0,w,h,rgb('111221',.84))
        x,y = w/2-300,h/2-223
        d.rect(x,y,600,445,rgb('1a1b2b',.98))
        d.rect(x,y,600,3,AMBER)
        d.words('WORKER SHIFT' if worker else 'OFFLINE ARCADE',w/2,y+37,3.4,PAPER,align='center')
        rows = [('WASD / MOUSE','MOVE AND LOOK'),('SHIFT','RUN'),('E','INTERACT / PICK UP'),
                ('1 / 2 + CLICK','BROOM / SIDEARM') if worker else ('3 / F','EQUIP OR STOW FLASHLIGHT'),
                *((('3 / F','FLASHLIGHT AFTER PICKUP'),) if worker else ()),
                ('ESC','PAUSE'),('R','RELOAD SIDEARM / RETRY ON DEATH') if worker else
                ('R','RETRY AFTER LOSING YOUR HEARTS')]
        for i,(key,info) in enumerate(rows):
            y0 = y+101+i*30
            d.words(key,x+36,y0,1.52,AMBER)
            d.words(info,x+240,y0,1.45,PAPER)
        line = 'EARN 10 COINS EACH SHIFT. RESTORE POWER TO REOPEN.' if worker else 'PLAY THE ARCADE. IF THE POWER CUTS, FIND MARA.'
        d.words(line,w/2,y+299,1.25,MINT,align='center')
        for index,(label,_) in enumerate(self.buttons()):
            l,t,r,b = self.button_bounds(index)
            d.rect(l,t,r-l,b-t,rgb('49374d') if index==self.selected else rgb('252635'))
            d.rect(l,t,3,b-t,AMBER if index==self.selected else rgb('747687'))
            d.words(label,w/2,t+12,1.62,PAPER,align='center')
        gl.Disable(3042)

    def draw_owner_menu(self,w,h):
        d,gl = self.a.d,self.a.gl
        gl.Enable(3042)
        gl.BlendFunc(770,771)
        d.rect(0,0,w,h,rgb('111221',.84))
        d.rect(w/2-225,h/2-185,450,355,rgb('1a1b2c',.98))
        d.rect(w/2-225,h/2-185,450,3,AMBER)
        d.words('OWNER TOOLS',w/2,h/2-153,3.2,PAPER,align='center')
        subtitle = 'SHARED SHIFT / PRACTICE' if self.a.security else 'LOCAL COPY'
        d.words(subtitle,w/2,h/2-117,1.25,MINT,align='center')
        for i,(label,_) in enumerate(self.buttons()):
            left,top,right,bottom = self.button_bounds(i)
            d.rect(left,top,right-left,bottom-top,rgb('49374d') if i==self.selected else rgb('252635'))
            d.rect(left,top,3,bottom-top,AMBER if i==self.selected else rgb('747687'))
            d.words(label,w/2,top+12,1.66,PAPER,align='center')
        gl.Disable(3042)

    def title(self):
        super().title()
        self.a.new_shift()


class Trial(Arcade):
    make_draw = TrialDraw

    def __init__(self,window,gl):
        super().__init__(window,gl,start_menu=True)
        self.online = TrialMenu(self,self.online.hands)
        self.service = ServiceRoom(self.d,self.room.brick)
        self.view_hands = ViewHands(self.d)
        self.light = Lighting()
        self.rat = Avatars(gl)
        self.rat.meshes['rat'] = CharacterMesh('rat')
        self.audio = Audio(window)
        self.owner_shortcut = OwnerShortcut()
        self.owner_back = None
        self.owner_capture = False
        self.next_mode = None
        self.security = None
        self.new_shift()
        self.online.change_screen('edition')

    def new_shift(self):
        self.audio.close()
        self.worker = None
        self.warm_seconds = 0
        self.checkpoint = None
        self.checkpoint_with_mara = False
        self.puzzle_rng = Random()
        self.reset_incident()

    def start_worker(self):
        self.new_shift()
        self.worker = WorkerShift(self)
        if not self.security:
            self.worker.run.start()
        self.worker_station = [None,None]
        self.camera = Camera(0,1.66,-2.5,180,0)
        if self.window.focused():
            self.window.capture(True)

    def next_worker_level(self):
        if self.security:
            if self.worker.level==2:
                self.online.title()
            else:
                self.security.send('next_shift')
            return
        worker = self.worker
        if worker.level==2:
            self.online.title()
            return
        worker.level += 1
        self.checkpoint = None
        self.checkpoint_with_mara = False
        self.reset_incident()
        self.worker_station = [None,None]
        self.camera = Camera(0,1.66,-2.5,180,0)
        worker.begin_level()
        self.window.capture(self.window.focused())

    def station_busy(self,index):
        if index<2:
            return self.active==index
        return self.seated_table is self.tables[index-2]

    def customer_game(self,patron,dt):
        if patron.station<2 or self.station_busy(patron.station):
            return
        index = patron.station-2
        table = self.tables[index]
        if self.worker_station[index]!=patron.id:
            self.worker_station[index] = patron.id
            if index==0:
                table.game.start_placement()
                table.game.dispatch('AUTO')
                table.game.start_battle()
                table.clear_turn()
            else:
                table.reset()
        table.update(dt)
        if index==0:
            from games.battleship_rules import GRID
            if table.game.state=='BATTLE' and table.game.turn=='player' and not table.shot:
                cells = [(r,c) for r in range(GRID) for c in range(GRID) if (r,c) not in table.game.enemy_board.shots]
                if cells:
                    table.game.cursor = list(self.worker.rng.choice(cells))
                    table.fire()
        elif table.drop is None and not table.board.is_game_over():
            options = [column for column in range(7) if table.board.is_valid_move(column)]
            if options:
                table.column = self.worker.rng.choice(options)
                table.play()

    def reset_incident(self):
        self.incident_age = 0
        self.hearts = 3
        self.stage = 0
        self.panel = None
        self.shock_age = None
        self.restore_age = None
        self.match = None
        self.house_record = False
        self.invited = False
        self.transition_capture = False
        self.handoff_at = None
        self.dialogue = None
        self.dialogue_at = None
        self.has_torch = False
        self.torch_on = False
        self.door_time = None
        self.door_amount = 0
        self.rat.motion.clear()
        self.connect_four.trial_offer = 0
        self.connect_four.mara_arrival = float(self.checkpoint_with_mara)
        self.connect_four.mara_clock = 0

    def cut_power(self):
        self.checkpoint_with_mara = (self.seated_table is self.connect_four and self.mode in ('sit','table'))
        self.checkpoint = replace(self.camera,y=1.66)
        if self.checkpoint_with_mara:
            seat_x,_,seat_z,seat_yaw,seat_pitch = self.connect_four.seat
            self.checkpoint = Camera(seat_x,1.66,seat_z,seat_yaw,seat_pitch)
            self.camera = replace(self.checkpoint)
        hp = self.hearts
        self.reset_incident()
        self.repair_layout = puzzle_layout(self.puzzle_rng,self.worker.level if self.worker else 0)
        if self.worker:
            self.hearts = hp
            self.worker.close_for_outage()
        if self.mode in ('game','enter','leave','sit','table','stand'):
            self.seated_table = None
            self.standing_from = None
            self.seat_amount = 0
            self.active = None
            self.clear_cabinet_frame()
            self.mode = 'room'
        self.keys.clear()
        self.velocity = (0,0)
        if self.window.focused():
            self.window.capture(True)
        self.audio.play('cut')

    def advance_shift(self,dt):
        if self.security:
            return
        if self.worker:
            if self.hearts and not self.worker.review:
                self.worker.update(dt)
                if self.checkpoint is None and self.worker.clock>=OUTAGES[self.worker.level]:
                    self.cut_power()
            return
        if self.checkpoint is None:
            self.warm_seconds += dt
            if self.warm_seconds>=WARMUP:
                self.cut_power()

    def tick_cabinet(self):
        now = time.monotonic()
        dt = now-self.cabinet_tick
        self.cabinet_tick = now
        if self.security:
            self.online.poll(dt)
        if self.online.screen is None:
            self.advance_shift(dt)

    def play(self):
        self.cabinet_tick = time.monotonic()
        super().play()

    def retry(self):
        if self.security:
            self.security.send('security_retry')
            return
        self.audio.close()
        if self.worker:
            self.restore_worker_checkpoint()
        elif self.checkpoint is not None:
            self.reset_incident()
            self.camera = replace(self.checkpoint)
            self.audio.play('cut')
        else:
            self.hearts = 3
            self.camera = Camera()
        self.exit_activity()
        self.window.capture(self.window.focused())

    def exit_activity(self):
        self.panel = None
        self.shock_age = None
        self.seated_table = self.standing_from = self.active = None
        self.seat_amount = 0
        self.mode = 'room'
        self.keys.clear()
        self.velocity = (0,0)
        self.clear_cabinet_frame()

    def restore_worker_checkpoint(self):
        self.hearts = 3
        self.worker_station = [None,None]
        self.worker.resume_checkpoint()
        if self.checkpoint is None or self.restore_age is not None:
            self.camera = Camera(0,1.66,-2.5,180,0)
        elif self.has_torch and self.door_amount>=.78:
            self.camera = Camera(0,1.66,-26.04,0,-5)
        elif self.has_torch:
            self.camera = Camera(0,1.66,-23.5,0,-3)
        else:
            self.camera = replace(self.checkpoint)
            self.handoff_at = self.dialogue = self.dialogue_at = None
            self.connect_four.trial_offer = 0
        self.dialogue = None

    def allowed(self,x,z):
        if self.worker and z>=1.54:
            return z<EXIT_Z and abs(x)<(.99 if z<2.32 else 2.40) and (z>=2.32 or self.worker.door>.68)
        if z> -24.37:
            return super().allowed(x,z)
        if self.door_amount<.78:
            return False
        if z> -25.46:
            return abs(x)<.57
        if abs(x)>=3.08 or z<=-32.13:
            return False
        return not ((x<-1.92 and -31.61<z<-30.06) or
                    (x>1.96 and -27.23<z<-25.67) or
                    any(panel.blocks(x,z) for panel in PANELS))

    def facing(self,x,z,radius):
        dx,dz = x-self.camera.x,z-self.camera.z
        distance = math.hypot(dx,dz)
        yaw = math.radians(self.camera.yaw)
        return distance<radius and (distance<.12 or
                                    (dx*math.sin(yaw)-dz*math.cos(yaw))>.46*distance)

    def interaction(self):
        if not self.has_torch:
            return 'mara' if self.handoff_at is None and self.facing(BAR_X+.24,BAR_Z,2.18) else None
        if self.door_time is None and self.facing(0,DOOR_Z,2.25):
            return 'door'
        if self.door_amount>.76 and self.stage<len(PANELS):
            panel = PANELS[self.stage]
            _,depth = panel.local(self.camera.x,self.camera.z)
            if depth>.30 and self.facing(panel.x,panel.z,1.75):
                return 'station'
        return None

    def enter(self):
        if self.security:
            self.security.interact()
            return
        if self.worker:
            if self.worker.collect():
                return
            if self.worker.powered and self.mode=='room':
                index = (self.target if self.target is not None else
                         2+self.tables.index(self.table_target) if self.table_target else None)
                if index is not None and any(p.station==index and p.state in ('in','playing','suspicious')
                                             for p in self.worker.patrons):
                    self.worker.message('STATION IN USE',1.7)
                    return
        if not self.worker and self.restore_age is not None and self.restore_age>1.35 and self.mode=='room' and self.target==1 and not self.house_record:
            self.match = MidnightMatch()
            self.mode = 'midnight'
            self.restore_capture = self.window.captured
            self.window.capture(False)
            self.audio.stop('invite')
            self.keys.clear()
            return
        if self.checkpoint is None or (self.restore_age is not None and self.restore_age>1):
            super().enter()
            return
        if self.panel or self.shock_age is not None or self.hearts==0:
            return
        target = self.interaction()
        if target=='mara':
            self.start_handoff()
        elif target=='door':
            self.door_time = self.incident_age
            self.audio.play('rats')
        elif target=='station':
            self.panel = PanelGame(self.stage,self.incident_age,self.repair_layout)
            self.transition_capture = self.window.captured
            self.keys.clear()
            self.velocity = (0,0)
            self.window.capture(False)

    def leave_match(self):
        self.match = None
        self.mode = 'room'
        self.keys.clear()
        if self.restore_capture and self.window.focused():
            self.window.capture(True)

    def start_handoff(self):
        self.handoff_at = self.incident_age
        self.keys.clear()
        self.velocity = (0,0)
        self.set_dialogue(0)

    def set_dialogue(self,index):
        if self.dialogue is not None:
            self.audio.stop(f'mara-{self.dialogue}')
        self.dialogue = index if index<len(DIALOGUE) else None
        self.dialogue_at = self.incident_age
        if self.dialogue is not None:
            self.audio.play(f'mara-{self.dialogue}')

    def close_panel(self):
        self.panel = None
        if self.transition_capture and self.online.screen is None and self.window.focused():
            self.window.capture(True)

    def apply_result(self,result):
        if self.security:
            self.security.panel_result(result)
            return
        if result=='fault':
            self.hearts -= 1
            self.shock_age = 0
            self.audio.play('shock')
            self.keys.clear()
            if not self.hearts:
                self.close_panel()
                self.window.capture(False)
        elif result=='pass':
            self.stage += 1
            self.audio.play('click')
            self.close_panel()
            if self.stage==len(PANELS):
                self.restore_age = 0
                self.audio.play('restore')
        elif result=='step':
            self.audio.play('click')

    def owner_hotkey(self,event):
        available = self.online.screen in (None,'pause') and (
            self.security is None or self.security.state is not None)
        relay_digits = (self.panel is not None and self.panel.index==1 and
                        event[0] in ('down','up') and event[1] in (22,88))
        new_press = relay_digits and event[0]=='down' and not self.owner_shortcut.six_down
        result = self.owner_shortcut.input(event,available)
        if relay_digits and result=='consume':
            if new_press and self.owner_shortcut.count==1:
                self.owner_relay_snapshot = (self.panel,set(self.panel.relays))
            return False
        if result=='open':
            snapshot = getattr(self,'owner_relay_snapshot',None)
            if snapshot and snapshot[0] is self.panel:
                snapshot[0].relays.clear()
                snapshot[0].relays.update(snapshot[1])
            self.owner_relay_snapshot = None
            self.open_owner_menu()
        return bool(result)

    def open_owner_menu(self):
        self.owner_back = self.online.screen
        self.owner_capture = self.window.captured
        self.window.capture(False)
        self.keys.clear()
        self.online.change_screen('owner')

    def owner_action(self,action):
        if self.online.screen!='owner' or not self.owner_shortcut.enabled:
            return
        if action=='owner_resume':
            self.online.change_screen(self.owner_back)
            if self.owner_back is None and self.owner_capture and self.mode=='room' and self.hearts and self.window.focused():
                self.window.capture(True)
            return
        self.online.change_screen(None)
        if self.security:
            proof = owner_proof()
            if proof is not None and self.security.state:
                self.online.send('owner_action',action=action,seed=self.security.state['seed'],proof=proof)
            if self.owner_capture and self.panel is None and self.hearts and self.window.focused():
                self.window.capture(True)
            return
        if self.worker:
            self.worker.run.practice = True
        if action=='owner_checkpoint':
            self.retry()
            return
        if action=='owner_heal':
            self.hearts = 3
            self.shock_age = None
            if self.worker:
                self.worker.flash = 0
                self.worker.message('FULL HEARTS RESTORED',2.4)
        elif action=='owner_win' and self.mode=='midnight':
            self.match.scores[0] = 2
            self.match.winner = 0
            self.house_record = True
        elif action in ('owner_power','owner_win'):
            self.hearts = max(1,self.hearts)
            if self.checkpoint is None:
                self.checkpoint = replace(self.camera,y=1.66)
            self.stage = len(PANELS)
            self.restore_age = 1.5
            self.dialogue = self.handoff_at = None
            self.connect_four.trial_offer = 0
            self.exit_activity()
            if self.worker:
                from worker_shift import QUOTA
                self.worker.resume_checkpoint()
                if action=='owner_win':
                    self.worker.coins = max(QUOTA,self.worker.coins)
                    self.worker.finish_shift()
                else:
                    self.worker.message('POWER ONLINE  /  OUTAGE SKIPPED')
            else:
                self.house_record = action=='owner_win' or self.house_record
        if self.mode=='room' and self.hearts and self.window.focused() and not (self.worker and self.worker.review):
            self.window.capture(True)

    def event(self,event):
        kind = event[0]
        if self.owner_hotkey(event):
            return
        if self.online.screen=='owner' and kind in ('down','up') and event[1]==ESC:
            if kind=='down':
                self.owner_action('owner_resume')
            return
        if kind in ('quit','fullscreen','blur') or self.online.screen is not None:
            return super().event(event)
        if self.mode=='midnight':
            if kind in ('up','down') and event[1]==ESC:
                self.online.event(event)
            elif kind=='down':
                key = event[1]
                if self.match.winner is not None:
                    if key in (ENTER,76):
                        self.leave_match()
                    elif key==R and self.match.winner==1:
                        self.match = MidnightMatch()
                else:
                    self.match.steer(key)
            return
        if not self.hearts:
            if kind=='down' and event[1]==R and self.shock_age is None:
                self.retry()
            elif kind=='down' and event[1]==ESC:
                self.online.pause()
            return
        if self.shock_age is not None:
            return
        if self.worker and self.worker.review:
            if kind=='down' and event[1] in (ENTER,76):
                self.next_worker_level()
            elif kind in ('up','down') and event[1]==ESC:
                self.online.event(event)
            return
        if kind=='down' and event[1] in (ENTER,76) and self.dialogue is not None:
            key = event[1]
            if key not in self.keys:
                self.keys.add(key)
                self.set_dialogue(self.dialogue+1)
            return
        if self.mode=='room' and self.panel is None:
            if kind=='down':
                key = event[1]
                slot = SLOT_KEYS.get(key)
                if self.worker and slot is not None:
                    if self.security:
                        if self.security.state and self.security.state.get('choose_tool') and slot in (BROOM,SIDEARM):
                            self.security.send('assign_partner_tool',tool=slot)
                        else:
                            self.security.send('tool',tool=slot)
                    else:
                        self.worker.select_tool(slot)
                    return
                if self.worker and key==R and self.worker.tool==SIDEARM:
                    if R not in self.keys:
                        self.keys.add(R)
                        if self.security:
                            self.security.send('reload')
                        else:
                            self.worker.reload()
                    return
                if self.has_torch and (key==F_KEY or not self.worker and slot==FLASHLIGHT):
                    if key not in self.keys:
                        self.keys.add(key)
                        if self.security:
                            self.security.send('tool',tool=self.worker.last_combat_tool if self.flashlight_equipped else FLASHLIGHT)
                        elif self.worker:
                            self.worker.toggle_flashlight()
                        else:
                            self.torch_on = not self.torch_on
                        self.audio.play('click')
                    return
            if self.worker and kind=='click' and self.window.captured:
                if self.security:
                    self.security.send('attack')
                else:
                    self.worker.use_tool()
                return
        if self.panel is None:
            return super().event(event)
        panel = self.panel
        result = None
        if kind=='down':
            key = event[1]
            first_press = key not in self.keys
            self.keys.add(key)
            if first_press and key==ESC:
                if self.security:
                    self.security.send('repair_release',panel=panel.index)
                self.close_panel()
            elif first_press:
                result = panel.key(key,self.incident_age)
        elif kind=='up':
            self.keys.discard(event[1])
        elif kind in ('pointer','click'):
            x,y = self.ui_point(*event[1:])
            left,top = panel.origin(*self.ui_size())
            if kind=='click':
                result = panel.click(x-left,y-top,self.incident_age)
            else:
                result = panel.pointer(x-left,y-top,self.incident_age)
        self.apply_result(result)

    def update(self,dt):
        if self.online.screen is not None:
            super().update(dt)
            return
        if self.mode=='midnight':
            result = self.match.update(dt)
            if result=='win':
                self.house_record = True
                self.audio.play('restore')
            elif result:
                self.audio.play('click')
            return
        self.advance_shift(dt)
        if self.security and (self.panel is not None or self.shock_age is not None or not self.hearts or self.worker.review):
            self.online.poll(dt)
        if self.checkpoint is not None:
            self.incident_age += dt
            if not self.security and self.checkpoint_with_mara and self.handoff_at is None and self.incident_age>=.90:
                self.start_handoff()
            if self.dialogue is not None and self.incident_age-self.dialogue_at>=DIALOGUE_TIMEOUT:
                self.set_dialogue(self.dialogue+1)
            if self.shock_age is not None:
                self.shock_age += dt
                if self.shock_age>=.82:
                    self.shock_age = None
                    if self.panel:
                        self.panel.reset(self.incident_age)
            if not self.security and self.handoff_at is not None and not self.has_torch:
                progress = self.incident_age-self.handoff_at
                if progress>=HANDOFF:
                    self.has_torch = True
                    if self.worker:
                        self.worker.message('FLASHLIGHT ADDED  /  3 TO EQUIP',4)
                    self.audio.play('click')
            if self.handoff_at is not None:
                progress = self.incident_age-self.handoff_at
                self.connect_four.trial_offer = smooth(progress/1.09)*(1-smooth((progress-HANDOFF)/.72))
            if self.door_time is not None:
                self.door_amount = smooth((self.incident_age-self.door_time)/1.16)
            if self.restore_age is not None:
                if not self.security:
                    self.restore_age += dt
                if self.restore_age>2.1 and not self.invited:
                    self.invited = True
                    if self.worker:
                        self.worker.message('POWER RESTORED  /  ARCADE REOPENED')
                    else:
                        self.audio.play('invite')
        actor = self.connect_four
        if self.seated_table is actor:
            actor.mara_arrival = 1
        elif self.handoff_at is None or self.has_torch:
            actor.mara_arrival = max(0,actor.mara_arrival-dt*1.4)
        worker_opponent = self.worker and any(p.station==3 and p.state=='playing' for p in self.worker.patrons)
        actor.trial_work = self.seated_table is not actor and not worker_opponent
        actor.mara_clock += dt
        handing_over = self.handoff_at is not None and not self.has_torch
        if self.panel is None and self.shock_age is None and self.hearts and not handing_over and not (self.worker and self.worker.review):
            super().update(dt)

    def entry_is_locked(self):
        return self.worker is None

    def world_details(self):
        visible_shift = self.worker and self.online.screen not in ('edition','title','intro')
        self.room.sliding_doors(self.worker.door if visible_shift else 0)
        if visible_shift:
            self.worker.draw(self.d)

    @property
    def flashlight_equipped(self):
        return self.has_torch and (self.worker.tool==FLASHLIGHT if self.worker else self.torch_on)

    def draw_breaker_indicators(self):
        state = self.security.state if self.security else None
        self.service.indicators(self.stage,done=state['done'] if state else None,
                                locks=state['locks'] if state else None)

    def draw_held_item(self):
        if self.mode!='room' or self.panel is not None or self.online.screen is not None:
            return
        if self.worker and self.worker.review:
            return
        if self.flashlight_equipped:
            sway = math.sin(self.step_phase)*min(.012,math.hypot(*self.velocity)*.004)
            self.view_hands.flashlight(self.service,sway,left=False)
        elif self.worker:
            self.worker.view_tool(self.d,self.view_hands)

    def scene(self,camera,aspect,fov):
        gl = self.gl
        if self.worker and self.worker.gunshot and self.mode=='room':
            kick = .65*(self.worker.gunshot/.23)**4
            camera = replace(camera,pitch=min(78,camera.pitch+kick))
        if self.checkpoint is None or self.online.screen in ('edition','title','intro') or (self.restore_age is not None and self.restore_age>=1.35):
            super().scene(camera,aspect,fov)
            gl.Disable(3042)
            gl.Enable(2929)
            gl.CallList(self.service.geometry)
            self.service.door(self.door_amount)
            self.draw_breaker_indicators()
            self.draw_held_item()
            gl.Disable(2929)
            return
        gl.MatrixMode(5889)
        gl.LoadIdentity()
        half = .08*math.tan(math.radians(fov)/2)
        gl.Frustum(-half*aspect,half*aspect,-half,half,.08,55)
        gl.MatrixMode(5888)
        gl.LoadIdentity()
        gl.Rotatef(-camera.pitch,1,0,0)
        gl.Rotatef(camera.yaw,0,1,0)
        gl.Translatef(-camera.x,-camera.y,-camera.z)
        gl.Enable(2929)
        fade = smooth((self.restore_age or 0)/1.35)
        peer_light = self.security.state.get('partner_light') if self.security and self.security.state else None
        self.light.begin(camera,self.flashlight_equipped,self.stage,fade,
                         smooth((self.incident_age-.3)/1.9),peer=peer_light)
        gl.CallList(self.room.static)
        if math.cos(math.radians(camera.yaw))<.65:
            self.street.draw_opaque(self.elapsed)
        self.draw_tables(camera)
        self.world_details()
        gl.CallList(self.service.geometry)
        self.service.door(self.door_amount)
        hand = self.connect_four.trial_torch
        if self.connect_four.trial_offer>.17 and not self.has_torch and hand is not None:
            self.service.torch(BAR_X+hand[0],hand[1],BAR_Z+hand[2],pitch=81)
        self.draw_rat()
        if self.security:
            gl.BindTexture(3553,self.d.white)
            self.online.world()
        self.draw_breaker_indicators()
        gl.BindTexture(3553,self.d.white)
        self.draw_held_item()
        self.light.end()
        if fade>.65:
            self.cabinet_screens()
        gl.Disable(2929)

    def draw_rat(self):
        if self.door_time is None or self.camera.z> -22:
            return
        time_in_room = self.incident_age-self.door_time
        if .72<time_in_room<3.1:
            course = smooth((time_in_room-.72)/2.38)
            self.gl.BindTexture(3553,self.d.white)
            self.rat.draw('rat',1.55-4.1*course,-26.05-.54*course,-98,'run',time_in_room*3.1)
        elif self.stage<1 and self.camera.z< -26:
            self.gl.BindTexture(3553,self.d.white)
            self.rat.draw('rat',-2.95,-29.7,10,'idle',self.incident_age*.67)

    def hud(self,w,h):
        if self.checkpoint is None:
            super().hud(w,h,prompt_lift=52 if self.worker else 0,show_brand=not self.worker)
            return
        if self.restore_age is not None and self.restore_age>=1.35:
            if self.worker:
                super().hud(w,h,prompt_lift=52,show_brand=False)
            else:
                self.restored_hud(w,h)
            return
        gl,d = self.gl,self.d
        gl.Enable(3042)
        gl.BlendFunc(770,771)
        status_y = 103 if self.worker else 30
        d.rect(34,status_y,245,72,rgb('11121d',.94))
        d.rect(34,status_y,3,72,MINT if self.restore_age is not None else AMBER)
        d.words('POWER RESTORED' if self.restore_age is not None else 'AFTER HOURS / BLACKOUT',
                51,status_y+13,1.52,MINT if self.restore_age is not None else PAPER)
        if not self.worker or self.panel:
            draw_hearts(d,51,status_y+44,self.hearts,.77)
        else:
            d.words('BACK ROOM REPAIRS',51,status_y+45,1.12,MINT)
        d.words(f'{self.stage}/3 SYSTEMS',251,status_y+45,1.23,MINT,align='right')
        if not (self.panel or not self.hearts or self.shock_age is not None):
            if self.restore_age is not None:
                line = 'POWER RESTORED / THE ARCADE IS OPEN' if self.restore_age<7.0 else None
            elif self.security and self.security.state:
                state = self.security.state
                index = self.security.panel_target(include_busy=True)
                if not state['flash_taken']:
                    line = 'E / TALK TO MARA' if self.facing(BAR_X+.24,BAR_Z,2.18) else 'ONE GUARD MUST PICK UP THE FLASHLIGHT'
                elif not state['door']:
                    line = 'E / OPEN SERVICE DOOR' if self.facing(0,DOOR_Z,2.25) else 'FIND THE SERVICE DOOR'
                elif index is not None:
                    line = 'PARTNER IS USING '+LABELS[index] if state['locks'][index] is not None else 'E / '+LABELS[index]
                else:
                    line = 'REPAIR ANY AVAILABLE BREAKER'
            elif self.handoff_at is None:
                line = 'E / TALK TO MARA' if self.interaction()=='mara' else 'FIND MARA AT THE SNACK BAR'
            elif not self.has_torch:
                line = None
            elif self.door_time is None:
                line = 'E / OPEN SERVICE DOOR' if self.interaction()=='door' else 'FIND THE SERVICE DOOR BEHIND THE LOUNGE'
            else:
                line = 'E / '+LABELS[self.stage] if self.interaction()=='station' else 'CHECK '+LABELS[self.stage]
            if line:
                offset = 52 if self.worker or self.has_torch else 0
                d.rect(w/2-308,h-95-offset,616,59,rgb('11121d',.94))
                d.words(line,w/2,h-77-offset,1.72,PAPER,align='center')
                if self.has_torch:
                    d.words('3  FLASHLIGHT   /   ESC  PAUSE',w/2,h-53-offset,1.13,MINT,align='center')
            if self.window.captured:
                d.rect(w/2-5,h/2,10,1,PAPER)
                d.rect(w/2,h/2-5,1,10,PAPER)
        gl.Disable(3042)

    def restored_hud(self,w,h):
        if self.target==1 and not self.house_record:
            super().hud(w,h,cabinet_title='MIDNIGHT RUN',cabinet_action='E  /  CHALLENGE MARA')
        else:
            super().hud(w,h)
        d = self.d
        if self.house_record:
            d.rect(w-282,91,240,32,rgb('21212b',.96))
            d.words('MIDNIGHT RUN / HOUSE RECORD',w-53,102,1.18,AMBER,align='right')
        elif self.target!=1:
            d.rect(38,91,336,47,rgb('21212b',.96))
            d.words('MIDNIGHT RUN UNLOCKED',51,101,1.46,AMBER)
            d.words('CHALLENGE MARA AT THE TRON CABINET',51,120,1.19,PAPER)

    def subtitle(self,w,h,y):
        d = self.d
        d.rect(w/2-308,y,616,59,rgb('11121d',.96))
        d.rect(w/2-308,y,3,59,MINT)
        d.words('MARA / '+DIALOGUE[self.dialogue],w/2,y+13,1.72,PAPER,align='center')
        d.words('ENTER  NEXT',w/2,y+37,1.15,MINT,align='center')

    def render(self,width,height):
        if self.mode=='midnight':
            self.gl.Viewport(0,0,width,height)
            w,h = self.ui_size()
            self.ortho(w,h)
            self.gl.Disable(2929)
            self.gl.Disable(3042)
            self.match.draw(self.d,w,h)
            if self.online.screen is not None:
                self.online.draw_menu(w,h)
            return
        super().render(width,height)
        if self.online.screen is not None:
            return
        w,h = self.ui_size()
        self.ortho(w,h)
        gl,d = self.gl,self.d
        gl.Enable(3042)
        gl.BlendFunc(770,771)
        state = self.security.state if self.security else None
        if state and state.get('choose_tool') and self.mode=='room' and self.panel is None:
            d.rect(w/2-201,46,402,43,rgb('161526',.96))
            d.words('PARTNER RETURNED / GIVE THEM A TOOL',w/2,53,1.2,MINT,align='center')
            d.words('1  BROOM        2  SIDEARM',w/2,71,1.3,PAPER,align='center')
        if self.worker and self.hearts and self.panel is None and not self.worker.review:
            self.worker.hud(d,w,h,self.hearts)
        elif self.has_torch and self.hearts and self.panel is None and self.mode=='room':
            flashlight_slot(d,w,h,self.flashlight_equipped)
        if self.panel and self.shock_age is None:
            d.rect(0,0,w,h,rgb('090b16',.74))
            self.panel.draw(d,w,h,self.incident_age)
        elif self.shock_age is not None:
            self.shock(w,h)
        elif not self.hearts:
            d.rect(0,0,w,h,rgb('0c0913',.97))
            d.rect(w*.5-245,h*.41-51,490,2,RED)
            d.words('SIGNAL LOST',w/2,h*.41,5.5,PAPER,align='center')
            from_cut = self.checkpoint is not None and self.restore_age is None
            label = 'R / CONTINUE FROM CHECKPOINT' if self.worker else 'R / RETRY FROM THE POWER CUT' if from_cut else 'R / RETRY'
            d.words(label,
                    w/2,h*.56,2,AMBER,align='center')
            d.words('ESC / PAUSE',w/2,h*.66,1.4,PAPER,align='center')
        if self.dialogue is not None and self.hearts and self.shock_age is None and not (self.worker and self.worker.review):
            self.subtitle(w,h,h-(221 if self.worker or self.has_torch else 172) if self.panel is None else 24)
        if self.worker:
            if self.worker.review:
                self.worker.summary(d,w,h)
            else:
                self.worker.timer_hud(d)
        gl.Disable(3042)

    def shock(self,w,h):
        d = self.d
        t = self.shock_age
        fade = 1-smooth(t/.68)
        glow = rgb('fb8142',.52*fade)
        for offset in range(4):
            across = offset<2
            length = w if across else h
            edge = (h if across else w) if offset%2 else 0
            inward = -1 if offset%2 else 1
            for i in range(16):
                distance = i*length/16
                next_distance = (i+1)*length/16
                a = edge+inward*(3+abs(math.sin(i*4.13+offset))*34)
                b = edge+inward*(3+abs(math.sin((i+1)*4.13+offset))*34)
                if across:
                    points = ((distance,-a,0),(next_distance,-b,0),
                              (next_distance,-b-2,0),(distance,-a-2,0))
                else:
                    points = ((a,-distance,0),(b,-next_distance,0),
                              (b+2,-next_distance,0),(a+2,-distance,0))
                d.poly(points,glow)
        if t<.20:
            spark = rgb('ffe7ae',.88*(1-t/.20))
            for x,y,bw,bh in ((0,0,w,3),(0,h-3,w,3),(0,0,3,h),(w-3,0,3,h)):
                d.rect(x,y,bw,bh,spark)
        d.rect(w/2-188,h*.47,376,92,rgb('140b16',.97))
        d.rect(w/2-188,h*.47,376,3,RED)
        d.words('LIVE CONTACT',w/2,h*.47+21,3.1,PAPER,align='center')
        d.words(f'{self.hearts} HEARTS REMAIN',w/2,h*.47+60,1.47,AMBER,align='center')


def main():
    from original_mode import OriginalArcade
    if sys.platform=='win32':
        from multiplayer.windows import WindowsWindow
        window = WindowsWindow()
    else:
        window = MacWindow()
    trial = original = None
    try:
        gl = GL()
        trial = Trial(window,gl)
        while True:
            trial.running = True
            trial.next_mode = None
            trial.run()
            if trial.next_mode!='original':
                break
            trial.audio.close()
            if original is None:
                original = OriginalArcade(window,gl)
            original.running = True
            original.return_to_modes = False
            original.online.title()
            original.run()
            if not original.return_to_modes:
                break
            trial.online.change_screen('edition')
    finally:
        if trial is not None:
            trial.audio.close()
            trial.online.close()
        if original is not None:
            original.online.close()
        window.close()


if __name__=='__main__':
    main()
