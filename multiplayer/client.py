"""Title screen, room client, multiplayer adapters and 3D presence."""

import math
from time import monotonic

from battleship_table import BattleshipTable, TABLE_X, TABLE_Z
from connect4_table import ConnectFourTable, X as CONNECT_X, Z as CONNECT_Z
from games.battleship_rules import Board as Fleet, coord_name
from games import tron_rules
from .link import Link
from .avatars import Avatars, WARDROBES
from .motion import PoseTrack, path_pose
from .seats import STOOL_X, TABLE_STATIONS, nearest_chair

ENTER = (36,76)
ESCAPE = 53


def tint(r,g,b,alpha=1):
    return r,g,b,alpha


DARK = tint(.058,.047,.095,.97)
PAPER = tint(.98,.90,.84)
TEAL = tint(.45,.92,.89)
PINK = tint(.98,.49,.69)
MUTED = tint(.65,.61,.71)
NAVY = tint(.20,.34,.44)


from multiplayer.profile import PlayerSetup, MODELS, draw_tag


class Online(PlayerSetup):
    def __init__(self, arcade, hands):
        self.init_profile()
        self.a = arcade
        self.hands = hands
        self.screen = 'title'
        self.link = None
        self.room = False
        self.room_code = ''
        self.join_code = ''
        self.join_pending = False
        self.session = None
        self.snapshot = {}
        self.notice = ''
        self.notice_until = 0
        self.next_pose = 0
        self.rejoin_until = self.retry_after = 0
        self.selected = 0
        self.escape_held = False
        self.pause_capture = False
        self.peers = {}
        self.tracks = {}
        self.avatars = Avatars(arcade.gl)
        self.tron_capture = False
        self.vale = 0
        self.vale_chair = 1
        self.vale_phase = 0
        self.npc_playing = False
        self.target_chair = None
        self.local_chair = None
        self.online_tables = None
        self.offline_tables = arcade.tables

    def change_screen(self, screen):
        self.screen = screen
        self.selected = 0

    def connect(self, *, resume=False):
        if self.link:
            self.link.close()
        self.link = Link(self.session if resume else None)
        if not resume:
            self.change_screen('connecting')

    def close(self):
        if self.link:
            self.link.close(leave=self.room)
        self.link = None

    def send(self, kind, **fields):
        if self.link:
            if kind=='pose':
                fields['motion_time'] = monotonic()
            self.link.send(kind,**fields)

    def reset_room(self):
        a = self.a
        self.room = False
        self.snapshot = {}
        self.room_code = ''
        self.join_pending = False
        self.peers.clear()
        self.tracks.clear()
        self.body_headings.clear()
        self.avatars.motion.clear()
        self.vale = 0
        self.vale_chair = 1
        self.vale_phase = 0
        self.npc_playing = False
        self.target_chair = None
        self.local_chair = None
        a.seated_table = None
        a.table_target = None
        a.seat_amount = 0
        a.standing_from = None
        a.active = None
        a.clear_cabinet_frame()
        a.mode = 'room'
        a.keys.clear()
        a.window.capture(False)
        a.tables = self.offline_tables
        if self.online_tables:
            _,connect = self.online_tables
            connect.mara_arrival = 0
            connect.mara_clock = 0
            connect.rack_x = 0

    def title(self):
        self.close()
        self.reset_room()
        self.session = None
        self.rejoin_until = 0
        self.a.camera = type(self.a.camera)()
        self.change_screen('title')

    def open_room(self, pose=None, code=None):
        a = self.a
        if self.online_tables is None:
            self.online_tables = (BattleshipTable(a.d,a.room.wood,self.hands),
                                  ConnectFourTable(a.d,self.hands,multiplayer=True))
        a.tables = self.online_tables
        for table in a.tables:
            table.net_send = self.send
        if pose:
            a.camera = type(a.camera)(*pose)
        self.room = True
        if code:
            self.room_code = code
        self.join_pending = False
        if self.screen!='pause':
            self.change_screen(None)

    def poll(self, dt):
        now = monotonic()
        if self.link:
            for packet in self.link.messages():
                kind = packet['type']
                if kind=='welcome':
                    self.session = packet['session']
                    self.rejoin_until = 0
                    if packet['resumed']:
                        self.open_room(code=packet['code'])
                    else:
                        self.reset_room()
                        self.change_screen('lobby')
                elif kind=='entered':
                    self.open_room(packet['pose'],packet['code'])
                elif kind=='position' and self.room and self.a.mode=='room':
                    self.a.camera = type(self.a.camera)(*packet['pose'])
                elif kind=='state' and self.room:
                    self.snapshot = packet
                    self.record_poses(packet,packet.get('_received_at',now))
                    self.apply_state(packet)
                elif kind=='error':
                    self.join_pending = False
                    self.notice = packet['message'].upper()
                    self.notice_until = now+3.5
                elif kind=='closed':
                    self.link = None
                    self.notice = packet['message'].upper()
                    if self.room and self.session:
                        if not self.rejoin_until:
                            self.rejoin_until = now+30
                        self.retry_after = now+.7
                    else:
                        self.change_screen('unavailable')
        if self.rejoin_until:
            if now>=self.rejoin_until:
                self.close()
                self.reset_room()
                self.change_screen('unavailable')
                self.rejoin_until = 0
            elif self.link is None and now>=self.retry_after:
                self.connect(resume=True)
        if self.room and self.a.mode=='room' and now>=self.next_pose:
            camera = self.a.camera
            self.send('pose',pose=[camera.x,camera.y,camera.z,camera.yaw,camera.pitch])
            self.next_pose = max(now,self.next_pose+1/30) if self.next_pose else now+1/30
        peers = self.snapshot.get('peers',[])
        visible = {}
        for peer in peers:
            if not peer['online']:
                continue
            avatar = peer['avatar']
            track = self.tracks.setdefault(avatar,PoseTrack())
            if not track.samples or (not self.link and peer['pose']!=track.samples[-1][1]):
                track.add(peer['pose'],now)
            pose = track.sample(now)
            prior, speed, phase = self.peers.get(avatar,(pose,0,0))
            dx,dz = pose[0]-prior[0],pose[2]-prior[2]
            measured = min(4.7,math.hypot(dx,dz)/max(.004,dt))
            speed += (measured-speed)*(1-math.exp(-dt*9))
            phase += dt*(.64+.33*speed)
            visible[avatar] = pose,speed,phase
        self.peers = visible
        if self.room:
            self.update_table_activity(dt)

    def record_poses(self, packet, when):
        online = {p['avatar']:p for p in packet['peers'] if p['online']}
        self.tracks = {slot:self.tracks.get(slot) or PoseTrack() for slot in online}
        for slot,peer in online.items():
            self.tracks[slot].receive(peer,when)

    def find_table(self,camera):
        self.target_chair = None
        for station,table in zip(TABLE_STATIONS,self.online_tables):
            chair = nearest_chair(station,camera.x,camera.z,camera.yaw)
            if chair is not None:
                self.target_chair = chair
                return table
        return None

    def request_station(self):
        a = self.a
        if a.table_target is not None and self.target_chair is not None:
            station = 'connect' if a.table_target is a.tables[1] else 'battleship'
            camera = a.camera
            self.send('pose',pose=[camera.x,camera.y,camera.z,camera.yaw,camera.pitch])
            self.send('seat',station=station,chair=self.target_chair)
        elif a.target==1:
            self.send('seat',station='tron')

    def apply_state(self, packet):
        a = self.a
        role = packet['seat']
        station = packet['station']
        game = packet['game']
        battle,connect = a.tables
        connect.net_chairs = tuple(packet.get('chairs',())) if station=='connect' else ()
        if role is None:
            if a.mode in ('sit','table'):
                a.stand()
            elif a.mode=='online_tron':
                self.exit_tron()
            if self.screen=='table_choice':
                self.change_screen(None)
            self.npc_playing = False
            for table in (battle,connect):
                table.net_send = self.send
                table.net_role = None
                table.net_state = None
                table.net_chair = None
            connect.net_paused = packet['paused']
            connect.net_state = packet.get('public_connect')
            connect.net_sync(connect.net_state)
            battle.clear_turn()
            battle.game.state = 'MENU'
            return
        if station=='tron':
            if a.mode=='room':
                self.tron_capture = a.window.captured
                a.window.capture(False)
                a.keys.clear()
                a.mode = 'online_tron'
            return
        table = connect if station=='connect' else battle
        self.local_chair = packet['chair']
        table.net_chair = self.local_chair
        table.net_role = role
        table.net_state = game
        table.net_paused = packet['paused']
        table.net_vote = packet['vote']
        if packet.get('opponent')!='npc':
            if self.npc_playing:
                if table is battle:
                    battle.clear_turn()
                self.npc_playing = False
            table.net_send = self.send
            if station=='connect':
                table.net_sync(game)
            else:
                self.sync_battle(table,game)
        if a.mode=='room':
            a.seated_table = table
            a.restore_capture = a.window.captured
            a.window.capture(False)
            a.mode = 'sit'
            a.keys.clear()

    def update_table_activity(self, dt):
        a = self.a
        station = self.snapshot.get('station')
        opponent = self.snapshot.get('opponent')
        role = self.snapshot.get('seat')
        battle,connect = a.tables
        called = opponent=='npc'
        vale_called = called and station=='battleship'
        mara_called = called and station=='connect'
        if vale_called:
            self.vale_chair = 1-self.snapshot['chairs'][0]
        self.vale = min(1,self.vale+dt/3.2) if vale_called else max(0,self.vale-dt/3.2)
        self.vale_phase += dt*1.65
        battle.net_vale_away = True
        battle.net_status = 'VALE IS COMING OVER' if vale_called and self.vale<1 else 'WAITING FOR YOUR FRIEND'
        connect.net_status = 'MARA IS COMING OVER' if mara_called and connect.mara_arrival<1 else 'WAITING FOR YOUR FRIEND'
        if vale_called:
            battle.net_chair = 1-self.vale_chair
        connect.animate_presence(dt,mara_called)
        if battle.net_send:
            battle.advance_remote_shot(dt)
        local_npc = role==0 and called
        present = self.vale>=1 if station=='battleship' else connect.mara_arrival>=1
        if local_npc and present and not self.npc_playing:
            self.npc_playing = True
            table = battle if station=='battleship' else connect
            table.net_send = None
            if table is battle:
                battle.clear_turn()
                battle.game.start_placement()
            else:
                connect.reset()
        choice_needed = (opponent=='choose' and role==0) or (opponent=='wait' and role==1)
        if a.mode=='table' and self.screen is None and choice_needed:
            self.change_screen('table_choice')
        elif self.screen=='table_choice' and not choice_needed:
            self.change_screen(None)

    def sync_battle(self, table, state):
        g = table.game
        g.show_ai_heat = g.show_hint = False
        if not state:
            g.state = 'MENU'
            table.shot = None
            return

        def board(raw):
            fleet = Fleet()
            for name,length,row,col,horizontal in raw['ships']:
                fleet.place(name,length,row,col,horizontal)
            for row,col,outcome in raw['shots']:
                fleet.receive_shot(row,col)
                fleet.shots[row,col] = outcome
            return fleet

        old = g.state
        role = table.net_role
        g.player_board = board(state['own'])
        g.enemy_board = board(state['other'])
        g.place_index = len(g.player_board.ships)
        g.turn = 'player' if state['turn']==role else 'ai'
        g.state = ('GAMEOVER' if state['winner'] is not None else
                   'BATTLE' if all(state['ready']) else 'PLACE')
        if old!=g.state or g.state=='PLACE':
            g.cursor[:] = [0,0] if old!=g.state else g.cursor
            if g.state=='PLACE':
                g._clamp_placement()
        g.winner = None if state['winner'] is None else 'player' if state['winner']==role else 'ai'
        move = state['move']
        table.sync_remote_shot(move,role)
        table.waiting = 0
        last = state['last']
        if last:
            sender = 'YOU' if last['role']==role else 'FRIEND'
            g.messages.clear()
            g.add_msg(f"{sender} / {coord_name(last['row'],last['col'])} / {last['result'].upper()}")
            table.impact = (last['row'],last['col']) if last['role']!=role else None
            table.impact_age = table.shot.age if table.shot else 0
        else:
            g.messages.clear()
            table.impact = None

    def seat(self, table):
        x,y,z,yaw,pitch = table.seat
        if self.local_chair==1 and table is self.online_tables[0]:
            return 2*TABLE_X-x,y,2*TABLE_Z-z,180,pitch
        if table is self.online_tables[1]:
            pos = STOOL_X[self.local_chair or 0]
            return x+pos,y,z,math.degrees(math.atan2(-pos*.5,.91)),pitch
        return table.seat

    def pointer_seat(self,table):
        if table is self.online_tables[0]:
            return table.seat
        return self.seat(table)

    def leave(self):
        self.send('leave')
        self.reset_room()
        self.change_screen('lobby')

    def pause(self):
        self.pause_capture = self.a.window.captured
        self.a.window.capture(False)
        self.a.keys.clear()
        self.change_screen('pause')

    def resume(self):
        self.change_screen(None)
        if self.pause_capture and self.a.mode=='room' and self.a.window.focused():
            self.a.window.capture(True)

    def event(self,event):
        kind = event[0]
        if kind=='blur':
            self.escape_held = False
            if self.screen=='pause':
                self.pause_capture = False
        if kind in ('down','up') and event[1]==ESCAPE:
            if kind=='up':
                self.escape_held = False
            elif not self.escape_held:
                self.escape_held = True
                if self.screen=='pause':
                    self.resume()
                elif self.screen in (None,'table_choice'):
                    self.pause()
                elif self.screen=='join' and not self.join_pending:
                    self.change_screen('lobby')
                elif self.screen!='title':
                    self.title()
            return True
        if self.screen=='profile' and self.edit_profile(event):
            return True
        if self.screen is not None:
            if kind=='quit':
                return False
            if kind=='click':
                for index,(_,action) in enumerate(self.buttons()):
                    if self.button_bounds(index)[0]<=event[1]<=self.button_bounds(index)[2] and self.button_bounds(index)[1]<=event[2]<=self.button_bounds(index)[3]:
                        self.selected = index
                        self.select(action)
                        break
            if kind=='text' and self.screen=='join' and not self.join_pending:
                letter = event[1].upper()
                if len(self.join_code)<6 and len(letter)==1 and letter in '0123456789ABCDEF':
                    self.join_code += letter
                    self.notice_until = 0
            if kind=='down':
                key = event[1]
                if self.screen=='join' and key==51 and not self.join_pending:
                    self.join_code = self.join_code[:-1]
                buttons = self.buttons()
                if key in (125,126):
                    self.selected = (self.selected+(1 if key==125 else -1))%max(len(buttons),1)
                elif key in ENTER and buttons:
                    self.select(buttons[min(self.selected,len(buttons)-1)][1])
            return True
        if not self.room:
            if kind=='down' and event[1]==122 and self.a.mode=='room':
                self.title()
                return True
            return False
        if kind=='down' and event[1]==122:
            self.leave()
            return True
        if self.a.mode=='online_tron':
            if kind=='down':
                key = event[1]
                if key==15:
                    self.send('rematch')
                else:
                    heading = {13:0,2:1,1:2,0:3,126:0,124:1,125:2,123:3}.get(key)
                    if heading is not None:
                        self.send('steer',heading=heading)
            return kind!='quit'
        return False

    def release(self):
        self.send('release')
        if self.a.mode=='online_tron':
            self.exit_tron()

    def exit_tron(self):
        self.a.mode = 'room'
        self.a.keys.clear()
        if self.screen!='pause' and self.tron_capture and self.a.window.focused():
            self.a.window.capture(True)

    def buttons(self):
        if self.screen=='profile':
            return self.profile_buttons()
        if self.screen=='table_choice':
            station = self.snapshot.get('station')
            if self.snapshot.get('seat')==1:
                game = 'BATTLESHIP' if station=='battleship' else 'CONNECT 4'
                return [(f'JOIN {game}','table_join'),('STAND UP','step_away')]
            npc = 'VALE' if station=='battleship' else 'MARA'
            return [(f'PLAY WITH {npc}','table_npc'),('WAIT FOR FRIEND','table_wait'),
                    ('STAND UP','step_away')]
        if self.screen=='pause':
            buttons = [('RESUME','resume')]
            if self.a.mode in ('sit','table') and self.snapshot.get('seat')==0:
                opponent = self.snapshot.get('opponent')
                if opponent=='npc':
                    buttons.append(('CANCEL NPC MATCH','table_wait'))
                elif opponent=='wait' and len(self.snapshot.get('chairs',()))==1:
                    npc = 'VALE' if self.snapshot.get('station')=='battleship' else 'MARA'
                    buttons.append((f'PLAY WITH {npc}','table_npc'))
            if self.a.mode in ('sit','table'):
                buttons.append(('STAND UP','step_away'))
            elif self.a.mode in ('enter','game','online_tron'):
                buttons.append(('LEAVE CABINET','step_away'))
            label = 'WINDOWED MODE' if self.a.window.fullscreen else 'FULLSCREEN'
            return [*buttons,(label,'fullscreen'),('MAIN MENU','back')]
        return {
            'title':[('OFFLINE','offline'),('MULTIPLAYER','online')],
            'connecting':[('BACK','back')],
            'unavailable':[('RETRY','online'),('BACK','back')],
            'lobby':[('HOST MATCH','host'),('JOIN MATCH','enter_code'),('BACK','back')],
            'join':[('JOIN ROOM','join'),('BACK','lobby')],
        }.get(self.screen,[])

    def select(self, action):
        if action=='fullscreen':
            self.a.event(('fullscreen',))
        elif action in ('table_npc','table_wait','table_join'):
            if self.screen=='pause':
                self.resume()
            self.send('table_mode',mode=action.removeprefix('table_'))
        elif action=='resume':
            self.resume()
        elif action=='step_away':
            self.resume()
            if self.a.mode in ('sit','table'):
                self.a.stand()
            elif self.a.mode=='online_tron':
                self.release()
            elif self.a.mode in ('enter','game'):
                self.a.mode = 'leave'
                self.a.transition = 0
        elif action=='offline':
            self.change_screen(None)
            a = self.a
            a.mode = 'room'
            a.message_time = a.elapsed+5
        elif action=='online':
            self.change_screen('profile')
        elif action=='edit_name':
            self.selected = 0
        elif action=='character':
            self.character = 'Boy' if self.character=='Girl' else 'Girl'
        elif action=='profile_done':
            self.player_name = self.player_name.strip()
            self.connect()
        elif action=='back':
            self.title()
        elif action=='host':
            self.send('host',name=self.player_name,character=MODELS[self.character])
        elif action=='enter_code':
            self.join_code = ''
            self.notice_until = 0
            self.change_screen('join')
        elif action=='lobby':
            if not self.join_pending:
                self.change_screen('lobby')
        elif action=='join' and not self.join_pending:
            if len(self.join_code)==6:
                self.join_pending = True
                self.send('join',code=self.join_code,name=self.player_name,character=MODELS[self.character])
            else:
                self.notice = 'ENTER THE SIX CHARACTERS FROM YOUR HOST'
                self.notice_until = monotonic()+3.5

    def button_bounds(self, index):
        w,h = self.a.ui_size()
        width = min(w*.65,402)
        step = min(41,h*.47/max(1,len(self.buttons())))
        y = h*(.56 if self.screen=='join' else .41)+index*step
        if self.screen=='profile':
            block = min(w*.86,580)
            left = (w-block)/2
            return left+block*.30,y,left+block,y+step-4
        return (w/2-width/2,y,w/2+width/2,y+step-4)

    def draw_menu(self,w,h):
        a,d,gl = self.a,self.a.d,self.a.gl
        gl.Enable(3042)
        gl.BlendFunc(770,771)
        d.rect(0,0,w,h,tint(.039,.030,.069,.80))
        d.rect(w/2-238,h*.16,476,3,PINK)
        d.words('AFTER HOURS',w/2,h*.21,5.3,PAPER,align='center')
        header = {'profile':'PLAYER SETUP','title':'CHOOSE MODE','connecting':'CONNECTING TO ARCADE',
                  'unavailable':'SERVER OFFLINE','lobby':'PRIVATE MULTIPLAYER',
                  'join':'ENTER ROOM CODE',
                  'pause':'PAUSE MENU',
                  'table_choice':'YOUR OPPONENT' if self.snapshot.get('seat')==0 else 'TAKE YOUR SEAT'}[self.screen]
        d.words(header,w/2,h*.325,1.8,TEAL,align='center')
        if self.screen=='profile':
            self.draw_profile(w,h)
            d.words('TYPE A NAME / LEFT OR RIGHT TO CHANGE CHARACTER',w/2,h*.83,1.2,MUTED,align='center')
        if self.screen=='join':
            code = self.join_code.ljust(6,'-')
            for i,letter in enumerate(code):
                x = w/2 + (i-2.5)*49
                d.rect(x-21,h*.398,42,52,DARK)
                d.rect(x-21,h*.398+50,42,2,TEAL if i==len(self.join_code) else NAVY)
                d.words(letter,x,h*.398+16,2.7,PAPER,align='center')
            d.words('CONNECTING' if self.join_pending else 'TYPE THE SIX CHARACTERS FROM YOUR HOST',
                    w/2,h*.487,1.21,MUTED,align='center')
        for i,(label,_) in enumerate(self.buttons()):
            x,y,xx,yy = self.button_bounds(i)
            selected = i==self.selected
            d.rect(x,y,xx-x,yy-y,tint(.16,.115,.22,.97) if selected else DARK)
            d.rect(x,y,3,yy-y,TEAL if selected else MUTED)
            d.words(label,(x+xx)/2,y+11,1.8,PAPER if selected else MUTED,align='center')
        if self.notice and (monotonic()<self.notice_until or self.screen=='unavailable'):
            d.words(self.notice,w/2,h*.92,1.25,PINK,align='center')
        if self.screen=='pause':
            hint = 'ESC RESUME'
            if self.room and any(p['online'] for p in self.snapshot.get('peers', [])):
                hint = 'BOTH PLAYERS PAUSED' if self.snapshot.get('security', {}).get('shared_pause') else 'YOUR FRIEND CAN STILL PLAY'
            d.words(hint,w/2,h*.81,1.25,MUTED,align='center')
        gl.Disable(3042)

    def world(self):
        if not self.room:
            return
        station = self.snapshot.get('station')
        for peer in self.snapshot.get('peers',[]):
            avatar = peer['avatar']
            if avatar not in self.peers:
                continue
            (x,eye_height,z,yaw,pitch),speed,phase = self.peers[avatar]
            yaw = 180-yaw
            role = peer['role']
            clip = 'run' if speed>3.75 else 'walk' if speed>.28 else 'idle'
            height = 0
            if role is not None:
                if station=='connect':
                    x,z,yaw = CONNECT_X+STOOL_X[peer['chair']],CONNECT_Z+1.10,180
                    clip,height = 'sit',.35
                elif station=='battleship':
                    chair = peer['chair']
                    x,z,yaw = TABLE_X,TABLE_Z+(1.09 if chair==0 else -1.09),180 if chair==0 else 0
                    clip,height = 'sit',.22
                elif station=='tron':
                    x,z,yaw = 3.45+(-.42 if role==0 else .42),-5.20,156
                    clip = 'idle'
            security = getattr(self.a,'security',None)
            state = security.state if security else None
            stats = state.get('partner') if state else None
            if stats and not stats['hearts']:
                continue
            held = stats and role is None and avatar not in state['locks']
            angles = None
            if held:
                from worker_shift import BROOM, SIDEARM
                age = max(0,monotonic()-self.snapshot.get('_received_at',monotonic()))
                if state.get('shared_pause'):
                    age = 0
                swing = math.sin(math.pi*min(1,max(0,stats['swing']-age)/.39)) if stats['tool']==BROOM else 0
                aim = max(-78,min(78,pitch))
                upper = (-68 if stats['tool']==SIDEARM else -47)-.54*aim-27*swing
                lower = -101-aim-34*swing
                angles = (upper,lower)
                # Project the observer onto the aiming ray. When the reticle
                # covers the partner, converge the barrel on that same point.
                observer = self.a.camera
                heading,elevation = math.radians(yaw),math.radians(aim)
                depth = ((observer.x-x)*math.sin(heading)+(observer.z-z)*math.cos(heading))*math.cos(elevation)
                depth += (observer.y-eye_height)*math.sin(elevation)
                distance = min(16,max(1.25,depth))/1.06
                sight = (eye_height/1.06+distance*math.sin(elevation),distance*math.cos(elevation))
            body_turn = self.body_offset(avatar,yaw,speed) if role is None else 0
            self.avatars.draw(peer.get('character') or WARDROBES[avatar],x,z,yaw,clip,phase,height,
                              identity=('peer',avatar),look=(body_turn,pitch if role is None else 0),
                              scale=(1.06,1.06,1.06) if stats else (1,1,1),interpolated=True,
                              arm_angles=angles,attachment=(lambda skin,wrist:self.guard_tool(stats,aim,swing,skin,wrist,sight)) if held else None)
            if stats:
                draw_tag(self.a,x,z,peer,(TEAL,PINK)[avatar],avatar in state['locks'])
        called = station=='battleship' and self.snapshot.get('opponent')=='npc'
        if called and self.vale>=1:
            z = TABLE_Z+(1.09 if self.vale_chair==0 else -1.09)
            self.avatars.draw('vale',TABLE_X,z,180 if self.vale_chair==0 else 0,'sit',0,.22)
            return
        booth = (-4.55,-18.61)
        if self.vale<=.055:
            self.avatars.draw('vale',*booth,3,'booth',0,.20)
            return
        if self.vale_chair==1:
            route = (booth,(-4.73,-18.29),(-3.53,-18.65),(-2.15,-18.27),(-.58,-17.62),(0,TABLE_Z-1.09))
        else:
            route = (booth,(-4.73,-18.29),(-3.53,-18.65),(-2.22,-16.88),(-2.15,-14.12),(0,TABLE_Z+1.09))
        travel = max(0,min(1,(self.vale-.055)/.945))
        travel = travel*travel*(3-2*travel)
        x,z,heading = path_pose(route,travel)
        self.avatars.draw('vale',x,z,heading if called else heading+180,'walk',self.vale_phase)

    def guard_tool(self,stats,pitch,swing,skin,wrist,sight):
        from sidearm_view import model, muzzle_flash
        from worker_shift import BROOM, FLASHLIGHT, SIDEARM
        gl,d = self.a.gl,self.a.d
        from view_hands import ViewHands
        if not hasattr(self,'guard_hands'):
            self.guard_hands = {}
        if skin not in self.guard_hands:
            self.guard_hands[skin] = ViewHands(d,skin)
        hands = self.guard_hands[skin]
        if stats['tool']==SIDEARM:
            x,y,z = wrist
            dx,dy,dz = -x-.049,sight[0]-y-.161,sight[1]-z
            gl.Rotatef(math.degrees(math.atan2(dx,dz)),0,1,0)
            pitch = math.degrees(math.atan2(dy,math.hypot(dx,dz)))
        gl.Rotatef(180,0,1,0)
        gl.Rotatef(pitch,1,0,0)
        if stats['tool']==BROOM:
            gl.Rotatef(-23+50*swing,0,0,1)
            gl.Rotatef(-26+30*swing,1,0,0)
            gl.Translatef(-.068,.141,-.026)
            gl.CallList(self.a.worker.broom_mesh)
            hands.grip('broom')
        elif stats['tool']==FLASHLIGHT:
            gl.Rotatef(-94,1,0,0)
            gl.Scalef(-.86,.86,.86)
            gl.Translatef(.080,-.077,-.024)
            self.a.service.torch(0,0,0,0)
            hands.grip('light')
        else:
            gl.Rotatef(12*min(1,stats['gunshot']/.23),1,0,0)
            gl.Scalef(.80,.80,.80)
            gl.Translatef(-.061,.098,-.070)
            model(d,stats['gunshot']*.12)
            hands.grip('sidearm')
            if stats['gunshot']>.12:
                muzzle_flash(d)

    def hud(self,w,h):
        if not self.room:
            return
        d = self.a.d
        if self.rejoin_until or self.snapshot.get('paused'):
            text = 'RECONNECTING' if self.rejoin_until else 'FRIEND DISCONNECTED / MATCH PAUSED'
        elif monotonic()<self.notice_until:
            text = self.notice
        else:
            count = 1+sum(peer['online'] for peer in self.snapshot.get('peers',[]))
            text = f'ROOM {self.room_code}  /  {count}/2 PLAYERS  /  F1 LEAVE'
        if self.a.mode=='table' and self.screen is None and monotonic()>=self.notice_until:
            opponent = self.snapshot.get('opponent')
            if opponent=='npc':
                text = 'ESC  /  CANCEL NPC MATCH'
            elif opponent=='wait' and self.snapshot.get('seat')==0:
                text = f'ROOM {self.room_code}  /  FRIEND TAKES THE OTHER CHAIR'
        width = max(175,len(text)*7.5+20)
        d.rect((w-width)/2,12,width,23,DARK)
        d.words(text,w/2,19,1.20,PAPER,align='center')

    def draw_tron(self,w,h):
        d = self.a.d
        game = self.snapshot.get('game')
        if game and getattr(self.a,'security',None):
            self.draw_security_tron(w,h,game)
            return
        d.rect(0,0,w,h,DARK)
        d.words('TRON',w/2,19,3.1,TEAL,align='center')
        if not game:
            d.words('WAITING FOR SECOND RIDER',w/2,h*.47,2.1,PAPER,align='center')
        else:
            unit = min((w-54)/tron_rules.COLS,(h-128)/tron_rules.ROWS)
            left = (w-unit*tron_rules.COLS)/2
            top = (h-unit*tron_rules.ROWS)/2+12
            d.rect(left-3,top-3,tron_rules.COLS*unit+6,tron_rules.ROWS*unit+6,NAVY)
            d.rect(left,top,tron_rules.COLS*unit,tron_rules.ROWS*unit,DARK)
            for x in range(tron_rules.COLS):
                d.rect(left+x*unit,top,1,unit*tron_rules.ROWS,tint(.16,.14,.25))
            for y in range(tron_rules.ROWS):
                d.rect(left,top+y*unit,unit*tron_rules.COLS,1,tint(.16,.14,.25))
            for color,path in zip((TEAL,PINK),game['paths']):
                for x,y in path:
                    d.rect(left+x*unit+1,top+y*unit+1,unit-2,unit-2,color)
                x,y = path[-1]
                d.rect(left+x*unit+2,top+y*unit+2,unit-4,unit-4,PAPER)
            role = self.snapshot['seat']
            scores = game['scores']
            d.words(f'YOUR SCORE {scores[role]} / {scores[1-role]} FRIEND',w/2,48,1.45,PAPER,align='center')
            if game['winner'] is not None:
                status = 'YOU WIN' if game['winner']==role else 'FRIEND WINS'
            elif game['phase']=='ready':
                status = str(max(1,math.ceil(game['countdown']/.8)))
            elif game['phase']=='result':
                crashed = game['crashed']
                status = 'DOUBLE CRASH' if all(crashed) else 'ROUND LOST' if crashed[role] else 'ROUND WON'
            else:
                status = ''
            if status:
                d.rect(w/2-152,h/2-30,304,60,DARK)
                d.words(status,w/2,h/2-9,2.2,PAPER,align='center')
        d.words('WASD OR ARROWS STEER  /  ESC MENU  /  R REMATCH',w/2,h-22,1.2,MUTED,align='center')


    def draw_security_tron(self,w,h,game):
        from types import SimpleNamespace
        import pygame
        from games import lightcycle as tron

        a,d = self.a,self.a.d
        if not pygame.font.get_init():
            pygame.font.init()
            self.tron_art = None
        if getattr(self,'tron_art',None) is None:
            fonts = tuple(pygame.font.SysFont('courier',size,bold=True) for size in (24,15,34))
            self.tron_art = pygame.Surface(tron.SIZE),tron.make_board(),fonts
        surface,board,fonts = self.tron_art
        tick = (game['phase'],game['round'],tuple(map(len,game['paths'])),
                math.ceil(game['countdown']/.8),game['winner'],self.snapshot.get('paused'),self.snapshot['security'].get('shared_pause'))
        if not a.game_texture or getattr(self,'tron_frame',None)!=tick:
            now = int(monotonic()*1000)
            match = SimpleNamespace(mode='network',paths=game['paths'],
                state=SimpleNamespace(riders=[tron.Rider(path[-1],heading,0)
                    for path,heading in zip(game['paths'],game['headings'])]),
                crashed=game['crashed'],scores=game['scores'],round=game['round'],
                paused_at=now if (self.snapshot.get('paused') or self.snapshot['security'].get('shared_pause')) else None,
                phase='finished' if game['winner'] is not None else game['phase'],
                deadline=now+int(game['countdown']*1000))
            tron.draw(surface,board,fonts,match,0,0,now,False,True)
            pixels = pygame.image.tobytes(surface,'RGBA',True)
            if a.game_size!=tron.SIZE:
                a.clear_cabinet_frame()
                a.game_texture = a.gl.texture(*tron.SIZE,pixels)
                a.game_size = tron.SIZE
            else:
                a.gl.refresh(a.game_texture,*tron.SIZE,pixels)
            self.tron_frame = tick
        d.rect(0,0,w,h,DARK)
        left,top,width,height = a.game_rect(w,h,*tron.SIZE)
        d.rect(left-10,top-10,width+20,height+20,NAVY)
        d.rect(left,top,width,height,PAPER,a.game_texture)
