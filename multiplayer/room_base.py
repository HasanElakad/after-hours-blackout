"""Private After Hours room service. Runs without the graphics dependencies."""

from collections import deque
import argparse
import asyncio
from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
import secrets
import ssl
import time
from contextlib import suppress

from games.battleship_rules import Board as Fleet, FLEET, GRID, ship_cells
from games.connect4.game import Board as Connect, COLS
from games import tron_rules as tron
from .seats import TABLE_STATIONS, nearest_chair

VERSION = 3
MAX_LINE = 32768
ROOM_LIMIT = 8
ROOM_CAPACITY = 3
RECONNECT_SECONDS = 30
STATIONS = {'connect': (5.47, -18.25), 'battleship': (0,-15.85), 'tron': (3.45,-5.65)}
CONNECT_DURATION = 2.12
CONNECT_IMPACT = 1.63
CONNECT_HANDOFF = .44
BATTLE_DURATION = 2.41
BATTLE_IMPACT = .94
ROOT = Path(__file__).resolve().parent


def encode(value):
    return json.dumps(value,separators=(',',':'),allow_nan=False).encode()+b'\n'


def cell(message):
    row,col = message.get('row'),message.get('col')
    if type(row) is not int or type(col) is not int or not (0<=row<GRID and 0<=col<GRID):
        raise ValueError('Choose a cell on the grid.')
    return row,col


class ConnectMatch:
    def __init__(self):
        self.board = Connect()
        self.turn = 0
        self.move = None
        self.winner = None
        self.handoff_until = 0

    def action(self, role, message, now):
        col = message.get('col')
        if message['type']!='drop' or role!=self.turn or self.move or now<self.handoff_until or self.board.is_game_over():
            raise ValueError('Wait for your turn.')
        if type(col) is not int or not (0<=col<COLS) or not self.board.is_valid_move(col):
            raise ValueError('Choose a column with room.')
        self.move = {'role':role,'col':col,'row':5-self.board.heights[col],'at':now,'landed':False}

    def tick(self, now):
        if self.move is None:
            return
        age = now-self.move['at']
        if age>=CONNECT_IMPACT and not self.move['landed']:
            self.board.drop(self.move['col'],self.turn+1)
            self.move['landed'] = True
            if self.board.last_move_won():
                self.winner = self.turn
            elif self.board.is_full():
                self.winner = -1
        if age>=CONNECT_DURATION:
            self.move = None
            if self.winner is None:
                self.turn = 1-self.turn
                self.handoff_until = now+CONNECT_HANDOFF

    def view(self, role, now):
        move = None if self.move is None else {**self.move,'age':max(0,now-self.move['at'])}
        return {'grid':self.board.grid,'history':self.board.history,'turn':self.turn,
                'move':move,'winner':self.winner,'winning':self.board.winning_cells(),
                'handoff':max(0,self.handoff_until-now)}

    def shift(self, seconds):
        self.handoff_until += seconds
        if self.move:
            self.move['at'] += seconds


class BattleshipMatch:
    def __init__(self):
        self.boards = [Fleet(),Fleet()]
        self.ready = [False,False]
        self.turn = 0
        self.move = None
        self.last = None
        self.winner = None

    def action(self, role, message, now):
        kind = message['type']
        board = self.boards[role]
        if kind in ('place','undo','auto','ready') and not self.ready[role]:
            if kind=='place':
                row,col = cell(message)
                horizontal = message.get('horizontal')
                index = len(board.ships)
                if index>=len(FLEET) or type(horizontal) is not bool:
                    raise ValueError('Fleet already placed.')
                name,length = FLEET[index]
                if not board.can_place(length,row,col,horizontal):
                    raise ValueError('That ship does not fit.')
                board.place(name,length,row,col,horizontal)
            elif kind=='undo' and board.ships:
                board.remove_last()
            elif kind=='auto':
                import random
                if len(board.ships)==len(FLEET) or not board.fill_random(random.Random(),FLEET[len(board.ships):]):
                    board.random_fleet(random.Random())
            elif kind=='ready':
                if len(board.ships)!=len(FLEET):
                    raise ValueError('Place your fleet first.')
                self.ready[role] = True
            return
        if kind!='fire' or not all(self.ready) or role!=self.turn or self.move or self.winner is not None:
            raise ValueError('Wait for your turn.')
        row,col = cell(message)
        if (row,col) in self.boards[1-role].shots:
            raise ValueError('You already fired there.')
        self.move = {'role':role,'row':row,'col':col,'at':now,'result':None}

    def tick(self, now):
        if self.move is None:
            return
        move = self.move
        age = now-move['at']
        if age>=BATTLE_IMPACT and move['result'] is None:
            board = self.boards[1-self.turn]
            result = board.receive_shot(move['row'],move['col'])
            move['result'] = result.kind
            self.last = {k:move[k] for k in ('row','col','role','result')}
            if board.all_sunk:
                self.winner = self.turn
        if age>=BATTLE_DURATION:
            self.move = None
            if self.winner is None:
                self.turn = 1-self.turn

    def view(self, role, now):
        def serialize(i):
            board = self.boards[i]
            ships = [[s.name,s.length,s.r,s.c,s.horiz] for s in board.ships
                     if i==role or s.sunk or self.winner is not None]
            shots = [[r,c,outcome] for (r,c),outcome in board.shots.items()]
            return {'ships':ships,'shots':shots,'afloat':board.afloat if self.ready[i] else None}
        move = None if self.move is None else {**self.move,'age':max(0,now-self.move['at'])}
        return {'own':serialize(role),'other':serialize(1-role),'ready':self.ready,
                'turn':self.turn,'move':move,'last':self.last,'winner':self.winner}

    def shift(self, seconds):
        if self.move:
            self.move['at'] += seconds


class TronMatch:
    def __init__(self, now):
        self.round = 1
        self.scores = [0,0]
        self.winner = None
        self.start(now)

    def start(self, now):
        self.state = tron.start_round(self.round)
        self.queued = [r.heading for r in self.state.riders]
        self.paths = [[r.cell] for r in self.state.riders]
        self.phase = 'ready'
        self.crashed = [False,False]
        self.deadline = now+2.4

    def action(self, role, message, now):
        heading = message.get('heading')
        if message['type']!='steer' or type(heading) is not int or not 0<=heading<4:
            raise ValueError('Invalid steering input.')
        if self.phase in ('ready','live') and heading in tron.turns(self.state.riders[role].heading):
            self.queued[role] = heading

    def tick(self, now):
        if now<self.deadline or self.winner is not None:
            return
        if self.phase=='ready':
            self.phase = 'live'
            self.deadline += tron.TICK_MS/1000
        elif self.phase=='result':
            self.round += 1
            self.start(now)
        else:
            self.state,self.crashed = tron.advance(self.state,self.queued)
            for i,r in enumerate(self.state.riders):
                if not self.crashed[i]:
                    self.paths[i].append(r.cell)
            if any(self.crashed):
                if self.crashed[0]!=self.crashed[1]:
                    self.scores[int(self.crashed[0])] += 1
                self.phase = 'result'
                self.deadline = now+1.6
                if tron.WIN_SCORE in self.scores:
                    self.winner = self.scores.index(tron.WIN_SCORE)
            else:
                self.deadline += tron.TICK_MS/1000

    def view(self, role, now):
        return {'scores':self.scores,'round':self.round,'phase':self.phase,
                'paths':self.paths,'headings':[r.heading for r in self.state.riders],
                'crashed':self.crashed,'countdown':max(0,self.deadline-now),'winner':self.winner}

    def shift(self, seconds):
        self.deadline += seconds


@dataclass(eq=False)
class Player:
    key: str
    writer: object
    session: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    room: object = None
    pose: list = field(default_factory=lambda:[0,1.66,-.25,0,0])
    offline_at: float | None = None
    avatar: int = 0
    name: str = ''
    character: str | None = None
    join_after: float = 0
    chair: int | None = None


@dataclass
class Room:
    code: str
    players: list
    station: str | None = None
    seated: list = field(default_factory=list)
    match: object = None
    paused_at: float | None = None
    rematch: set = field(default_factory=set)
    opponent: str | None = None
    chair_available_at: float = 0

    def clear_station(self):
        self.station = None
        for player in self.seated:
            player.chair = None
        self.seated.clear()
        self.opponent = None
        self.chair_available_at = 0
        self.reset_match()

    def reset_match(self):
        self.match = None
        self.paused_at = None
        self.rematch.clear()

    def unseat(self, player):
        if player not in self.seated:
            return
        if self.station in TABLE_STATIONS and self.seated.index(player)==1:
            self.seated.remove(player)
            player.chair = None
            self.opponent = 'wait'
            self.reset_match()
        else:
            self.clear_station()

    def launch(self, now):
        self.match = {'connect':ConnectMatch,'battleship':BattleshipMatch,
                      'tron':lambda:TronMatch(now)}[self.station]()
        self.rematch.clear()


class ArcadeServer:
    def __init__(self, auth, obstacles=()):
        self.auth = auth
        self.obstacles = obstacles
        self.players = {}
        self.rooms = {}
        self.connections = 0

    def emit(self, player, message):
        writer = player.writer
        if writer and not writer.is_closing():
            if writer.transport.get_write_buffer_size()>MAX_LINE*2:
                writer.close()
            else:
                writer.write(encode(message))

    def leave(self, player):
        room = player.room
        if room:
            room.unseat(player)
            room.players.remove(player)
            player.room = None
            if not room.players:
                self.rooms.pop(room.code,None)

    def join(self, player, code=None):
        if player.room:
            raise ValueError('Leave your room before joining another.')
        if code is None:
            if len(self.rooms)>=ROOM_LIMIT:
                raise ValueError('All rooms are in use.')
            code = secrets.token_hex(3).upper()
            while code in self.rooms:
                code = secrets.token_hex(3).upper()
            self.rooms[code] = Room(code,[])
        room = self.rooms.get(code)
        if room is None or (room.players and not any(p.writer for p in room.players)):
            raise ValueError('No active room with that code.')
        if len(room.players)>=ROOM_CAPACITY:
            raise ValueError('That room is full.')
        taken = {p.avatar for p in room.players}
        player.avatar = next(i for i in range(ROOM_CAPACITY) if i not in taken)
        player.pose = [(0,.72,-.72)[player.avatar],1.66,-.25,0,0]
        room.players.append(player)
        player.room = room
        self.emit(player,{'type':'entered','pose':player.pose,'code':code})

    def move(self, player, raw, stamp=None):
        if not isinstance(raw,list) or len(raw)!=5 or any(type(v) not in (int,float) or abs(v)>10000 for v in raw):
            raise ValueError('Invalid movement.')
        if not all(math.isfinite(v) for v in raw):
            raise ValueError('Invalid movement.')
        x,y,z,yaw,pitch = raw
        if not (-9.40<x<9.40 and -24.37<z<1.54 and 1.55<=y<=1.78 and abs(pitch)<=79):
            return
        if any(x+.225>left and x-.225<right and z+.225>back and z-.225<front
               for left,back,right,front in self.obstacles):
            return
        previous = player.pose
        player.pose = [x,y,z,yaw%360,pitch]
        self.record_motion(player,previous,stamp)

    def record_motion(self,player,previous,stamp):
        if type(stamp) not in (int,float) or abs(stamp)>1e12 or not math.isfinite(stamp):
            player.motion = None
            return
        history = getattr(player,'motion',None)
        if (not history or stamp<=history[-1][0] or stamp-history[-1][0]>1
                or history[-1][1] != previous or math.dist(previous[:3],player.pose[:3])>2):
            history = player.motion = deque(maxlen=5)
            player.motion_stream = secrets.token_hex(4)
        history.append((stamp,player.pose))


    def command(self, player, message, now):
        kind = message.get('type')
        if not isinstance(kind,str):
            raise ValueError('Invalid request.')
        if kind=='ping':
            self.emit(player,{'type':'pong'})
            return
        if kind in ('host','join'):
            code = message.get('code')
            if kind=='join':
                if now<player.join_after:
                    raise ValueError('Wait a moment and try again.')
                player.join_after = now+.7
                if not isinstance(code,str) or len(code)!=6 or any(c not in '0123456789ABCDEF' for c in code.upper()):
                    raise ValueError('Enter a six-character room code.')
            name = message.get('name','')
            player.name = ''.join(c for c in name[:14].upper() if c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -_').strip() if isinstance(name,str) else ''
            character = message.get('character')
            player.character = character if character in ('jade','rose') else None
            self.join(player,code.upper() if kind=='join' else None)
            return
        if kind=='leave':
            self.leave(player)
            return
        room = player.room
        if not room:
            raise ValueError('Join a room first.')
        if kind=='release':
            room.unseat(player)
        elif kind=='pose':
            if player not in room.seated:
                self.move(player,message.get('pose'),message.get('motion_time'))
        elif kind=='seat':
            self.seat_player(room,player,message,now)
        elif kind=='table_mode':
            self.choose_opponent(room,player,message.get('mode'),now)
        else:
            if not room.match or room.paused_at is not None or player not in room.seated:
                raise ValueError('Wait for your friend.')
            role = room.seated.index(player)
            if kind=='rematch':
                if room.match.winner is not None:
                    room.rematch.add(role)
                    if len(room.rematch)==2:
                        room.launch(now)
            else:
                room.match.action(role,message,now)

    def seat_player(self, room, player, message, now):
        station = message.get('station')
        if player in room.seated:
            return
        if len(room.seated)>=2:
            raise ValueError('Both seats are taken.')
        if not isinstance(station,str) or station not in STATIONS or (room.station and room.station!=station):
            raise ValueError('Join the same station as your friend.')
        if station in TABLE_STATIONS:
            x,_,z,yaw,_ = player.pose
            chair = nearest_chair(station,x,z,yaw)
            if chair is None or type(message.get('chair')) is not int or message['chair']!=chair:
                raise ValueError('Walk up to the chair you want to sit in.')
            if room.seated and room.seated[0].chair==chair:
                raise ValueError('Take the other chair.')
            if room.seated and room.opponent!='wait':
                raise ValueError('Ask your friend to choose Wait for Friend first.')
            if now<room.chair_available_at:
                raise ValueError('Vale is clearing the chair. Try again in a moment.')
            player.chair = chair
            if not room.seated:
                room.opponent = 'choose'
        else:
            x,z = STATIONS[station]
            if math.hypot(x-player.pose[0],z-player.pose[2])>3.0:
                raise ValueError('Walk closer to the station.')
        room.seated.append(player)
        room.station = station
        if station=='tron' and len(room.seated)==2:
            room.launch(now)

    def choose_opponent(self, room, player, mode, now):
        if room.station not in TABLE_STATIONS or player not in room.seated:
            raise ValueError('Sit at a table first.')
        role = room.seated.index(player)
        if mode=='join' and role==1 and room.opponent=='wait' and room.seated[0].writer:
            room.opponent = 'friend'
            room.launch(now)
        elif role==0 and len(room.seated)==1 and mode in ('npc','wait'):
            if room.station=='battleship' and room.opponent=='npc' and mode=='wait':
                room.chair_available_at = now+.78
            room.opponent = mode
        else:
            raise ValueError('That choice is no longer available.')

    def snapshot(self, player, now):
        room = player.room
        role = room.seated.index(player) if player in room.seated else None
        peers = [{'avatar':p.avatar,'pose':p.pose,'role':room.seated.index(p) if p in room.seated else None,
                  'name':p.name,'character':p.character,'chair':p.chair,'online':p.writer is not None} for p in room.players if p is not player]
        for peer,other in zip(peers,(p for p in player.room.players if p is not player)):
            history = getattr(other,'motion',None)
            if history and history[-1][1]==other.pose and other.writer:
                peer['motion_stream'] = other.motion_stream
                peer['motion'] = list(history)
        game_time = room.paused_at if room.paused_at is not None else now
        state = room.match.view(role,game_time) if room.match and role is not None else None
        public = room.match.view(None,game_time) if role is None and isinstance(room.match,ConnectMatch) else None
        return {'type':'state','seat':role,'chair':player.chair,'station':room.station,'game':state,
                'opponent':room.opponent,'chairs':[p.chair for p in room.seated],'public_connect':public,
                'paused':room.paused_at is not None,'peers':peers,'vote':role in room.rematch}

    async def ticks(self):
        while True:
            now = time.monotonic()
            for player in list(self.players.values()):
                if player.offline_at is not None and now-player.offline_at>=RECONNECT_SECONDS:
                    self.leave(player)
                    self.players.pop(player.session,None)
            for room in self.rooms.values():
                if room.match and room.paused_at is None:
                    room.match.tick(now)
                for player in room.players:
                    self.emit(player,self.snapshot(player,now))
            await asyncio.sleep(.050)

    async def serve_client(self, reader, writer):
        self.connections += 1
        player = None
        try:
            if self.connections>20:
                return
            line = await asyncio.wait_for(reader.readline(),5)
            hello = json.loads(line)
            if not isinstance(hello,dict) or hello.get('v')!=VERSION:
                writer.write(encode({'type':'fatal','message':'Game update required.'}))
                await writer.drain()
                return
            token = hello.get('token')
            digest = hashlib.sha256(token.encode()).hexdigest() if isinstance(token,str) and len(token)<256 else ''
            if digest not in self.auth:
                writer.write(encode({'type':'fatal','message':'This game copy is not authorized.'}))
                await writer.drain()
                return
            active = sum(p.writer is not None and p.key==digest for p in self.players.values())
            if active>=self.auth[digest]:
                writer.write(encode({'type':'fatal','message':'All slots for this game copy are in use.'}))
                await writer.drain()
                return
            resume = hello.get('session')
            candidate = self.players.get(resume) if isinstance(resume,str) else None
            if candidate and candidate.key==digest and candidate.writer is None:
                player = candidate
                player.writer = writer
                player.offline_at = None
                if player.room and all(p.writer for p in player.room.seated):
                    room = player.room
                    if room.paused_at is not None and room.match:
                        room.match.shift(time.monotonic()-room.paused_at)
                        room.paused_at = None
            else:
                player = Player(digest,writer)
                self.players[player.session] = player
            self.emit(player,{'type':'welcome','session':player.session,
                              'resumed':player.room is not None,'code':player.room.code if player.room else None})
            while line := await asyncio.wait_for(reader.readline(),25):
                message = json.loads(line)
                if not isinstance(message,dict):
                    return
                now = time.monotonic()
                try:
                    self.command(player,message,now)
                except ValueError as error:
                    self.emit(player,{'type':'error','message':str(error)})
                await writer.drain()
        except (ValueError,TimeoutError,ConnectionError,ssl.SSLError):
            pass
        finally:
            self.connections -= 1
            if player and player.writer is writer:
                player.writer = None
                player.offline_at = time.monotonic()
                room = player.room
                if room and player in room.seated and room.match and room.paused_at is None:
                    room.paused_at = player.offline_at
            writer.close()
            with suppress(ConnectionError,ssl.SSLError,TimeoutError):
                await asyncio.wait_for(writer.wait_closed(),2)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bind',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=28443)
    parser.add_argument('--auth',type=Path,required=True)
    parser.add_argument('--cert',type=Path)
    parser.add_argument('--key',type=Path)
    parser.add_argument('--local-relay',action='store_true')
    args = parser.parse_args()
    context = None
    if args.local_relay:
        if args.bind!='127.0.0.1':
            parser.error('SSH relay mode requires 127.0.0.1.')
    else:
        if not args.cert or not args.key:
            parser.error('TLS requires a certificate and key.')
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert,args.key)
    obstacles_file = ROOT/'obstacles.json'
    obstacles = json.loads(obstacles_file.read_text()) if obstacles_file.is_file() else ()
    room_server = ArcadeServer(json.loads(args.auth.read_text()),obstacles)
    server = await asyncio.start_server(room_server.serve_client,args.bind,args.port,ssl=context,
                                       limit=MAX_LINE,ssl_handshake_timeout=5 if context else None)
    print(f'After Hours listening on {args.bind}:{args.port}',flush=True)
    async with server:
        await asyncio.gather(server.serve_forever(),room_server.ticks())


if __name__=='__main__':
    with suppress(KeyboardInterrupt):
        asyncio.run(main())
