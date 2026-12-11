"""Private two-player Security room with a shared shift and independent breaker locks."""
import argparse
import asyncio
from collections import deque
from contextlib import suppress
from dataclasses import asdict, dataclass
from hashlib import sha256
from hmac import compare_digest
import json
import math
from pathlib import Path
import secrets
import time
from types import SimpleNamespace

from arcade import Camera
from disguises import LEGACY_DISGUISES
from owner_build import OWNER_FINGERPRINT
from service_room import DOOR_Z, PANELS
from worker_shift import BROOM, EXIT_Z, FLASHLIGHT, MAGAZINE, OUTAGES, QUOTA, SIDEARM, WorkerShift
from .room_base import ArcadeServer, MAX_LINE, RECONNECT_SECONDS, ROOM_LIMIT, Room

BAR = (5.71,-19.105)
TOOLS = ('tool','attack','reload','collect','flashlight','door','repair_claim','repair_release',
         'repair_pass','repair_fault','security_retry','next_shift')
OWNER_ACTIONS = ('owner_power','owner_win','owner_heal','owner_checkpoint')


@dataclass
class Operator:
    role: int
    tool: int
    hearts: int = 3
    ammo: int = MAGAZINE
    swing: float = 0
    reload_left: float = 0
    gunshot: float = 0
    hitmark: float = 0
    flash: float = 0

    def tick(self,dt):
        for field in ('swing','gunshot','hitmark','flash'):
            setattr(self,field,max(0,getattr(self,field)-dt))
        if self.reload_left:
            self.reload_left=max(0,self.reload_left-dt)
            if not self.reload_left:
                self.ammo=MAGAZINE


class ShiftRoom:
    window = SimpleNamespace(capture=lambda enabled:None)
    gl = None
    mode = 'room'
    authority = True
    velocity = (0,0)

    def __init__(self,room,server):
        self.room,self.server = room,server
        self.camera = Camera()
        self.keys = set()
        self.hearts = 3
        self.audio = self
        self.events = deque(maxlen=16)
        self.sequence = 0
        self.host_tool = secrets.randbelow(2)
        self.operator = None
        self.worker = WorkerShift(self,render=False)
        self.connected = set()
        self.returning = None
        self.pause_votes = set()
        self.shared_pause_at = None
        self.started = False
        self.reset_round()

    def reset_round(self):
        self.checkpoint = None
        self.restore_age = None
        self.flash_owner = None
        self.door_open = False
        self.done = set()
        self.locks = [None]*len(PANELS)
        self.seed = secrets.randbelow(1<<31)
        self.worker.begin_level()
        self.worker.next_arrival = .65
        for player in self.room.players:
            role = player.security.role
            player.security = Operator(role,role)

    @property
    def has_torch(self):
        return self.operator is not None and self.flash_owner==self.operator.session

    def play(self,name):
        self.sequence += 1
        only = self.operator.avatar if self.operator and name in ('reload','dry-fire','hurt') else None
        self.events.append((self.sequence,name,only))

    def stop(self,name):
        pass

    def station_busy(self,index):
        return self.room.station=={1:'tron',2:'battleship',3:'connect'}.get(index) and bool(self.room.seated)

    def customer_game(self,patron,dt):
        pass

    def allowed(self,x,z):
        if z>=1.54:
            return z<EXIT_Z and abs(x)<(.99 if z<2.32 else 2.4) and (z>=2.32 or self.worker.door>.6)
        if z < -24.37:
            if not self.door_open:
                return False
            if z> -25.46:
                return abs(x)<.57
            return abs(x)<3.08 and -32.13<z and not (
                x<-1.92 and -31.61<z<-30.06 or x>1.96 and -27.23<z<-25.67
                or any(p.blocks(x,z) for p in PANELS))
        r = .225
        return -9.4<x<9.4 and not any(x+r>left and x-r<right and z+r>back and z-r<front
                                        for left,back,right,front in self.server.obstacles)

    def load(self,player):
        self.operator = player
        self.camera = Camera(*player.pose)
        stats = player.security
        self.hearts = stats.hearts
        for key in ('tool','ammo','swing','reload_left','gunshot','hitmark','flash'):
            setattr(self.worker,key,getattr(stats,key))
        self.worker.assigned_tool = None if self.solo(player) else stats.role

    def save(self):
        stats = self.operator.security
        stats.hearts = self.hearts
        for key in ('tool','ammo','swing','reload_left','gunshot','hitmark','flash'):
            setattr(stats,key,getattr(self.worker,key))
        if not stats.hearts:
            self.release(self.operator)
        self.operator = None

    def target_for(self,patron):
        players = [p for p in self.room.players if p.writer and p.security.hearts and p.pose[2]>=-24.45]
        if not players:
            patron.set_state('stunned')
            self.worker.message('THE ANOMALY RETREATED')
            return False
        player = min(players,key=lambda p:math.hypot(p.pose[0]-patron.x,p.pose[2]-patron.z))
        if getattr(patron,'pursued_session',None)!=player.session:
            patron.pursued_session = player.session
            patron.target = None
            patron.route = ()
            patron.repath = 0
            # An attack already winding up belongs to the previous target.
            patron.windup = 0
        if self.operator is not player:
            if self.operator:
                self.save()
            self.load(player)
        return True

    def release(self,player):
        for i,session in enumerate(self.locks):
            if session==player.session:
                self.locks[i] = None

    def arrive(self,player):
        player.pose = [(-.66,.66)[player.avatar],1.66,-2.5,180,0]
        role = self.host_tool ^ player.avatar
        player.security = Operator(role,role)

    def solo(self,player):
        return self.started and not any(p is not player and p.writer for p in self.room.players)

    def depart(self,player):
        if player in self.room.seated and len(self.room.seated)==2:
            self.room.clear_station()
        self.release(player)
        if self.flash_owner==player.session:
            self.flash_owner = next((p.session for p in self.room.players if p is not player and p.writer),None)

    def tick(self,dt):
        present = [p for p in self.room.players if p.writer]
        connected = {p.session for p in present}
        departed = self.connected-connected
        if departed and len(present)==1 and self.room.match and len(self.room.seated)==2:
            self.room.clear_station()
        if present and self.flash_owner in departed:
            self.flash_owner = present[0].session
        if len(connected)==1:
            self.returning = None
        elif len(connected)==2 and len(self.connected)==1 and self.started:
            self.returning = next(iter(self.connected))
        self.connected = connected
        self.pause_votes.intersection_update(connected)
        now = time.monotonic()
        paused = bool(connected) and self.pause_votes==connected
        if paused:
            if self.shared_pause_at is None:
                self.shared_pause_at = now
            return
        if self.shared_pause_at is not None:
            if self.worker.run.epoch is not None:
                self.worker.run.epoch += now-self.shared_pause_at
            if self.room.match and self.room.paused_at is None:
                self.room.match.shift(now-self.shared_pause_at)
            self.shared_pause_at = None
        if not present or (len(present)<2 and not self.started):
            return
        self.started = True
        self.worker.run.start()
        for p in present:
            p.security.tick(dt)
        living = [p for p in present if p.security.hearts]
        if not living or self.worker.review:
            return
        if self.checkpoint is None and self.worker.clock>=OUTAGES[self.worker.level]:
            self.checkpoint = True
            self.worker.close_for_outage()
            self.room.clear_station()
            self.play('cut')
        if self.restore_age is not None:
            self.restore_age += dt
        self.load(living[0])
        self.worker.update(dt)
        self.save()
        for p in living:
            if p.security.hearts and any(c.ready and math.hypot(c.x-p.pose[0],c.z-p.pose[2])<.53
                                         for c in self.worker.drops):
                self.load(p)
                self.worker.collect()
                self.save()

    def restore_operator(self,player):
        self.room.unseat(player)
        self.release(player)
        role = player.security.role
        equipped = self.flash_owner==player.session and player.security.tool==FLASHLIGHT
        player.security = Operator(role,FLASHLIGHT if equipped else role)
        if self.checkpoint is not None and self.restore_age is None and self.door_open:
            player.pose = [(-.35,.35)[player.avatar],1.66,-26.04,0,-5]
        else:
            player.pose = [(-.66,.66)[player.avatar],1.66,-2.5,180,0]
        self.server.emit(player,{'type':'position','pose':player.pose})

    def owner_action(self,player,message):
        action = message.get('action')
        proof = message.get('proof')
        if not isinstance(proof,str) or len(proof)!=64:
            raise ValueError('Owner authorization required.')
        try:
            digest = sha256(bytes.fromhex(proof)).hexdigest()
        except ValueError:
            raise ValueError('Owner authorization required.') from None
        if not compare_digest(digest, OWNER_FINGERPRINT):
            raise ValueError('Owner authorization required.')
        if action not in OWNER_ACTIONS or message.get('seed')!=self.seed or self.worker.review:
            raise ValueError('That owner action is unavailable in this shift.')
        if not self.started:
            raise ValueError('Wait for your partner.')
        if action=='owner_power' and self.restore_age is not None:
            return

        self.worker.run.practice = True
        if action=='owner_heal':
            player.security.hearts = 3
            player.security.flash = 0
        elif action=='owner_checkpoint':
            self.restore_operator(player)
        else:
            self.checkpoint = True
            self.restore_age = 1.5
            self.done.update(range(len(PANELS)))
            self.locks = [None]*len(PANELS)
            if action=='owner_win':
                self.room.clear_station()
                self.worker.coins = max(QUOTA,self.worker.coins)
                self.worker.finish_shift()
            else:
                self.worker.message('POWER ONLINE  /  OUTAGE SKIPPED',5)
            self.play('restore')

    def action(self,player,message):
        kind = message['type']
        if kind=='security_retry':
            if not player.security.hearts:
                self.restore_operator(player)
            return
        if kind=='next_shift':
            if self.worker.review and self.worker.level<2:
                self.worker.level += 1
                self.reset_round()
                for peer in self.room.players:
                    peer.pose = [(-.66,.66)[peer.avatar],1.66,-2.5,180,0]
                    self.server.emit(peer,{'type':'position','pose':peer.pose})
            return
        if not player.security.hearts or self.worker.review:
            return
        if player in self.room.seated:
            return
        if not self.started:
            raise ValueError('Wait for your partner.')
        near = lambda v,d: math.hypot(player.pose[0]-v[0],player.pose[2]-v[1])<d
        if kind=='flashlight':
            if self.checkpoint is None or self.restore_age is not None or not near(BAR,2.45):
                raise ValueError('Talk to Mara at the snack bar.')
            if self.flash_owner is not None and self.flash_owner!=player.session:
                raise ValueError('Your partner has the flashlight.')
            if self.flash_owner is None:
                self.flash_owner = player.session
                self.play('click')
        elif kind=='door':
            if self.checkpoint is None or not near((0,DOOR_Z),2.55):
                raise ValueError('Walk to the service door.')
            if self.flash_owner is None:
                raise ValueError('Pick up Mara’s flashlight first.')
            if not self.door_open:
                self.door_open = True
                self.play('rats')
        elif kind=='tool':
            tool = message.get('tool')
            if type(tool) is int and (tool in (player.security.role,FLASHLIGHT) or self.solo(player) and tool in (BROOM,SIDEARM)):
                self.load(player)
                self.worker.select_tool(tool)
                self.save()
        elif kind in ('attack','reload','collect'):
            if player.session in self.locks:
                return
            self.load(player)
            if kind=='attack':
                self.worker.use_tool()
            elif kind=='reload':
                self.worker.reload()
            else:
                self.worker.collect()
            self.save()
        else:
            index = message.get('panel')
            if type(index) is not int or not 0<=index<len(PANELS):
                raise ValueError('Invalid breaker.')
            breaker = PANELS[index]
            if kind=='repair_release':
                self.release(player)
            elif kind=='repair_claim':
                if (self.checkpoint is None or self.restore_age is not None or not self.door_open or index in self.done
                        or not near((breaker.x,breaker.z),1.9) or breaker.local(player.pose[0],player.pose[2])[1]<.26):
                    raise ValueError('Walk to a breaker that needs repair.')
                if self.locks[index] not in (None,player.session) or any(k==player.session for k in self.locks):
                    raise ValueError('That breaker is already in use.')
                self.locks[index] = player.session
            elif self.locks[index]==player.session:
                if kind=='repair_pass':
                    self.locks[index] = None
                    self.done.add(index)
                    self.play('click')
                    if len(self.done)==len(PANELS):
                        self.restore_age = 0
                        self.play('restore')
                elif kind=='repair_fault':
                    player.security.hearts = max(0,player.security.hearts-1)
                    if not player.security.hearts:
                        self.release(player)

    def view(self,player):
        w = self.worker
        own = player.security
        patrons = [asdict(p) for p in w.patrons]
        expanded_looks = {}
        for patron in patrons:
            disguise = patron['disguise']
            if disguise in LEGACY_DISGUISES:
                expanded_looks[str(patron['id'])] = disguise
                patron['disguise'] = LEGACY_DISGUISES[disguise]
        timer = w.run.snapshot()
        if self.shared_pause_at is not None and timer['running']:
            timer['elapsed'] = self.shared_pause_at-w.run.epoch
            timer['running'] = False
            timer['paused'] = True
        return {
            'clock':round(w.clock,3),'run':timer,'level':w.level,'started':self.started,
             'online':sum(bool(p.writer) for p in self.room.players),
            'solo':self.solo(player),'choose_tool':self.returning==player.session,
            'shared_pause':self.shared_pause_at is not None,
            'partner':next((asdict(p.security) for p in self.room.players if p is not player and p.writer),None),'outage':self.checkpoint is not None,
            'restore_age':self.restore_age,'seed':self.seed,'done':sorted(self.done),
            'locks':[next((p.avatar for p in self.room.players if p.session==session),None) for session in self.locks],
            'door':self.door_open,'entrance':round(w.door,4),'flash':self.flash_owner==player.session,
            'flash_taken':self.flash_owner is not None,'you':player.avatar,'operator':asdict(own),
            'partner_light':next((p.pose for p in self.room.players if p is not player and p.writer
                                  and p.session==self.flash_owner and p.security.tool==FLASHLIGHT
                                  and p.security.hearts),None),
            'coins':w.coins,'review':w.review,'notice':w.notice if w.notice_left else '',
            'scores':(w.handled,w.missed,w.threats,w.sales),
            'patrons':patrons, 'expanded_looks':expanded_looks, 'cash':[asdict(c) for c in w.drops],
            'sounds':self.events_list(player),
        }

    def events_list(self,player):
        return [(i,name) for i,name,target in self.events if target is None or target==player.avatar]


class SecurityServer(ArcadeServer):
    def join(self,player,code=None):
        if player.room:
            raise ValueError('Leave your room before joining another.')
        if code is None:
            if len(self.rooms)>=ROOM_LIMIT:
                raise ValueError('All rooms are in use.')
            code=secrets.token_hex(3).upper()
            while code in self.rooms:
                code=secrets.token_hex(3).upper()
            room=Room(code,[])
            room.shift=ShiftRoom(room,self)
            self.rooms[code]=room
        room=self.rooms.get(code)
        if room is None or (room.players and not any(p.writer for p in room.players)):
            raise ValueError('No active room with that code.')
        if len(room.players)>=2:
            raise ValueError('This Security room already has two players.')
        player.avatar=next(i for i in range(2) if i not in {p.avatar for p in room.players})
        room.players.append(player)
        player.room=room
        room.shift.arrive(player)
        self.emit(player,{'type':'entered','pose':player.pose,'code':code})

    def leave(self,player):
        if player.room:
            player.room.shift.depart(player)
        super().leave(player)

    def move(self,player,raw,stamp=None):
        shift = player.room.shift
        if not player.security.hearts or player.session in shift.locks:
            return
        if (not isinstance(raw,list) or len(raw)!=5 or
                any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>10000 for v in raw)):
            raise ValueError('Invalid movement.')
        x,y,z,yaw,pitch = raw
        if shift.allowed(x,z) and 1.51<=y<=1.80 and abs(pitch)<=79:
            previous = player.pose
            player.pose=[x,y,z,yaw%360,pitch]
            self.record_motion(player,previous,stamp)

    def command(self,player,message,now):
        kind=message.get('type')
        shift = player.room.shift if player.room else None
        if shift and kind=='shift_pause':
            if message.get('paused') is True:
                shift.pause_votes.add(player.session)
            else:
                shift.pause_votes.discard(player.session)
        elif shift and kind=='assign_partner_tool':
            weapon = message.get('tool')
            peer = next((p for p in player.room.players if p is not player and p.writer),None)
            if shift.returning==player.session and peer and type(weapon) is int and weapon in (BROOM,SIDEARM):
                for guard,role in ((peer,weapon),(player,weapon^1)):
                    stats = guard.security
                    stats.role = role
                    if stats.tool!=FLASHLIGHT:
                        stats.tool = role
                    stats.swing = stats.gunshot = stats.reload_left = 0
                shift.returning = None
        elif shift and shift.shared_pause_at is not None and kind not in ('leave','ping','owner_action'):
            return
        elif kind=='pose' and shift:
            if player not in player.room.seated:
                self.move(player,message.get('pose'),message.get('motion_time'))
        elif kind=='owner_action' and player.room:
            player.room.shift.owner_action(player,message)
        elif isinstance(kind,str) and kind in TOOLS and player.room:
            player.room.shift.action(player,message)
        elif kind=='seat' and player.room and not player.room.shift.worker.powered:
            raise ValueError('Restore power before playing at a station.')
        else:
            super().command(player,message,now)

    def snapshot(self,player,now):
        packet=super().snapshot(player,player.room.shift.shared_pause_at or now)
        packet['security']=player.room.shift.view(player)
        return packet

    async def ticks(self):
        previous=time.monotonic()
        while True:
            now=time.monotonic()
            for player in list(self.players.values()):
                if player.offline_at is not None:
                    if player.room:
                        player.room.shift.release(player)
                    if now-player.offline_at>=RECONNECT_SECONDS:
                        self.leave(player)
                        self.players.pop(player.session,None)
            for room in self.rooms.values():
                room.shift.tick(min(.1,now-previous))
                if room.match and room.paused_at is None and room.shift.shared_pause_at is None:
                    room.match.tick(now)
                for player in room.players:
                    self.emit(player,self.snapshot(player,now))
            previous=now
            await asyncio.sleep(.05)


async def serve():
    parser=argparse.ArgumentParser()
    parser.add_argument('--auth',type=Path,required=True)
    parser.add_argument('--obstacles',type=Path,required=True)
    parser.add_argument('--port',type=int,default=28444)
    args=parser.parse_args()
    server=SecurityServer(json.loads(args.auth.read_text()),json.loads(args.obstacles.read_text()))
    listener=await asyncio.start_server(server.serve_client,'127.0.0.1',args.port,limit=MAX_LINE)
    async with listener:
        await asyncio.gather(listener.serve_forever(),server.ticks())


if __name__=='__main__':
    with suppress(KeyboardInterrupt):
        asyncio.run(serve())
