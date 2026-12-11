"""Read the shared Security shift and route local interactions to its host."""
from dataclasses import replace
import math
from random import Random
from time import monotonic

from arcade import Camera
from service_panels import PanelGame, puzzle_layout
from service_room import PANELS
from worker_shift import FLASHLIGHT, Patron, StolenCash, WorkerShift
from .link import Link


class SecurityLink(Link):
    settings_files = ('security.json',)


class SecurityClient:
    def __init__(self,trial):
        self.t = trial
        self.state = None
        self.seed = None
        self.sound_sequence = None
        self.last_packet = None
        self.pose_owner = None
        self.opened_panel = None
        self.attack_started = -10

    def attack_age(self):
        return monotonic()-self.attack_started

    def view(self,packet):
        state = packet.get('security')
        if state is None:
            return
        t = self.t
        self.state = state
        if t.worker is None:
            t.worker = WorkerShift(t)
            t.worker_station = [None,None]
        worker = t.worker
        round_changed = self.seed!=state['seed']
        if round_changed:
            self.seed = state['seed']
            t.repair_layout = puzzle_layout(Random(self.seed),state['level'])
            t.checkpoint = None
            t.reset_incident()
            worker.actors.motion.clear()
            self.opened_panel = None
        worker.level = state['level']
        worker.clock = state['clock']
        if 'run' in state:
            worker.run.sync(state['run'])
        worker.assigned_tool = None if state.get('solo') else state['operator']['role']
        if state['operator']['tool'] != FLASHLIGHT:
            worker.last_combat_tool = state['operator']['tool']
        worker.door = state['entrance']
        old = {p.id:p for p in worker.patrons} if not round_changed else {}
        worker.patrons = [Patron(**p) for p in state['patrons']]
        looks = state.get('expanded_looks', {})
        for p in worker.patrons:
            p.disguise = looks.get(str(p.id), p.disguise)
            if p.id not in old:
                continue
            prior = old[p.id]
            p.yaw = prior.yaw+(p.yaw-prior.yaw+180)%360-180
        worker.drops = [StolenCash(**cash) for cash in state['cash']]
        worker.coins,worker.review = state['coins'],state['review']
        worker.handled,worker.missed,worker.threats,worker.sales=state['scores']
        worker.notice = state['notice'] if state['started'] else 'WAITING FOR YOUR SECURITY PARTNER'
        worker.notice_left = 1
        for field in ('tool','ammo','swing','reload_left','gunshot','hitmark','flash'):
            setattr(worker,field,state['operator'][field])
        old_health = t.hearts
        t.hearts = state['operator']['hearts']
        if old_health and not t.hearts:
            t.window.capture(False)
            t.keys.clear()
        t.stage = len(state['done'])
        if state['outage'] and t.checkpoint is None:
            t.checkpoint = replace(t.camera,y=1.66)
            t.incident_age = 0
            t.target = t.table_target = None
        t.restore_age = state['restore_age']
        if t.mode in ('game','enter') and (not t.hearts or not worker.powered or worker.review):
            t.exit_activity()
        if state['door'] and t.door_time is None:
            t.door_time = t.incident_age
        if not state['door']:
            t.door_time = None
            t.door_amount = 0
        if state['flash'] and not t.has_torch:
            t.handoff_at = t.incident_age-2
            worker.notice = 'FLASHLIGHT ADDED  /  3 TO EQUIP'
            t.audio.play('mara-0')
        t.has_torch = state['flash']
        own_panel = next((i for i,owner in enumerate(state['locks']) if owner==state['you']),None)
        if own_panel is not None and own_panel!=self.opened_panel and not t.panel and t.hearts:
            t.panel = PanelGame(own_panel,t.incident_age,t.repair_layout)
            t.transition_capture = t.window.captured
            t.keys.clear()
            t.velocity = (0,0)
            t.window.capture(False)
        if own_panel is None and t.panel:
            t.close_panel()
        self.opened_panel = own_panel
        sounds = state.get('sounds',())
        if self.sound_sequence is None:
            self.sound_sequence = max((i for i,_ in sounds),default=0)
        for i,name in sounds:
            if i>self.sound_sequence and name in t.audio.effects:
                t.audio.play(name)
            self.sound_sequence = max(i,self.sound_sequence)

    def send(self,kind,**fields):
        t = self.t
        c = t.camera
        if kind=='attack' and t.worker and self.state and self.state.get('started'):
            w = t.worker
            from worker_shift import BROOM
            if (w.tool!=FLASHLIGHT and (w.tool==BROOM or w.ammo) and not w.swing
                    and not w.reload_left and not w.review and self.attack_age()>.42):
                self.attack_started = monotonic()
        t.online.send('pose',pose=[c.x,c.y,c.z,c.yaw,c.pitch])
        t.online.send(kind,**fields)

    def panel_target(self,include_busy=False):
        t = self.t
        state = self.state
        if not state or t.door_amount<.76:
            return None
        targets = []
        for i,breaker in enumerate(PANELS):
            if i in state['done'] or (not include_busy and state['locks'][i] is not None):
                continue
            _,depth = breaker.local(t.camera.x,t.camera.z)
            if depth>.3 and t.facing(breaker.x,breaker.z,1.75):
                targets.append((math.hypot(breaker.x-t.camera.x,breaker.z-t.camera.z),i))
        return min(targets)[1] if targets else None

    def interact(self):
        t = self.t
        state = self.state
        if not state or not t.hearts:
            return
        if not state['started']:
            return
        if state['outage'] and state['restore_age'] is None:
            if t.panel or t.shock_age:
                return
            if not state['flash_taken'] and t.facing(5.71,-19.105,2.18):
                self.send('flashlight')
            elif not state['door'] and t.facing(0,-24.93,2.25):
                self.send('door')
            else:
                index = self.panel_target(include_busy=True)
                if index is not None:
                    self.send('repair_claim',panel=index)
                else:
                    self.send('collect')
        else:
            self.send('collect')
            if t.target==0 or (t.target==1 and state.get('solo')):
                t.enter_cabinet()
            elif t.target is not None or t.table_target is not None:
                t.online.request_station()

    def panel_result(self,result):
        t = self.t
        if not t.panel:
            return
        index = t.panel.index
        if result=='fault':
            self.send('repair_fault',panel=index)
            t.shock_age = 0
            t.audio.play('shock')
            t.keys.clear()
        elif result=='pass':
            self.send('repair_pass',panel=index)
            t.close_panel()
        elif result=='step':
            t.audio.play('click')
