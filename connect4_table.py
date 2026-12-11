"""Connect Four at Mara's table, rendered entirely in native OpenGL."""

from dataclasses import dataclass
import math
from queue import Empty, SimpleQueue
from threading import Thread
from time import perf_counter

from battleship_table import BRASS, MUTED, PANEL, PAPER, TEAL, color, seat_fov
from games.connect4.ai import COUNT_NAMES, SEARCHES
from games.connect4.game import AI, COLS, HUMAN, ROWS, Board
from table_hands import Hands, ease, motion, return_motion
from multiplayer.motion import ActionTime


from multiplayer.seats import CONNECT_X as X, CONNECT_Z as Z, STOOL_X, STOOL_Z as PLAYER_STOOL_Z

COUNTER_Y = 1.137
MARA_SEAT_Y = .818
PITCH = .072
BOARD_LEFT = -COLS*PITCH/2
BOARD_BOTTOM = COUNTER_Y+.056
BOARD_TOP = BOARD_BOTTOM+ROWS*PITCH
BOARD_DEPTH = .056
BOARD_BLUE = color('385ea3')
RED_DISC = color('ec5a66')
GOLD_DISC = color('f7c16c')
REACH, FALL, RETURN = 1.18,.45,.49
OPPONENT = 'MARA'
MARA_X, MARA_Z = .13,-.735
PLAYER_DISCS = (.38,COUNTER_Y+.034,.28)
MARA_DISCS = (.385,COUNTER_Y+.034,-.257)


def center_x(col):
    return BOARD_LEFT+(col+.5)*PITCH


def center_y(row):
    return BOARD_BOTTOM+(ROWS-row-.5)*PITCH


@dataclass
class Drop:
    player: int
    col: int
    row: int
    age: float = 0
    landed: bool = False


class ConnectFourTable:
    title = 'CONNECT 4'
    tint = BRASS
    seat = (X,1.92,Z+.91,0,-16)
    fov = staticmethod(seat_fov)
    obstacles = ((X-.29,Z+PLAYER_STOOL_Z-.29,.58,.58),
                 (X+MARA_X-.28,Z+MARA_Z-.28,.56,.56))

    def __init__(self, draw, player_hands, *, multiplayer=False):
        self.d,self.gl = draw,draw.gl
        self.player_hands = player_hands
        self.trial_work = False
        self.trial_offer = 0
        self.trial_torch = None
        self.multiplayer = multiplayer
        self.mara_hands = Hands(draw,color('99596c'),color('9f6f57'))
        self.options = tuple(SEARCHES)
        self.algorithm = 1
        if multiplayer:
            self.obstacles = tuple((X+x-.255,Z+PLAYER_STOOL_Z-.255,.51,.51) for x in STOOL_X) + self.obstacles[1:]
        self.geometry = self.gl.GenLists(12)
        for index,compile_mesh in enumerate((
            self.furniture,self.mara_model,
            lambda: self.disc_mesh(RED_DISC),lambda: self.disc_mesh(GOLD_DISC),
            self.mara_legs,self.winning_ring_mesh,self.rack,
            lambda: self.compile_trays(()),lambda: self.compile_trays((0,1)),
            lambda: self.compile_trays((1,0)),self.mara_standing_leg,self.mara_standing_shoe,
        )):
            self.gl.NewList(self.geometry+index,4864)
            compile_mesh()
            self.gl.EndList()
        self.net_role = None
        self.net_send = None
        self.net_state = None
        self.net_paused = False
        self.net_vote = False
        self.net_status = 'WAITING FOR YOUR FRIEND'
        self.net_chair = None
        self.net_chairs = ()
        self.rack_x = 0
        self.rack_from = self.rack_goal = 0
        self.rack_progress = 1
        self.action_time = ActionTime()
        self.mara_clock = 0
        self.mara_arrival = 0
        self.reset()

    def net_sync(self,state):
        if state is None:
            self.reset()
            return
        self.board.grid = state['grid']
        self.board.history = state['history']
        self.board.heights = [sum(bool(row[col]) for row in self.board.grid) for col in range(COLS)]
        self.turn = state['turn']+1
        move = state['move']
        if move:
            key = (move['role']+1,move['col'],move['row'])
            age = self.action_time.sync(key,move['age'])
            self.drop = Drop(*key,age,move['landed'])
        else:
            self.action_time.sync(None)
            self.drop = None

    def reset(self):
        self.action_time.sync(None)
        self.board = Board()
        self.column = 3
        self.turn = HUMAN
        self.drop = None
        self.answer = None
        self.think = 0
        self.stats = None

    @property
    def rack_target(self):
        if not self.net_state or len(self.net_chairs)!=2:
            return 0
        turn = self.net_state['turn']
        return STOOL_X[self.net_chairs[turn]]*.88

    def animate_presence(self,dt,called):
        if called:
            self.mara_arrival = min(1,self.mara_arrival+dt/1.15)
        else:
            self.mara_arrival = max(0,self.mara_arrival-dt/1.15)
            if self.mara_arrival==0:
                self.mara_clock += dt
        target = self.rack_target
        if target!=self.rack_goal:
            self.rack_from,self.rack_goal = self.rack_x,target
            self.rack_progress = 0
        self.rack_progress = min(1,self.rack_progress+dt/.43)
        self.rack_x = self.rack_from+(target-self.rack_from)*ease(self.rack_progress)
        if self.net_send and self.drop:
            self.drop.age = self.action_time.advance(dt,self.net_paused)

    def can_sit(self,camera):
        dx,dz = X-camera.x,Z+.77-camera.z
        yaw = math.radians(camera.yaw)
        distance = math.hypot(dx,dz)
        return (camera.z>Z+1.02 and .01<distance<2.62
                and (math.sin(yaw)*dx-math.cos(yaw)*dz)/distance>.76)

    def key(self,key):
        if self.net_send:
            if key == 15:
                self.net_send('rematch')
            elif key in (123,124):
                self.column = min(COLS-1,max(0,self.column+(-1 if key==123 else 1)))
            elif key in (36,49,76):
                self.play()
            return
        if key == 15:
            self.reset()
        elif key == 48 and (not self.board.history and self.drop is None or self.board.is_game_over()):
            self.algorithm = (self.algorithm+1)%len(self.options)
            self.reset()
        elif key in (123,124):
            self.column = min(COLS-1,max(0,self.column+(-1 if key==123 else 1)))
        elif key in (36,49,76):
            self.play()

    def point(self,mx,my,w,h,camera,fire=False):
        half = math.tan(math.radians(self.fov(w,h))/2)
        u = (2*mx/w-1)*half*w/h
        v = (1-2*my/h)*half
        pitch = math.radians(camera.pitch)
        sn,cs = math.sin(pitch),math.cos(pitch)
        forward = cs-v*sn
        yaw = math.radians(camera.yaw)
        dx = math.cos(yaw)*u+math.sin(yaw)*forward
        dz = math.sin(yaw)*u-math.cos(yaw)*forward
        if dz>=0:
            return
        travel = (Z+BOARD_DEPTH/2-camera.z)/dz
        x = camera.x-X+dx*travel-self.rack_x
        y = camera.y+(sn+v*cs)*travel
        col = math.floor((x-BOARD_LEFT)/PITCH)
        if 0<=col<COLS and BOARD_BOTTOM-.04<=y<=BOARD_TOP+.065:
            self.column = col
            if fire:
                self.play()

    def play(self):
        if self.net_send:
            if self.net_state and not self.net_paused and self.net_state['winner'] is None and self.drop is None and self.turn==self.net_role+1 and not self.net_state['handoff'] and abs(self.rack_x-self.rack_target)<.025:
                self.net_send('drop',col=self.column)
            return
        if self.drop is None and self.turn==HUMAN and not self.board.is_game_over():
            if self.board.is_valid_move(self.column):
                self.reset_drop(HUMAN,self.column)

    def reset_drop(self,player,col):
        self.drop = Drop(player,col,ROWS-1-self.board.heights[col])

    def start_search(self):
        self.think = .85
        self.answer = SimpleQueue()
        board,answer = self.board.copy(),self.answer
        search = SEARCHES[self.options[self.algorithm]]

        def choose():
            start = perf_counter()
            try:
                col,_,count = search(board,AI)
                answer.put((col,count,perf_counter()-start))
            except Exception:
                answer.put((None,None,None))

        Thread(target=choose,daemon=True,name='After Hours Connect Four AI').start()

    def update(self,dt):
        if self.drop is not None:
            action = self.drop
            action.age += dt
            if action.age >= REACH+FALL and not action.landed:
                self.board.drop(action.col,action.player)
                action.landed = True
            if action.age >= REACH+FALL+RETURN:
                self.drop = None
                if not self.board.is_game_over():
                    self.turn = AI if action.player==HUMAN else HUMAN
                    if self.turn==AI:
                        self.start_search()
        elif self.answer is not None:
            self.think -= dt
            if self.think>0:
                return
            try:
                col,count,seconds = self.answer.get_nowait()
            except Empty:
                return
            self.answer = None
            self.stats = (count,seconds) if count is not None else None
            if not self.board.is_valid_move(col):
                col = min(self.board.legal_moves(),key=lambda move: abs(3-move))
            self.reset_drop(AI,col)

    def furniture(self):
        d = self.d
        metal = color('322b3a')
        seats = tuple((x,PLAYER_STOOL_Z,.74) for x in STOOL_X) if self.multiplayer else ((0,PLAYER_STOOL_Z,.74),)
        for x,z,seat_height in (*seats,(MARA_X,MARA_Z,MARA_SEAT_Y-.064)):
            radius = .244 if self.multiplayer else .278
            d.cylinder(x,0,z,.24,.055,metal,24)
            d.cylinder(x,.054,z,.061,seat_height-.13,color('94838b'),20)
            d.cylinder(x,seat_height-.092,z,radius-.004,.033,color('4b3b50'),24)
            d.cylinder(x,seat_height-.059,z,radius,.059,color('8f546d'),28,radius-.023)
            d.cylinder(x,.22,z,.158,.025,color('61535f'),20)
    def compile_trays(self,chairs):
        d = self.d
        if len(chairs)==2:
            positions = tuple((STOOL_X[chair]*1.55,.30,tint)
                              for chair,tint in zip(chairs,(RED_DISC,GOLD_DISC)))
        else:
            positions = ((PLAYER_DISCS[0],PLAYER_DISCS[2],RED_DISC),
                         (MARA_DISCS[0],MARA_DISCS[2],GOLD_DISC))
        for x,z,tint in positions:
            d.rounded_box(x-.092,COUNTER_Y+.002,z-.070,.184,.013,.140,color('353451'),.010)
            for i in range(4):
                dx = (i%3-1)*.051
                dz = (i//3-.5)*.054
                d.cylinder(x+dx,COUNTER_Y+.015,z+dz,.029,.015,tint,22)

    def disc_trays(self):
        variant = self.net_chairs[0]+1 if self.net_state and len(self.net_chairs)==2 else 0
        self.gl.CallList(self.geometry+7+variant)

    def mara_standing_leg(self):
        self.d.ellipsoid(0,0,0,.070,.45,.077,color('394859'),16)

    def mara_standing_shoe(self):
        self.d.rounded_box(-.055,0,-.059,.11,.070,.19,color('292636'),.022)

    def rack(self):
        d = self.d
        light = color('6586c5')
        dark = color('263f78')
        side = color('293c6c')
        left = BOARD_LEFT
        width = COLS*PITCH
        d.rounded_box(left-.086,COUNTER_Y+.001,-.103,width+.172,.058,.206,side,.020)
        for x in (left-.078,left+width+.025):
            d.rounded_box(x,BOARD_BOTTOM-.020,-.062,.050,ROWS*PITCH+.044,.124,BOARD_BLUE,.017)
        for row in range(ROWS):
            y = center_y(row)
            for col in range(COLS):
                x = center_x(col)
                for i in range(24):
                    a,b = i*math.tau/24,(i+1)*math.tau/24
                    vectors = ((math.cos(a),math.sin(a)),(math.cos(b),math.sin(b)))
                    inner,outer = [],[]
                    for vx,vy in vectors:
                        shell = (PITCH/2)/max(abs(vx),abs(vy))
                        inner.append((x+.029*vx,y+.029*vy))
                        outer.append((x+shell*vx,y+shell*vy))
                    for face,tint in ((-BOARD_DEPTH/2,dark),(BOARD_DEPTH/2,BOARD_BLUE)):
                        d.poly(tuple((px,py,face) for px,py in (inner[0],inner[1],outer[1],outer[0])),tint)
                    d.poly(((inner[0][0],inner[0][1],-BOARD_DEPTH/2),
                            (inner[1][0],inner[1][1],-BOARD_DEPTH/2),
                            (inner[1][0],inner[1][1],BOARD_DEPTH/2),
                            (inner[0][0],inner[0][1],BOARD_DEPTH/2)),side)
        for i in range(COLS+1):
            x = left+i*PITCH
            d.box(x-.002,BOARD_TOP,-BOARD_DEPTH/2,.004,.021,BOARD_DEPTH,light)
        d.wall(left,BOARD_BOTTOM-.013,BOARD_DEPTH/2+.001,width,.013,light)

    def disc_mesh(self,tint):
        d,gl = self.d,self.gl
        gl.PushMatrix()
        gl.Rotatef(90,1,0,0)
        d.cylinder(0,-.019,0,.028,.038,tint,28)
        d.cylinder(0,.019,0,.026,.003,tint,28)
        d.cylinder(0,-.021,0,.027,.002,tint,28)
        gl.PopMatrix()

    def disc(self,player,x,y,z=0):
        self.gl.PushMatrix()
        self.gl.Translatef(x,y,z)
        self.gl.CallList(self.geometry+(2 if player==HUMAN else 3))
        self.gl.PopMatrix()

    def winning_ring_mesh(self):
        # Draw on the rack's faces so the edges stay visible at oblique angles.
        for face in (-1,1):
            z = face*(BOARD_DEPTH/2+.002)
            for inner,outer,tint in (
                (.025,.028,color('effff8')),
                (.028,.034,color('63fff0')),
                (.034,.0355,color('183748')),
            ):
                for segment in range(32):
                    a = segment*math.tau/32
                    b = (segment+1)*math.tau/32
                    self.d.poly(tuple((r*math.cos(t),r*math.sin(t),z)
                                      for r,t in ((outer,a),(outer,b),(inner,b),(inner,a))),tint)

    def mara_legs(self):
        d = self.d
        d.ellipsoid(0,0,0,.166,.067,.123,color('354052'),18)
        for side in (-1,1):
            x = side*.095
            d.ellipsoid(x,-.027,.177,.074,.066,.192,color('394859'),18)
            d.ellipsoid(x,-.242,.320,.051,.212,.057,color('394859'),18)
            d.rounded_box(x-.053,-.562,.263,.106,.078,.195,color('292636'),.025)

    def mara_model(self):
        d,gl = self.d,self.gl
        skin = color('a7755d')
        hair = color('382c3c')
        plum = color('8d536b')
        d.lathe(((-.045,.152,.102,0),(.075,.139,.092,.018),
                 (.242,.151,.107,.033),(.399,.206,.104,.031),
                 (.483,.173,.088,.026),(.536,.076,.055,.024)),plum,28)
        d.lathe(((.479,.057,.054,.030),(.548,.056,.050,.041),
                 (.629,.049,.042,.043)),skin,22)
        for side in (-1,1):
            d.poly(((side*.048,.522,.090),(side*.123,.476,.127),
                    (side*.079,.395,.146),(side*.028,.454,.137)),color('b37081'))
        d.wall(-.003,.192,.145,.006,.22,color('71475f'))
        for y in (.233,.297,.361):
            d.ellipsoid(0,y,.145,.011,.011,.005,BRASS,10)
        # Sculpted head, curled hair and small brass studs.
        gl.PushMatrix()
        gl.Translatef(0,.591,.047)
        d.ellipsoid(0,.190,-.034,.122,.137,.108,hair,28)
        d.ellipsoid(.076,.230,-.106,.063,.070,.060,hair,20)
        d.lathe(((0,.044,.054,.027),(.031,.079,.081,.023),
                 (.071,.094,.097,.016),(.119,.106,.103,.007),
                 (.182,.104,.097,.003),(.234,.093,.085,-.003),
                 (.257,.071,.065,-.009)),skin,32)
        for side in (-1,1):
            d.ellipsoid(side*.098,.092,-.014,.017,.032,.015,skin,16)
            d.ellipsoid(side*.103,.073,-.007,.007,.008,.006,BRASS,12)
            x = side*.043
            d.ellipsoid(x,.139,.098,.020,.006,.008,color('d5bb9e'),16)
            d.ellipsoid(x,.139,.106,.006,.006,.004,color('402f3c'),12)
            d.ellipsoid(x,.160,.102,.019,.004,.004,hair,14)
        d.ellipsoid(0,.107,.112,.015,.027,.021,skin,18)
        d.ellipsoid(0,.062,.105,.023,.005,.005,color('8e4e55'),16)
        for i in range(7):
            x = -.083+i*.021
            d.ellipsoid(x,.213+math.cos(i*.65)*.019,.040,.035,.049,.059,hair,16)
        gl.PopMatrix()

    def mara(self,tip,grip,engagement):
        gl = self.gl
        lean = .105*engagement
        gl.PushMatrix()
        gl.Translatef(MARA_X,MARA_SEAT_Y,MARA_Z)
        gl.CallList(self.geometry+4)
        gl.Translatef(-.045*engagement,0,0)
        gl.Rotatef(12*engagement,1,0,0)
        gl.CallList(self.geometry+1)
        gl.PopMatrix()
        shoulder_y = MARA_SEAT_Y+.415
        hand = tip or (.335,COUNTER_Y+.034,-.272)
        self.mara_hands.reach((MARA_X-.145-.045*engagement,shoulder_y,MARA_Z+.075+lean),
                              hand,back=(.005,.067,-.062),pole=(-.75,-.75,-.28),
                              roll=13,grip=grip)
        self.mara_hands.reach((MARA_X+.145-.045*engagement,shoulder_y,MARA_Z+.075+lean),
                              (.510,COUNTER_Y+.022,-.258),back=(.026,.035,-.085),
                              pole=(.75,-.73,-.27),roll=-14)

    def mara_at_work(self,offer=0):
        d,gl = self.d,self.gl
        t = self.mara_clock%13
        shelf = ease((t-5.0)/1.0)*(1-ease((t-10.5)/1.0))
        shelf *= 1-offer
        travel = ease(self.mara_arrival/.67)*(1-offer)
        settle = ease((self.mara_arrival-.63)/.37)*(1-offer)
        x = (.78-.16*shelf)*(1-travel)+MARA_X*travel+.015*offer
        z = (-.82-.36*shelf)*(1-travel)+MARA_Z*travel+.205*offer
        hip = .91+(MARA_SEAT_Y-.91)*settle+.058*offer
        yaw = 177*shelf*(1-travel)
        phase = math.sin(self.mara_arrival*12)*math.sin(travel*math.pi)
        gl.PushMatrix()
        gl.Translatef(x,hip,z)
        gl.Rotatef(yaw,0,1,0)
        gl.CallList(self.geometry+1)
        if settle>.66:
            gl.CallList(self.geometry+4)
        else:
            for side in (-1,1):
                step = side*phase*.15
                gl.PushMatrix()
                gl.Translatef(side*.091,-hip+.017,step)
                gl.CallList(self.geometry+11)
                gl.Translatef(0,hip*.52-.017,0)
                gl.Scalef(1,hip,1)
                gl.CallList(self.geometry+10)
                gl.PopMatrix()
        sweep = .15*math.sin(t*3.2)*(1-shelf)*(1-travel)
        hand_y = .265+.25*shelf
        target = ((.03+sweep)*(1-offer)-.145*offer,hand_y+.055*offer,.41-.065*travel+.16*offer)
        self.trial_torch = (x+target[0],hip+target[1],z+target[2]-.040)
        self.mara_hands.reach((-.15,.423,.058),target,
                              back=(.015,.055,-.062),pole=(-.75,-.70,.12),roll=10,grip=.32)
        self.mara_hands.reach((.16,.415,.050),(.184,.18+.19*shelf,.21),
                              back=(.015,.047,-.050),pole=(.75,-.70,.12),roll=-13)
        if shelf<.25 and travel<.25 and offer<.18:
            d.rounded_box(sweep-.018,COUNTER_Y-hip+.008,.36,.093,.013,.072,color('c9aba6'),.006)
        gl.PopMatrix()

    def animation(self):
        move = self.drop
        if move is None:
            return None,None,0,0
        x = self.rack_x+center_x(move.col)
        player = move.player==HUMAN
        if self.net_send and self.net_state:
            side = STOOL_X[self.net_chairs[move.player-1]]
            source = (side*1.55,COUNTER_Y+.034,.30)
            sign = 1
            idle = (side,COUNTER_Y+.065,.48)
        else:
            source = PLAYER_DISCS if player else MARA_DISCS
            sign = 1 if player else -1
            idle = (.46,COUNTER_Y+.065,.48) if player else (.335,COUNTER_Y+.034,-.272)
        pickup = (source[0],source[1]+.019,source[2])
        release = (x,BOARD_TOP+.071,0)
        pickup_end = .32
        if move.age<pickup_end:
            hand = motion(idle,pickup,move.age/pickup_end,lift=.008)
            grip = ease((move.age-.19)/.13)
            return hand,None,grip,0
        if move.age<REACH:
            progress = (move.age-pickup_end)/(REACH-pickup_end)
            # Raise the piece before it travels across the lip of the rack.
            transport = ease(progress)
            rise = ease(progress/.69)
            hand = (pickup[0]+(release[0]-pickup[0])*transport,
                    pickup[1]+(release[1]-pickup[1])*rise,
                    pickup[2]+(release[2]-pickup[2])*transport)
            return hand,(hand[0],hand[1]-.031,hand[2]),1,rise
        passed = move.age-REACH
        clear = (x,release[1]+.042,sign*.105)
        hand = return_motion(release,clear,idle,passed/RETURN)
        t = min(1,passed/FALL)
        chip = None if move.landed else (x,release[1]-.031+(center_y(move.row)-release[1]+.031)*t*t,0)
        return hand,chip,1-ease(passed/.13),1-ease(passed/RETURN)

    def world(self,elapsed,seated):
        d,gl = self.d,self.gl
        gl.PushMatrix()
        gl.Translatef(X,0,Z)
        gl.CallList(self.geometry)
        hand,chip,grip,engagement = self.animation()
        move = self.drop
        mara_turn = move is not None and move.player==AI
        if self.trial_offer:
            self.mara_at_work(self.trial_offer)
        elif self.trial_work or (self.multiplayer and self.mara_arrival < 1):
            self.mara_at_work()
        else:
            self.mara(hand if mara_turn else None,grip if mara_turn else 0,engagement if mara_turn else 0)
        self.disc_trays()
        if move is not None:
            if self.net_send and len(self.net_chairs)==2:
                side = STOOL_X[self.net_chairs[move.player-1]]
                local_sleeve = (side,1.23,.96) if seated and move.player==self.net_role+1 else None
                self.player_hands.reach((side*.61,1.57,.88-engagement*.065),hand,
                                        back=(side*.08,.062,.052),pole=(side*2,-.85,.22),
                                        roll=side*-28,grip=grip,sleeve_origin=local_sleeve)
            elif move.player==HUMAN and seated:
                self.player_hands.player(hand,shoulder_z=.722-engagement*.10,
                                         shoulder_y=1.604,camera_z=.91,grip=grip,down=.94)
            if chip is not None:
                self.disc(move.player,*chip)
        elif self.net_state and len(self.net_chairs)==2 and abs(self.rack_x-self.rack_target)>.028:
            outgoing = STOOL_X[self.net_chairs[1-self.net_state['turn']]]
            edge = self.rack_x + math.copysign(.226,outgoing)
            self.player_hands.reach((outgoing*.62,1.53,.86),(edge,COUNTER_Y+.09,.10),
                                    back=(0,.055,.071),pole=(outgoing*2,-.75,.23),roll=-12,grip=.52)
        gl.Translatef(self.rack_x,0,0)
        gl.CallList(self.geometry+6)
        for row,line in enumerate(self.board.grid):
            for col,player in enumerate(line):
                if player:
                    self.disc(player,center_x(col),center_y(row))
        can_choose = (self.net_state is not None and self.turn==self.net_role+1
                      if self.net_send else self.turn==HUMAN)
        if seated and not self.board.is_game_over() and can_choose and self.drop is None:
            x = center_x(self.column)
            tint = TEAL if self.board.is_valid_move(self.column) else RED_DISC
            d.poly(((x-.021,BOARD_TOP+.058,.053),(x+.021,BOARD_TOP+.058,.053),
                    (x,BOARD_TOP+.023,.053)),tint)
        if self.board.last_move_won():
            for row,col in self.board.winning_cells():
                gl.PushMatrix()
                gl.Translatef(center_x(col),center_y(row),0)
                gl.CallList(self.geometry+5)
                gl.PopMatrix()
        gl.PopMatrix()

    def hud(self,w,h):
        d = self.d
        d.rect(27,25,240,67,PANEL)
        d.rect(27,25,3,67,BRASS)
        d.words('CONNECT 4',42,37,2.65,PAPER)
        d.words('TWO PLAYERS' if self.net_send else self.options[self.algorithm].upper(),43,69,1.26,BRASS)
        d.rect(w-214,25,187,67,PANEL)
        d.words('FRIEND' if self.net_send else OPPONENT,w-44,38,1.8,BRASS,align='right')
        d.words('ESC MENU',w-44,68,1.22,PAPER,align='right')
        winner = self.board.winner()
        if self.net_send:
            if not self.net_state:
                status = self.net_status
            elif self.net_paused:
                status = 'MATCH PAUSED'
            elif abs(self.rack_x-self.rack_target)>.025 and not winner and not self.board.is_full():
                status = 'PASSING THE BOARD'
            elif self.drop:
                status = 'DROPPING IN COLUMN '+str(self.drop.col+1)
            elif winner:
                status = 'YOU WIN' if winner==self.net_role+1 else 'FRIEND WINS'
            elif self.board.is_full():
                status = 'DRAW'
            else:
                status = 'YOUR TURN' if self.turn==self.net_role+1 else 'FRIEND TURN'
        elif self.drop is not None:
            status = ('YOU' if self.drop.player==HUMAN else OPPONENT)+' DROP / COLUMN '+str(self.drop.col+1)
        elif winner:
            status = 'YOU WIN' if winner==HUMAN else 'MARA WINS'
        elif self.board.is_full():
            status = 'DRAW'
        elif self.turn==AI:
            status = 'MARA IS THINKING'
        else:
            status = 'YOUR TURN / COLUMN '+str(self.column+1)
        width = min(590,w-48)
        d.rect((w-width)/2,h-77,width,53,PANEL)
        d.rect((w-width)/2,h-77,width,2,TEAL)
        d.words(status,w/2,h-64,1.68,TEAL,align='center')
        if self.net_send and not self.net_state:
            controls = 'ESC  /  MENU'
        elif self.net_send:
            controls = ('WAITING FOR REMATCH' if self.net_vote else 'R REMATCH') if self.board.is_game_over() else 'CLICK A COLUMN OR USE ARROWS + SPACE'
        elif not self.board.history:
            controls = 'CLICK OR ARROWS + SPACE / TAB CHANGE AI'
        elif self.board.is_game_over():
            controls = 'R REMATCH / TAB CHANGE AI'
        else:
            controls = 'CLICK OR ARROWS + SPACE / R RESTART'
        d.words(controls,w/2,h-42,1.22,PAPER,align='center')
        if self.stats is not None:
            count,seconds = self.stats
            kind = COUNT_NAMES[self.options[self.algorithm]].upper()
            d.words(f'LAST AI / {count} {kind} / {seconds:.2f}S',w/2,h-99,1.1,MUTED,align='center')
