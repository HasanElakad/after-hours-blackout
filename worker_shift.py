"""Customers, theft, anomalies and scoring for the arcade's worker shift."""
from dataclasses import dataclass
import math
from random import Random

from arcade import CABINETS, rgb, smooth
from multiplayer.avatars import Avatars, CharacterMesh
from disguises import DISGUISES
from pursuit import line_clear, route_to
from sidearm_view import draw_sidearm
from speedrun import RunTimer, format_time
from worker_hud import hearts as draw_hearts, hotbar, magazine_meter

QUOTA = 10
EXIT_Z = 5.14
ENTER = (0,1.58)
SPAWN = (0,4.85)
LEVEL_NAMES = ('OPENING SHIFT','EVENING RUSH','CLOSING TIME')
# New customers arrive right away. One outage per level must be repaired.
OUTAGES = (28,22,17)
ARRIVALS = (5.7,4.6,3.45)
BROOM, SIDEARM, FLASHLIGHT = 0,1,2
MAGAZINE = 3
RELOAD_TIME = 1.12
CREATURE_HITS = 5
KNOCK_TIME = .69
INK = rgb('11131e',.95)
MINT = rgb('8ce8ce')
GOLD = rgb('ffcc83')
RED = rgb('f27a78')
PAPER = rgb('f9e9da')
MUTED = rgb('aaa6bf')


@dataclass(frozen=True)
class Station:
    route: tuple
    yaw: float
    seat_height: float = 0


CABINET_SPOTS = tuple((c.world(0,0,1.34)[0],c.world(0,0,1.34)[2]) for c in CABINETS)
STATIONS = (
    Station(((0,-2.6),(-1.5,-3.7),CABINET_SPOTS[0]),CABINETS[0].yaw+180),
    Station(((0,-2.6),(1.5,-3.7),CABINET_SPOTS[1]),CABINETS[1].yaw+180),
    Station(((0,-3),(0,-10),(0,-13.5),(0,-14.53)),180,.024),
    Station(((0,-3),(0,-10),(2.0,-12.9),(4.3,-15.4),(5.11,-17.35),(5.11,-18.219)),180,.29),
)


@dataclass
class Patron:
    id: int
    model: str
    station: int
    kind: str
    x: float = SPAWN[0]
    z: float = SPAWN[1]
    yaw: float = 180
    state: str = 'in'
    route: tuple = ()
    elapsed: float = 0
    gait: float = 0
    health: int = CREATURE_HITS
    disguise: str | None = None
    knock: tuple = (0,0)
    announced: bool = False
    hit: float = 0
    repath: float = 0
    target: tuple | None = None
    windup: float = 0
    recover: float = 0

    def set_state(self,state,route=()):
        self.state,self.route,self.elapsed = state,route,0

    def walk(self,dt,speed):
        remaining = speed*dt
        while self.route and remaining>0:
            tx,tz = self.route[0]
            distance = math.hypot(tx-self.x,tz-self.z)
            if distance>1e-6:
                desired = math.degrees(math.atan2(tx-self.x,tz-self.z))
                self.turn(desired,dt)
            travelled = min(distance,remaining)
            if distance:
                self.x += (tx-self.x)*travelled/distance
                self.z += (tz-self.z)*travelled/distance
            self.gait += travelled
            remaining -= travelled
            if travelled>=distance:
                self.route = self.route[1:]
        return not self.route

    def turn(self,yaw,dt):
        angle = (yaw-self.yaw+180)%360-180
        self.yaw += angle*(1-math.exp(-dt*14))


@dataclass
class StolenCash:
    x: float
    z: float
    vx: float
    vz: float
    age: float = 0

    def update(self,dt,allowed):
        self.age += dt
        x,z = self.x+self.vx*dt,self.z+self.vz*dt
        if allowed(x,z):
            self.x,self.z = x,z
        drag = math.exp(-dt*8)
        self.vx *= drag
        self.vz *= drag

    @property
    def ready(self):
        return self.age>=.48

    @property
    def height(self):
        flight = min(1,self.age/.48)
        return .24 + .68*(1-flight)**2 + math.sin(self.age*4.2)*.04*smooth(flight)


class WorkerShift:
    def __init__(self,game,*,render=True):
        self.game = game
        self.actors = Avatars(game.gl)
        self.disguise_rng = Random()
        self.disguise_deck = []
        self.last_disguise = None
        if render:
            self.actors.meshes['mimic'] = CharacterMesh('mimic')
            self.broom_mesh = game.gl.GenLists(1)
            game.gl.NewList(self.broom_mesh,4864)
            self.draw_broom(game.d)
            game.gl.EndList()
        self.assigned_tool = None
        self.level = 0
        self.run = RunTimer()
        self.begin_level()

    def begin_level(self):
        self.rng = Random(8147+self.level)
        self.clock = 0
        self.next_arrival = .6
        self.serial = 0
        self.patrons = []
        self.coins = 0
        self.tool = BROOM if self.assigned_tool is None else self.assigned_tool
        self.last_combat_tool = self.tool
        self.swing = 0
        self.gunshot = 0
        self.ammo = MAGAZINE
        self.reload_left = 0
        self.hitmark = 0
        self.alarm_due = 0
        self.door = 0
        self.drops = []
        self.notice = ''
        self.notice_left = 0
        self.flash = 0
        self.review = False
        self.handled = self.missed = self.threats = self.sales = 0
        self.actors.motion.clear()
        self.message('SHIFT OPEN  /  EARN TEN COINS',5)

    @property
    def powered(self):
        return self.game.checkpoint is None or self.game.restore_age is not None

    @property
    def danger(self):
        return any(p.state in ('transform','hunter') for p in self.patrons)

    @property
    def thieves(self):
        return (p for p in self.patrons if p.state=='flee')

    def message(self,text,duration=3.6):
        self.notice,self.notice_left = text,duration

    def spawn(self):
        busy = {p.station for p in self.patrons if p.state in ('in','playing','suspicious')}
        free = [i for i in range(len(STATIONS)) if i not in busy and not self.game.station_busy(i)]
        if not free:
            return
        serial = self.serial+1
        remainder = serial%(7-self.level)
        kind = 'mimic' if serial>=5 and (remainder==1 or serial==5) else 'thief' if remainder==3 and self.coins else 'normal'
        station = free[(serial-1)%len(free)]
        p = Patron(serial,self.rng.choice(('jade','rose','gold')),station,kind)
        route = STATIONS[station].route
        if kind=='mimic' and station>=2:
            route = route[:-1]
        p.route = (ENTER,(0,-.25))+route
        if kind=='mimic':
            p.disguise = self.next_disguise()
        self.serial = serial
        self.patrons.append(p)

    def next_disguise(self):
        if not self.disguise_deck:
            self.disguise_deck = self.disguise_rng.sample(DISGUISES,len(DISGUISES))
            if self.disguise_deck[-1]==self.last_disguise:
                self.disguise_deck[0],self.disguise_deck[-1] = self.disguise_deck[-1],self.disguise_deck[0]
        self.last_disguise = self.disguise_deck.pop()
        return self.last_disguise

    def close_for_outage(self):
        for patron in self.patrons:
            if patron.state in ('in','playing','suspicious','transform','hunter'):
                self.send_out(patron)
        self.message('POWER DOWN  /  CUSTOMERS ARE LEAVING',6)

    def resume_checkpoint(self):
        self.patrons.clear()
        self.actors.motion.clear()
        self.next_arrival = self.clock+.8
        self.swing = self.gunshot = self.hitmark = self.flash = self.reload_left = 0
        self.ammo = MAGAZINE
        self.message('CHECKPOINT RESTORED  /  KEEP THE SHIFT GOING',4)

    def send_out(self,p,state='out'):
        route = STATIONS[p.station].route
        if p.state=='in':
            passed = 2+len(route)-len(p.route)
            waypoints = ((0,-.25),)+route[:max(0,passed-2)] if p.z<0 else ()
        else:
            waypoints = ((0,-.25),)+route[:-1]
        p.set_state(state,tuple(reversed(waypoints))+(ENTER,SPAWN,(0,EXIT_Z+.2)))

    def evacuate(self,revealed):
        for patron in self.patrons:
            if patron is revealed:
                continue
            if patron.state in ('in','playing','suspicious'):
                self.send_out(patron,'panic')
            elif patron.state=='out':
                patron.set_state('panic',patron.route)
        self.message('ANOMALY REVEALED  /  PATRONS EVACUATING',3.3)


    def update(self,dt):
        if self.review:
            return
        if not getattr(self.game,'authority',False):
            self.swing = max(0,self.swing-dt)
            self.gunshot = max(0,self.gunshot-dt)
            if self.reload_left:
                self.reload_left = max(0,self.reload_left-dt)
                if not self.reload_left:
                    self.ammo = MAGAZINE
            self.hitmark = max(0,self.hitmark-dt)
            self.flash = max(0,self.flash-dt)
        self.notice_left = max(0,self.notice_left-dt)
        self.clock += dt
        near_door = any(.72<p.z<5.6 and abs(p.x)<1.4 for p in self.patrons)
        camera = self.game.camera
        near_door |= -.02<camera.z<3.05 and abs(camera.x)<1.23
        self.door += ((1 if near_door else 0)-self.door)*(1-math.exp(-dt*7))
        if self.powered and not self.danger and self.clock>=self.next_arrival:
            before = self.serial
            self.spawn()
            self.next_arrival = self.clock+(ARRIVALS[self.level]+self.rng.uniform(-.65,.5) if self.serial!=before else .75)
        for patron in self.patrons[:]:
            self.move_patron(patron,dt)
        for cash in self.drops:
            cash.update(dt,self.game.allowed)
        if self.game.mode=='room' and any(cash.ready and math.hypot(cash.x-camera.x,cash.z-camera.z)<.53
                                         for cash in self.drops):
            self.collect()
        if self.clock>=self.alarm_due and any(self.thieves):
            self.game.audio.play('theft-pulse')
            self.alarm_due = self.clock+2.8
        if self.coins>=QUOTA and self.game.restore_age is not None and not self.review and self.game.mode=='room' and self.game.hearts>0 and not any(self.thieves) and not self.drops:
            self.finish_shift()
            self.game.keys.clear()
            self.game.velocity = (0,0)
            self.game.audio.play('restore')
            self.game.window.capture(False)

    def finish_shift(self):
        self.run.finish_shift(self.level, self.level == len(LEVEL_NAMES)-1)
        self.review = True

    def move_patron(self,p,dt):
        p.elapsed += dt
        p.hit = max(0,p.hit-dt)
        if p.state in ('in','out','flee','panic'):
            prior = p.z
            speeds = {'flee':3.0+.37*self.level,'panic':3.35+.22*self.level}
            speed = speeds.get(p.state,2.65 if not self.powered else 2.0+self.level*.19)
            arrived = p.walk(dt,speed)
            if p.state=='in':
                if prior>1.95>=p.z and not p.announced:
                    self.game.audio.play('doorbell')
                    p.announced = True
                if arrived:
                    p.set_state('suspicious' if p.kind=='mimic' else 'playing')
            elif p.state=='flee' and (p.z>=EXIT_Z or arrived):
                self.coins = max(0,self.coins-1)
                self.missed += 1
                self.message('THIEF ESCAPED  /  -1 COIN')
                self.remove(p)
            elif arrived:
                self.remove(p)
        elif p.state in ('playing','suspicious'):
            p.turn(STATIONS[p.station].yaw,dt)
            if p.state=='suspicious' and p.elapsed>=7.5-self.level*1.3:
                p.set_state('transform')
                self.game.audio.play('morph')
                self.message('ANOMALY REVEALED  /  2 SIDEARM',3.3)
            elif p.state=='playing':
                self.game.customer_game(p,dt)
                if p.elapsed>=5.2-self.level*.55:
                    self.complete_visit(p)
        elif p.state=='transform':
            if p.elapsed-dt<.27<=p.elapsed:
                self.evacuate(p)
            if p.elapsed>.56:
                p.set_state('hunter')
        elif p.state=='hunter':
            self.hunt(p,dt)
        elif p.state=='stunned' and p.elapsed>.65:
            self.remove(p)
        elif p.state=='knocked':
            self.advance_knockback(p,dt)

    def advance_knockback(self,p,dt):
        vx,vz = p.knock
        dx,dz = vx*dt,vz*dt
        if self.game.allowed(p.x+dx,p.z):
            p.x += dx
        else:
            vx = 0
        if self.game.allowed(p.x,p.z+dz):
            p.z += dz
        else:
            vz = 0
        drag = math.exp(-dt*(3.5 if p.elapsed<KNOCK_TIME else 13))
        p.knock = (vx*drag,vz*drag)
        if .36<p.elapsed<.9 and not self.fall_clear(p,p.yaw):
            for yaw in (p.yaw+65,p.yaw-65,p.yaw+130,p.yaw-130):
                if self.fall_clear(p,yaw):
                    p.turn(yaw,dt)
                    break
        if p.elapsed>3.8:
            self.remove(p)

    def fall_clear(self,p,yaw):
        angle = math.radians(yaw)
        end = p.x-1.08*math.sin(angle),p.z-1.08*math.cos(angle)
        return self.clear_path((p.x,p.z),end)

    def knock_thief(self,patron):
        camera = self.game.camera
        dx,dz = patron.x-camera.x,patron.z-camera.z
        length = max(.001,math.hypot(dx,dz))
        dx,dz = dx/length,dz/length
        patron.knock = (dx*8.45,dz*8.45)
        patron.yaw = math.degrees(math.atan2(-dx,-dz))
        patron.set_state('knocked')
        self.drops.append(StolenCash(patron.x,patron.z,dx*4.5,dz*4.5))
        self.game.audio.play('broom-hit')
        self.message('THIEF DOWN  /  PICK UP THE CASH')

    def complete_visit(self,p):
        if p.kind=='thief' and self.coins:
            self.send_out(p,'flee')
            self.game.audio.play('theft-call')
            self.alarm_due = self.clock+2.6
            self.message('THEFT  /  CHASE WITH THE BROOM',5.3)
        else:
            self.coins += 1
            self.sales += 1
            self.game.audio.play('paid')
            self.message('GAME FINISHED  /  +1 COIN',1.8)
            self.send_out(p)

    def hunt(self,p,dt):
        if hasattr(self.game,'target_for') and not self.game.target_for(p):
            return
        c = self.game.camera
        origin = (p.x,p.z)
        player = (c.x,c.z)
        distance = math.dist(origin,player)
        if p.elapsed>24 or c.z<-24.45:
            p.set_state('stunned')
            self.message('THE ANOMALY RETREATED')
            return
        visible = distance<1.35 and self.clear_path(origin,player)
        if p.windup>0:
            p.windup -= dt
            p.turn(math.degrees(math.atan2(c.x-p.x,c.z-p.z)),dt)
            if p.windup<=0:
                p.recover = .52
                if self.game.mode=='room' and distance<1.12 and visible:
                    p.set_state('stunned')
                    self.damage('THE ANOMALY GOT YOU')
            return
        if p.recover>0:
            p.recover = max(0,p.recover-dt)
        if p.hit>.07:
            return
        if self.game.mode=='room' and distance<.96 and visible and not p.recover:
            p.windup = .32-.045*self.level
            p.route = ()
            self.game.audio.play('lunge')
            return
        if distance<.60 and visible:
            return

        p.repath -= dt
        if p.repath<=0:
            p.repath = .23
            if self.clear_path(origin,player):
                vx,vz = self.game.velocity
                lead = (c.x+vx*.16,c.z+vz*.16)
                p.route = (lead if self.clear_path(origin,lead) else player,)
                p.target = player
            elif p.target is None or math.dist(p.target,player)>.56 or not p.route:
                p.route = route_to(self.game.allowed,origin,player)
                p.target = player
        if p.route:
            p.walk(dt,3.62+.41*self.level)

    def clear_path(self,origin,target):
        return line_clear(self.game.allowed,origin,target)

    def remove(self,p):
        self.patrons.remove(p)
        self.actors.motion.pop((p.model,p.id),None)
        if p.disguise:
            self.actors.motion.pop((p.disguise,p.id),None)
        self.actors.motion.pop(('mimic',p.id),None)

    def collect(self):
        c = self.game.camera
        for drop in self.drops[:]:
            if drop.ready and math.hypot(drop.x-c.x,drop.z-c.z)<.92:
                self.drops.remove(drop)
                self.handled += 1
                self.game.audio.play('paid')
                self.message('CASH RECOVERED  /  COIN SAVED')
                return True
        return False

    def aim(self,maximum,spread):
        c = self.game.camera
        yaw,pitch = math.radians(c.yaw),math.radians(c.pitch)
        fx,fz = math.sin(yaw),-math.cos(yaw)
        targets = []
        for p in self.patrons:
            if p.state in ('stunned','knocked') or p.kind=='ejected':
                continue
            dx,dz = p.x-c.x,p.z-c.z
            along = dx*fx+dz*fz
            offset = abs(dx*fz-dz*fx)
            aim_height = c.y+along*math.tan(pitch)
            top = 2.5 if p.state in ('transform','hunter') else 1.82
            if 0<along<maximum and offset<spread and .22<aim_height<top and self.clear_path((c.x,c.z),(p.x,p.z)):
                targets.append((along,p))
        return min(targets,key=lambda pair:pair[0])[1] if targets else None

    def select_tool(self,tool):
        if self.assigned_tool is not None and tool not in (self.assigned_tool,FLASHLIGHT):
            return
        if tool==FLASHLIGHT and not self.game.has_torch:
            return
        if tool!=self.tool and self.reload_left:
            self.reload_left = 0
            self.game.audio.stop('reload')
        self.tool = tool
        if tool!=FLASHLIGHT:
            self.last_combat_tool = tool

    def toggle_flashlight(self):
        self.select_tool(self.last_combat_tool if self.tool==FLASHLIGHT else FLASHLIGHT)

    def reload(self):
        if self.tool!=SIDEARM or self.ammo==MAGAZINE or self.reload_left or self.review:
            return
        self.reload_left = RELOAD_TIME
        self.gunshot = 0
        self.game.audio.play('reload')

    def use_tool(self):
        if self.swing>0 or self.reload_left or self.review or self.tool==FLASHLIGHT:
            return
        broom = self.tool==BROOM
        if not broom and self.ammo==0:
            self.swing = .18
            self.game.audio.play('dry-fire')
            return
        self.swing = .39 if broom else .42
        self.game.audio.play('broom' if broom else 'blaster')
        if not broom:
            self.ammo -= 1
            self.gunshot = .23
        p = self.aim(1.98 if broom else 11.5,.92 if broom else .40)
        if p is None:
            return
        if broom:
            if p.state=='flee':
                self.knock_thief(p)
            return
        self.hitmark = .21
        if p.kind!='mimic':
            p.kind = 'ejected'
            if p.state not in ('out','flee'):
                self.send_out(p)
            self.damage('WRONG TARGET  /  CUSTOMER HIT')
        else:
            p.health -= 1
            p.hit = .32
            if p.health==0 or p.state not in ('transform','hunter'):
                p.set_state('stunned')
                self.threats += 1
                self.message('ANOMALY STOPPED')
                self.game.audio.play('paid')
            else:
                self.message(f'ANOMALY  /  {p.health} HITS LEFT',1.15)

    def damage(self,message):
        self.game.hearts = max(0,self.game.hearts-1)
        self.flash = .68
        self.game.audio.play('hurt')
        self.message(message,4)
        if not self.game.hearts:
            self.game.keys.clear()
            self.game.window.capture(False)

    def draw(self,d):
        gl = d.gl
        for p in self.patrons:
            if p.state=='stunned' and p.kind!='mimic':
                continue
            creature = p.kind=='mimic' and (p.state in ('hunter','stunned') or p.state=='transform' and p.elapsed>.27)
            seated = p.state=='playing' and p.station>=2
            running = p.state in ('flee','panic') or p.state=='hunter' and bool(p.route) and not p.windup
            moving = p.state in ('in','out','flee') or running
            clip = 'sit' if seated else 'run' if running else 'walk' if moving else 'idle'
            phase = p.gait*.79 if moving else p.elapsed*.62
            if creature:
                if p.state=='stunned':
                    clip,phase = 'death',min(.97,p.elapsed/.66)
                elif p.state=='transform' or p.windup>0 or p.hit:
                    clip = 'attack'
                    phase = min(.96,1-p.windup/.32) if p.windup else (p.elapsed*1.65)%1
            weird = p.kind=='mimic' and not creature
            stretch = (1.04,.86,1) if p.state=='stunned' else (1,1,1)
            if p.state=='transform':
                if creature:
                    rise = smooth((p.elapsed-.27)/.25)
                    stretch = (.82+.18*rise,.77+.23*rise,.86+.14*rise)
                else:
                    tension = smooth(p.elapsed/.27)
                    stretch = (1+.06*tension,1-.10*tension,1+.08*tension)
            height = STATIONS[p.station].seat_height if seated else 0
            tilt = 0
            if p.state=='knocked':
                progress = min(1,p.elapsed/KNOCK_TIME)
                height = math.sin(progress*math.pi)*.56+.105*smooth(progress)
                tilt = -88*smooth(progress/.89)
                clip,phase = ('walk',.2+progress*.56) if progress<.85 else ('idle',.10)
            gl.BindTexture(3553,d.white)
            model = 'mimic' if creature else (p.disguise or DISGUISES[0]) if weird else p.model
            self.actors.draw(model,p.x,p.z,p.yaw,clip,phase,height,identity=p.id,scale=stretch,tilt=tilt)
            if p.state=='flee':
                gl.PushMatrix()
                gl.Translatef(p.x,1.99,p.z)
                gl.Rotatef(-self.game.camera.yaw,0,1,0)
                d.poly(((-.12,.17,0),(.12,.17,0),(0,-.045,0)),GOLD)
                gl.PopMatrix()
        for cash in self.drops:
            self.draw_cash(d,cash)

    def draw_cash(self,d,cash):
        gl = d.gl
        gl.PushMatrix()
        gl.Translatef(cash.x,cash.height,cash.z)
        gl.Rotatef(self.clock*108,0,1,0)
        gl.Rotatef(10*math.sin(cash.age*4),1,0,0)
        for i in range(5):
            d.box(-.142+i*.003,-.033+i*.011,-.079,.284,.009,.158,
                  rgb('9eaf86' if i%2 else '64755e'))
        d.box(-.150,-.037,-.025,.30,.065,.05,rgb('dace9f'))
        d.floor(-.13,.024,-.069,.095,.131,rgb('527365'))
        d.floor(.039,.024,-.069,.089,.131,rgb('527365'))
        d.floor(-.116,.026,-.044,.066,.078,rgb('91b49a'))
        d.floor(.066,.026,-.044,.045,.078,rgb('91b49a'))
        gl.PopMatrix()

    def draw_broom(self,d):
        d.cylinder(0,-.43,0,.018,.73,rgb('aa7956'),20)
        d.cylinder(0,.230,0,.026,.071,rgb('626377'),18,.022)
        d.cylinder(0,.235,0,.028,.009,rgb('a6a398'),18)
        d.rounded_box(-.153,.260,-.049,.306,.051,.099,rgb('65504d'),.019)
        d.rounded_box(-.145,.299,-.043,.290,.021,.087,rgb('413940'),.010)
        fibers = Random(705)
        for row in range(6):
            for tuft in range(27):
                x = -.139+tuft*.0107
                z = -.034+row*.0135
                for strand in range(5):
                    rx = x+fibers.uniform(-.003,.003)
                    rz = z+fibers.uniform(-.004,.004)
                    tip = (rx*1.15+fibers.uniform(-.004,.004),
                           .382+fibers.uniform(-.009,.010),rz*1.3+fibers.uniform(-.004,.004))
                    shade = rgb(fibers.choice(('a58967','b89d76','937653','ceb488','997f61')))
                    d.poly(((rx-.0018,.310,rz),(rx+.0018,.310,rz),
                            (tip[0]+.0006,tip[1],tip[2]),tip),shade)

    def view_tool(self,d,hands):
        gl = d.gl
        gl.PushMatrix()
        gl.LoadIdentity()
        sway = math.sin(self.game.step_phase)*min(.011,math.hypot(*self.game.velocity)*.004)
        preview = getattr(self.game,'security',None)
        elapsed = preview.attack_age() if preview else 1
        if self.tool==BROOM:
            swing = math.sin(math.pi*(max(0,.39-elapsed) if elapsed<.39 else self.swing)/.39)
            origin = (.255-.32*swing,-.235+.095*swing+sway,-.665)
            roll,pitch = -19+76*swing,-24+25*swing
            hands.arm('broom',origin,roll,pitch)
            gl.Translatef(*origin)
            gl.Rotatef(roll,0,0,1)
            gl.Rotatef(pitch,1,0,0)
            gl.CallList(self.broom_mesh)
            hands.grip('broom')
        else:
            progress = 1-self.reload_left/RELOAD_TIME if self.reload_left else None
            shot = max(0,.23-elapsed) if elapsed<.23 else self.gunshot
            draw_sidearm(d,hands,sway,(shot/.23)**4,shot>.174,progress,not self.ammo)
        gl.PopMatrix()

    def timer_hud(self,d):
        d.rect(34,30,168,60,INK)
        d.rect(34,30,3,60,GOLD)
        label = 'PRACTICE TIME' if self.run.practice else 'SECURITY RUN'
        d.words(label,48,41,1.12,MUTED)
        d.words(format_time(self.run.elapsed),47,58,2.53,GOLD)

    def hud(self,d,w,h,hearts):
        x,y = w-283,82
        d.rect(x,y,244,105,INK)
        d.rect(x,y,244,2,GOLD)
        d.words(f'SHIFT {self.level+1}/3',x+13,y+13,1.05,MUTED)
        d.words(LEVEL_NAMES[self.level],x+13,y+29,1.43,PAPER)
        d.words(f'{self.coins:02d}/{QUOTA}',x+230,y+28,2.0,GOLD,align='right')
        for i in range(QUOTA):
            d.rect(x+13+i*22,y+52,19,7,GOLD if i<self.coins else rgb('353244'))
        d.rect(x+13,y+68,218,1,rgb('353244'))
        draw_hearts(d,x+13,y+78,hearts,.82)
        d.words('POWER ONLINE' if self.powered else 'POWER OFFLINE',x+231,y+83,1.12,
                MINT if self.powered else RED,align='right')
        hotbar(d,w,h,self.tool,self.game.has_torch,self.assigned_tool)
        if self.tool==SIDEARM:
            progress = 1-self.reload_left/RELOAD_TIME if self.reload_left else None
            magazine_meter(d,w,h,self.ammo,progress,self.game.has_torch)
        if self.hitmark:
            for ax,ay in ((-10,-10),(6,-10),(-10,6),(6,6)):
                d.rect(w/2+ax,h/2+ay,4,3,PAPER)
        thieves = list(self.thieves)
        if thieves:
            remaining = min(math.hypot(0-p.x,EXIT_Z-p.z) for p in thieves)
            text = f'THEFT  /  EXIT {remaining:.1f} M  /  1 BROOM  /  CLICK TO SWING'
        else:
            text = self.notice if self.notice_left else ''
        if text:
            d.rect(w/2-271,35,542,53,INK)
            d.rect(w/2-271,35,542,4,RED if thieves else GOLD)
            if thieves:
                d.words('THEFT IN PROGRESS',w/2,48,1.64,RED,align='center')
                d.words(text.split(' / ',1)[1],w/2,68,1.18,PAPER,align='center')
            else:
                d.words(text,w/2,56,1.47,PAPER,align='center')
        if self.flash:
            fade = smooth(self.flash/.68)
            shade = rgb('ff656b',.40*fade)
            for x,y,bw,bh in ((0,0,w,16),(0,h-16,w,16),(0,0,16,h),(w-16,0,16,h)):
                d.rect(x,y,bw,bh,shade)

    def summary(self,d,w,h):
        d.rect(0,0,w,h,rgb('0a101a',.87))
        x,y = w/2,h/2
        d.rect(x-285,y-166,570,332,INK)
        d.rect(x-285,y-166,570,3,GOLD)
        d.words('SHIFT COMPLETE' if self.level<2 else 'YOU KEPT THE ARCADE OPEN',
                x,y-128,2.96,GOLD,align='center')
        d.words(f'{self.coins} COINS   /   {self.sales} COMPLETED GAMES',x,y-62,1.77,PAPER,align='center')
        d.words(f'{self.handled} RECOVERED   /   {self.missed} THIEVES ESCAPED',
                x,y-17,1.49,MUTED,align='center')
        d.words(f'{self.threats} ANOMALIES STOPPED',x,y+21,1.49,MINT,align='center')
        if self.run.splits:
            total = self.run.splits[-1]
            shift = total - (self.run.splits[-2] if len(self.run.splits)>1 else 0)
            label = 'FINAL TIME' if self.level==len(LEVEL_NAMES)-1 else 'RUN TIME'
            times = f'SHIFT {format_time(shift)}   /   {label} {format_time(total)}'
            d.words(times,x,y+56,1.62,GOLD,align='center')
        prompt = 'NEXT SHIFT' if self.level<len(LEVEL_NAMES)-1 else 'MAIN MENU'
        d.words('ENTER  /  '+prompt,x,y+113,1.78,PAPER,align='center')
