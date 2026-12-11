"""OpenGL scenery and controls for After Hours' Battleship table."""

from dataclasses import dataclass
import math
import random

from original.games import battleship_rules as rules
from original.table_hands import Hands, ease, motion, return_motion
from original.multiplayer.motion import ActionTime


def color(value):
    return tuple(channel / 255 for channel in bytes.fromhex(value)) + (1.0,)


BRASS = color('d9a96e')
TEAL = color('7de5db')
PAPER = color('f4dfc6')
RED = color('ef7169')
PANEL = (*color('151521')[:3], .96)
MUTED = color('b2a1b8')

from original.multiplayer.seats import BATTLE_X as TABLE_X, BATTLE_Z as TABLE_Z
CELL = .055
GRID_X, GRID_Z = -.425, -.55
CASE_X = -.024
CASE_SCALE = .748
CASE_FORWARD = .279
TABLETOP_Y = .894
TRAY_ORIGIN = (1.001,.759)
LID_ORIGIN = (1.044,.148)
LID_ANGLE = 80
LID_DEPTH_SCALE = .82
CHAIR_WIDTH = .66
CHAIR_DEPTH = .66
CHAIR_FRONT = .99
CHAIR_SEAT_Y = .598
VALE_HIP_Y = CHAIR_SEAT_Y+.061
VALE_HIP_Z = -1.264
PLAYER_CHAIR = (TABLE_X-CHAIR_WIDTH/2,TABLE_Z+CHAIR_FRONT,CHAIR_WIDTH,CHAIR_DEPTH)
OPPONENT_CHAIR = (TABLE_X-CHAIR_WIDTH/2,TABLE_Z-CHAIR_FRONT-CHAIR_DEPTH,CHAIR_WIDTH,CHAIR_DEPTH)
SEAT = (TABLE_X-.020, 1.77, TABLE_Z+1.375, 0, -31)
SEAT_FOV = 61


FACE_RINGS = (
    (0,.040,.048,.027),(.015,.061,.066,.025),(.045,.085,.085,.018),
    (.077,.102,.097,.013),(.109,.114,.105,.010),(.143,.119,.108,.008),
    (.172,.112,.106,.007),(.196,.116,.107,.004),(.222,.117,.109,.001),
    (.250,.111,.105,-.001),(.277,.095,.093,-.003),(.292,.073,.078,-.005),
)


def blend(a,b,t):
    return tuple(x+(y-x)*t for x,y in zip(a,b))


def bell(x,width):
    return math.exp(-(x/width)**2)


def face_relief(x,y):
    return (
        .034*bell(x,.021)*bell(y-.128,.020)
        + .017*bell(x,.014)*bell(y-.162,.041)
        + .007*bell(abs(x)-.021,.010)*bell(y-.111,.012)
        + .007*bell(abs(x)-.056,.025)*bell(y-.127,.026)
        - .005*bell(abs(x)-.049,.025)*bell(y-.171,.014)
        + .008*bell(x,.037)*bell(y-.073,.022)
    )


def seat_fov(width, height):
    half = math.tan(math.radians(SEAT_FOV)/2)
    return math.degrees(2*math.atan(half*max(1,1.4*height/width)))

KEYS = {
    123: 'LEFT', 124: 'RIGHT', 125: 'DOWN', 126: 'UP',
    36: 'FIRE', 49: 'FIRE', 76: 'FIRE', 15: 'ROTATE',
    0: 'AUTO', 51: 'UNDO', 4: 'HEATMAP', 17: 'HINT', 48: 'BACK',
}


THINK_TIMES = (1.85,1.30,.90)
PEG_RELEASE = .94
PEG_RETURN = .45
AI_RESULT_TIME = 1.02
AI_HIGHLIGHT_TIME = 2.35


@dataclass
class Shot:
    actor: str
    row: int
    col: int
    age: float = 0
    committed: bool = False


class BattleshipTable:
    title = 'BATTLESHIP'
    tint = TEAL
    seat = SEAT
    fov = staticmethod(seat_fov)
    obstacles = ((TABLE_X-1.62,TABLE_Z-.94,3.24,1.88),OPPONENT_CHAIR,PLAYER_CHAIR)

    def __init__(self, draw, wood_texture, player_hands):
        self.d = draw
        self.gl = draw.gl
        self.wood_texture = wood_texture
        self.game = rules.Game(random.Random())
        self.player_hands = player_hands
        self.net_role = None
        self.net_chair = None
        self.net_send = None
        self.net_state = None
        self.net_paused = False
        self.net_vote = False
        self.net_status = 'WAITING FOR YOUR FRIEND'
        self.net_vale_away = False
        self.vale_hands = Hands(draw,color('385269'),color('b88b78'))
        self.shot = None
        self.action_time = ActionTime()
        self.waiting = 0
        self.impact = None
        self.impact_age = 0
        self.geometry = self.gl.GenLists(9)
        self.gl.NewList(self.geometry, 4864)
        self.furniture()
        self.gl.EndList()
        for index, peg in enumerate(('dfd5bb', 'f07c65', 'daac65'), start=1):
            self.gl.NewList(self.geometry+index, 4864)
            self.d.cylinder(0, 0, 0, .011, .018, color(peg), 8, .007)
            self.d.cylinder(0, .017, 0, .009, .007, color(peg), 8, .012)
            self.gl.EndList()
        self.gl.NewList(self.geometry+4,4864)
        self.mold(False)
        self.mold(True)
        for x in (-.501,.472):
            self.d.box(x,.947,.102,.057,.113,.086,color('287ed9'))
        self.gl.EndList()
        self.gl.NewList(self.geometry+5,4864)
        self.captain_head()
        self.gl.EndList()
        self.gl.NewList(self.geometry+6,4864)
        self.captain_clothes()
        self.gl.EndList()
        self.gl.NewList(self.geometry+7,4864)
        self.captain_hand()
        self.gl.EndList()
        self.gl.NewList(self.geometry+8,4864)
        self.captain_legs()
        self.gl.EndList()

    def can_sit(self, camera):
        dx, dz = TABLE_X-camera.x, TABLE_Z+.55-camera.z
        direction = math.radians(camera.yaw)
        distance = math.hypot(dx, dz)
        return (
            camera.z > TABLE_Z+.83 and .01 < distance < 2.85
            and (math.sin(direction)*dx-math.cos(direction)*dz)/distance > .76
        )

    def key(self, key):
        action = KEYS.get(key)
        if self.net_send:
            if not self.net_state or self.net_paused:
                return False
            if action=='FIRE':
                self.fire()
            elif self.game.state=='PLACE' and action in ('AUTO','UNDO'):
                self.net_send(action.lower())
            elif self.game.state=='GAMEOVER' and action=='ROTATE':
                self.net_send('rematch')
            elif action in ('UP','DOWN','LEFT','RIGHT') or (action=='ROTATE' and self.game.state=='PLACE'):
                self.game.dispatch(action)
            return False
        if action == 'FIRE':
            self.fire()
        elif action and (self.shot is None or action in ('HEATMAP','HINT')):
            state = self.game.state
            self.game.dispatch(action)
            if self.game.state != state:
                self.clear_turn()
        if not self.game.running:
            self.game.running = True
            return True
        return False

    def sync_remote_shot(self,move,role):
        if move:
            key = ('player' if move['role']==role else 'ai',move['row'],move['col'])
            age = self.action_time.sync(key,move['age'])
            self.shot = Shot(*key,age,move['result'] is not None)
        else:
            self.action_time.sync(None)
            self.shot = None

    def advance_remote_shot(self,dt):
        if self.shot:
            self.shot.age = self.action_time.advance(dt,self.net_paused)

    def clear_turn(self):
        self.action_time.sync(None)
        self.shot = None
        self.waiting = 0
        self.impact = None
        self.impact_age = 0

    def fire(self):
        g = self.game
        if self.net_send:
            if not self.net_state or self.net_paused or self.shot:
                return
            row,col = g.cursor
            if g.state=='PLACE' and not self.net_state['ready'][self.net_role]:
                if g.placing_ready:
                    self.net_send('ready')
                else:
                    self.net_send('place',row=row,col=col,horizontal=g.place_horiz)
            elif g.state=='BATTLE' and g.turn=='player':
                self.net_send('fire',row=row,col=col)
            return
        if self.shot is not None:
            return
        if g.state != 'BATTLE':
            state = g.state
            g.dispatch('FIRE')
            if g.state != state:
                self.clear_turn()
            return
        if g.turn != 'player' or self.waiting>0:
            return
        r,c = g.cursor
        if (r,c) in g.enemy_board.shots:
            g.dispatch('FIRE')
        else:
            self.shot = Shot('player',r,c)

    def update(self,dt):
        g = self.game
        g.update(dt,advance_ai=False)
        if self.impact is not None:
            self.impact_age += dt
            if self.impact_age >= AI_HIGHLIGHT_TIME:
                self.impact = None
        if self.shot:
            shot = self.shot
            shot.age += dt
            if not shot.committed and shot.age>=PEG_RELEASE:
                if shot.actor=='player':
                    g.cursor[:] = shot.row,shot.col
                    g.dispatch('FIRE')
                else:
                    g._ai_fire((shot.row,shot.col))
                    self.impact = tuple(g.effects[-1][1:3])
                    self.impact_age = 0
                shot.committed = True
            if shot.age>=PEG_RELEASE+PEG_RETURN:
                self.shot = None
                if g.state=='BATTLE':
                    self.waiting = THINK_TIMES[g.speed_index] if shot.actor=='player' else AI_RESULT_TIME
        elif g.state=='BATTLE':
            self.waiting = max(0,self.waiting-dt)
            if self.waiting == 0 and g.turn=='ai':
                self.shot = Shot('ai',*g.ai.choose())

    def point(self, mouse_x, mouse_y, width, height, camera, fire=False):
        """Intersect the pointer ray with either the tray or the tilted lid."""
        g = self.game
        if self.shot is not None:
            return
        if g.state == 'PLACE' and not g.placing_ready:
            board = 'player'
        elif g.state == 'BATTLE':
            board = 'enemy'
        else:
            return
        yaw, pitch = math.radians(camera.yaw), math.radians(camera.pitch)
        sx, cx = math.sin(yaw), math.cos(yaw)
        sy, cy = math.sin(pitch), math.cos(pitch)
        half = math.tan(math.radians(seat_fov(width,height))/2)
        u = (2*mouse_x/width-1)*half*width/height
        v = (1-2*mouse_y/height)*half
        dx, dy, dz = sx*(cy-v*sy)+u*cx, sy+v*cy, -cx*(cy-v*sy)+u*sx
        targeting = board == 'enemy'
        origin_y,origin_z = LID_ORIGIN if targeting else TRAY_ORIGIN
        angle = math.radians(LID_ANGLE if targeting else 0)
        sn,cs = math.sin(angle),math.cos(angle)
        surface_y = TABLETOP_Y+(origin_y-TABLETOP_Y)*CASE_SCALE
        surface_z = CASE_FORWARD+origin_z*CASE_SCALE
        oy,oz = camera.y-surface_y,camera.z-TABLE_Z-surface_z
        normal_speed = dy*cs+dz*sn
        if abs(normal_speed) < 1e-8:
            return
        distance = -(oy*cs+oz*sn)/normal_speed
        if distance <= 0:
            return
        local_x = (camera.x+distance*dx-TABLE_X-CASE_X)/CASE_SCALE
        local_z = (-(oy+distance*dy)*sn+(oz+distance*dz)*cs)/CASE_SCALE
        col = math.floor((local_x-GRID_X)/CELL)
        if targeting:
            local_z /= LID_DEPTH_SCALE
        row = math.floor((local_z-GRID_Z)/CELL)
        if rules.in_bounds(row, col):
            if board == 'player':
                _, length = rules.FLEET[g.place_index]
                if (col if g.place_horiz else row)+length > rules.GRID:
                    return
            g.cursor[:] = row, col
            if fire:
                self.fire()

    def furniture(self):
        d = self.d
        wood = color('54364b')
        trim = color('8e5861')
        dark = color('292434')
        d.box(-1.57,.787,-.89,3.14,.063,1.78,wood)
        d.rounded_box(-1.62,.83,-.94,3.24,.061,1.88,trim,.028)
        d.floor(-1.58,.893,-.90,3.16,1.8,color('664b5b'),self.wood_texture,(1.1,1))
        for x in (-1.36,1.22):
            for z in (-.71,.59):
                d.box(x,0,z,.14,.72,.14,dark)
                d.box(x-.023,.034,z-.023,.186,.048,.186,trim)
        d.box(-1.26,.17,.636,2.52,.080,.06,dark)
        d.box(-1.28,.17,-.688,2.56,.080,.05,dark)
        d.box(-.64,.773,.896,1.28,.067,.019,color('211c2d'))
        d.sign('BATTLESHIP',0,.824,.917,.0060,BRASS,align='center')
        for x in (-.58,.58):
            d.wall(x-.012,.793,.918,.014,.014,BRASS)
        self.chair(-1)
        self.chair(1)

    def chair(self, side):
        d,gl = self.d,self.gl
        gl.PushMatrix()
        if side > 0:
            gl.Rotatef(180,0,1,0)
        width = CHAIR_WIDTH
        back = -CHAIR_FRONT-CHAIR_DEPTH
        d.rounded_box(-width/2,.492,back+.046,width,.106,CHAIR_DEPTH-.046,color('6e4857'),.042)
        d.rounded_box(-width/2+.012,.569,back+.07,width-.024,.029,CHAIR_DEPTH-.086,
                      color('865768'),.014)
        for x in (-width/2+.032,width/2-.083):
            for z in (back+.085,-CHAIR_FRONT-.079):
                d.rounded_box(x,0,z,.057,.511,.057,color('342d38'),.013)
        gl.PushMatrix()
        gl.Translatef(0,.52,back+.102)
        gl.Rotatef(-8,1,0,0)
        d.rounded_box(-width/2,.018,-.049,width,.640,.076,color('624150'),.032)
        d.rounded_box(-width/2+.022,.164,.019,width-.044,.469,.053,color('825365'),.024)
        for x in (-.160,0,.160):
            d.ellipsoid(x,.400,.074,.014,.016,.008,color('633d54'),14)
        gl.PopMatrix()
        gl.PopMatrix()

    def floor_label(self, label, x, y, z, unit, tint):
        self.gl.PushMatrix()
        self.gl.Translatef(x,y,z)
        self.gl.Rotatef(-90,1,0,0)
        self.d.words(label,0,0,unit,tint,align='center')
        self.gl.PopMatrix()

    def case_frame(self, enemy_side):
        if enemy_side:
            self.gl.Rotatef(180,0,1,0)
        self.gl.Translatef(CASE_X,TABLETOP_Y,CASE_FORWARD)
        self.gl.Scalef(CASE_SCALE,CASE_SCALE,CASE_SCALE)
        self.gl.Translatef(0,-TABLETOP_Y,0)

    def board_frame(self, targeting):
        y,z = LID_ORIGIN if targeting else TRAY_ORIGIN
        self.gl.Translatef(0,y,z)
        if targeting:
            self.gl.Rotatef(LID_ANGLE,1,0,0)
            self.gl.Scalef(1,1,LID_DEPTH_SCALE)

    def mold(self, targeting):
        d,gl = self.d,self.gl
        shell = color('1554ab')
        rail = color('409df5')
        accent = color('97d6ff')
        gl.PushMatrix()
        self.board_frame(targeting)
        rear = -.65 if targeting else -.61
        d.box(-.51,-.052,rear,1.065,.048,.734,shell)
        d.floor(-.503,-.003,rear+.008,1.05,.718,color('216dc8'))
        for x in (-.513,.531):
            d.box(x,-.013,rear,.024,.037,.736,rail)
        for z in (rear,.064 if targeting else .102):
            d.box(-.51,-.014,z,1.065,.044,.023,rail)
        d.box(-.450,-.004,-.572,.595,.003,.594,color('174986'))
        for column in range(rules.GRID):
            for row in range(rules.GRID):
                xx,zz = self.cell(row,column)
                tint = ('297cc8','2d86d3','2b81cf')[(column*7+row*3)%3]
                d.floor(xx+.0015,0,zz+.0015,CELL-.003,CELL-.003,color(tint))
                d.cylinder(xx+CELL/2,0,zz+CELL/2,.010,.004,color('4da0e1'),8)
                d.floor(xx+CELL/2-.004,.005,zz+CELL/2-.004,.008,.008,color('205897'))
        for i,label in enumerate(rules.COLS):
            self.floor_label(label,GRID_X+(i+.5)*CELL,.004,-.584,.0039,accent)
        for i in range(rules.GRID):
            self.floor_label(str(i+1),-.469,.004,GRID_Z+(i+.32)*CELL,.0039,accent)
        if targeting:
            self.lid_art()
        else:
            self.peg_bins()
        gl.PopMatrix()

    def lid_art(self):
        d = self.d
        d.box(.165,.002,-.567,.339,.008,.553,color('142b65'))
        d.cylinder(.335,.011,-.415,.109,.004,color('81c69f'),32)
        d.cylinder(.335,.015,-.415,.101,.003,color('306f75'),32)
        d.poly(((.335,.020,-.415),(.335,.020,-.513),(.405,.020,-.480),
                (.430,.020,-.433)),color('9cd4a2'))
        for z in (-.467,-.415,-.364):
            d.floor(.248,.021,z,.172,.003,color('a4cb9a'))
        d.floor(.334,.021,-.512,.003,.194,color('a4cb9a'))
        for x,z in ((.311,-.466),(.368,-.408),(.290,-.376)):
            d.floor(x,.023,z,.012,.006,BRASS)
        self.floor_label('RADAR',.335,.013,-.289,.007,TEAL)
        d.floor(.197,.013,-.212,.26,.004,color('4064aa'))
        for i in range(10):
            x = .22+(i%5)*.057
            z = -.165+(i//5)*.055
            d.cylinder(x,.013,z,.013,.008,(TEAL,BRASS,RED)[i%3],10)
        self.floor_label('TARGET',.335,.013,-.045,.006,PAPER)

    def peg_bins(self):
        d = self.d
        for z,tint in ((-.541,RED),(-.267,PAPER)):
            d.box(.167,-.014,z,.341,.017,.253,color('164f96'))
            for x in (.164,.487):
                d.box(x,.004,z,.022,.040,.252,color('398fdb'))
            for zz in (z,z+.235):
                d.box(.167,.004,zz,.341,.040,.017,color('398fdb'))
            for i in range(16):
                x = .193+(i%5)*.055
                zz = z+.035+(i//5)*.051
                angle = math.radians((i*57)%180)
                dx,dz = .018*math.cos(angle),.018*math.sin(angle)
                side_x,side_z = -.0045*math.sin(angle),.0045*math.cos(angle)
                d.poly(((x-dx+side_x,.016,zz-dz+side_z),
                        (x+dx+side_x,.016,zz+dz+side_z),
                        (x+dx-side_x,.016,zz+dz-side_z),
                        (x-dx-side_x,.016,zz-dz-side_z)),tint)

    @staticmethod
    def face_depth(x, y):
        """Depth of the facial surface, shared by the skin and facial details."""
        for lower, upper in zip(FACE_RINGS,FACE_RINGS[1:]):
            if y <= upper[0]:
                amount = max(0,(y-lower[0])/(upper[0]-lower[0]))
                _,rx,rz,center = blend(lower,upper,amount)
                break
        else:
            _,rx,rz,center = FACE_RINGS[-1]
        front = math.sqrt(max(0,1-(x/max(rx,.001))**2))
        return center+rz*front+face_relief(x,y)*front**2

    def face_patch(self, outline, tint, lift=.0013):
        self.d.poly(tuple((x,y,self.face_depth(x,y)+lift) for x,y in outline),tint)

    def captain_head(self):
        d = self.d
        skin = color('c59379')
        hair = color('5c5150')
        rows = []
        sides = 52
        for band in range(37):
            y = .292*band/36
            for lower,upper in zip(FACE_RINGS,FACE_RINGS[1:]):
                if y <= upper[0]:
                    _,rx,rz,center = blend(lower,upper,(y-lower[0])/(upper[0]-lower[0]))
                    break
            row = []
            for i in range(sides):
                a = math.tau*i/sides
                sx,front = math.sin(a),math.cos(a)
                x = sx*rx
                z = center+front*rz+face_relief(x,y)*max(0,front)**2
                key = max(0,.58*front-.54*sx)
                tint = blend(skin,color('795463'),.27-.22*key)
                tint = blend(tint,color('c77b6e'),.28*bell(abs(x)-.062,.030)*bell(y-.113,.034)*max(0,front))
                beard = bell(y-.046,.049)*bell(x,.083)*max(0,front)
                tint = blend(tint,color('78616a'),.25*beard)
                hairline = .216 if front < .3 else .224 if front < .58 else .277
                tint = blend(tint,hair,min(1,max(0,(y-hairline)/.020))*.93)
                row.append(((x,y,z),tint))
            rows.append(row)
        for lower,upper in zip(rows,rows[1:]):
            for i in range(sides):
                j = (i+1)%sides
                quad = (lower[i],lower[j],upper[j],upper[i])
                d.poly(tuple(point for point,_ in quad),skin,colors=tuple(tint for _,tint in quad))

        for side in (-1,1):
            d.ellipsoid(side*.113,.132,.007,.020,.033,.024,color('ab786c'),22)
            d.ellipsoid(side*.124,.128,.020,.010,.020,.013,color('8e6465'),14)
            d.ellipsoid(side*.123,.111,.026,.008,.010,.008,color('bd8d77'),14)
        for x in (-.014,.014):
            self.face_patch(((x-.006,.108),(x+.005,.108),(x+.004,.112),(x-.004,.113)),
                            color('855853'))
        self.face_patch(((-.027,.076),(-.012,.078),(0,.076),(.015,.078),(.028,.077),
                         (.015,.073),(0,.072),(-.014,.073)),color('875b59'))
        self.face_patch(((-.019,.071),(.017,.071),(.010,.064),(-.011,.065)),color('b88979'))
        d.lathe(((.231,.120,.111,-.005),(.239,.131,.116,-.005),
                 (.268,.133,.117,-.009),(.276,.129,.113,-.009)),color('263344'),36)
        d.lathe(((.273,.130,.115,-.009),(.289,.143,.128,-.014),
                 (.319,.138,.123,-.017),(.334,.120,.108,-.016)),color('45627a'),36)
        d.lathe(((.231,.137,.089,.047),(.236,.141,.096,.050),
                 (.242,.137,.090,.047)),color('20232b'),36)
        d.wall(-.018,.273,.113,.036,.022,color('ac8757'))
        d.wall(-.009,.277,.116,.018,.014,BRASS)

    def captain_eyes(self, elapsed, aim):
        blink = max(0,1-abs((elapsed+.54)%4.63-.14)/.105)
        for side in (-1,1):
            x = side*.048
            y = .169
            width = .020
            height = .0065*(1-.94*blink)
            self.face_patch(((x-width,y),(x-.009,y+height),(x+.009,y+height),
                             (x+width,y+.0005),(x+.008,y-height*.62),
                             (x-.010,y-height*.78)),color('c9b5a1'),.002)
            iris = x+(.004*aim-.001)
            self.face_patch(tuple((iris+.0062*math.cos(i*math.tau/14),
                                   y+.96*height*math.sin(i*math.tau/14)) for i in range(14)),
                            color('535f56'),.0031)
            self.face_patch(((iris-.0027,y-.62*height),(iris+.0027,y-.62*height),
                             (iris+.0027,y+.65*height),(iris-.0027,y+.65*height)),
                            color('292937'),.0039)
            self.face_patch(((x-width,y),(x-.009,y+height),(x+.009,y+height),
                             (x+width,y+.0005),(x+.008,y+height-.002),
                             (x-.011,y+height-.002)),color('876661'),.0042)
            self.face_patch(((x-.022,.190),(x-.011,.197),(x+.006,.197),
                             (x+.019,.194),(x+.018,.191),(x+.006,.193),(x-.010,.192)),
                            color('62504b'),.0018)

    def captain_clothes(self):
        d = self.d
        d.lathe(((-.022,.184,.119,0),(.10,.204,.141,.006),
                 (.27,.215,.143,0),(.43,.242,.139,.008),
                 (.510,.215,.124,.006),(.584,.113,.091,.016)),color('324d63'),24)
        d.lathe(((.550,.074,.069,.017),(.611,.065,.059,.024),
                 (.695,.056,.054,.024)),color('a67364'),18)
        d.lathe(((.538,.105,.091,.019),(.588,.085,.078,.024),
                 (.640,.071,.065,.025)),color('69788a'),22)
        d.poly(((-.072,.503,.115),(.072,.503,.115),(.047,.263,.155),(-.043,.263,.155)),
               color('b0a69c'))
        d.poly(((-.018,.489,.131),(.018,.489,.131),(.020,.323,.157),
                (-.003,.290,.161),(-.018,.317,.158)),color('6c5365'))
        for side in (-1,1):
            d.poly(((side*.095,.512,.120),(side*.19,.450,.144),
                    (side*.088,.386,.157),(side*.051,.439,.158)),color('426878'))
            d.poly(((side*.051,.439,.158),(side*.088,.386,.157),
                    (side*.015,.266,.163)),color('3c5b71'))
            for y in (.12,.18,.24):
                d.wall(side*.063-.010,y,.152,.020,.020,color('a5805b'))
        d.wall(.116,.348,.150,.076,.010,color('668894'))
        for i in range(3):
            d.wall(.122+i*.018,.364,.146,.013,.015,(BRASS,TEAL,RED)[i])

    def garment(self, rings, fabric, sides=16):
        """Continuous cross-sections through the bends of a sleeve or pant leg."""
        lower = None
        for i,(x,y,z,rx,radius) in enumerate(rings):
            _,ay,az,_,_ = rings[max(0,i-1)]
            _,by,bz,_,_ = rings[min(len(rings)-1,i+1)]
            span = math.hypot(by-ay,bz-az)
            ny,nz = (bz-az)/span,(ay-by)/span
            upper = []
            for n in range(sides):
                a = math.tau*n/sides
                across,along = math.sin(a),math.cos(a)
                point = (x+across*rx,y+along*ny*radius,z+along*nz*radius)
                light = max(0,along*.55-across*.32)
                tint = blend(fabric,color('202330'),.26-light*.32)
                upper.append((point,tint))
            if lower is not None:
                for n in range(sides):
                    j = (n+1)%sides
                    face = (lower[n],lower[j],upper[j],upper[n])
                    self.d.poly(tuple(pt for pt,_ in face),fabric,colors=tuple(tint for _,tint in face))
            lower = upper
        self.d.poly(tuple(pt for pt,_ in lower),blend(fabric,color('141622'),.12))

    def captain_legs(self):
        d = self.d
        cloth = color('324155')
        d.ellipsoid(0,-.008,-.021,.176,.069,.129,cloth,26)
        for side in (-1,1):
            x = side*.104
            foot = .435+side*.047
            self.garment((
                (x,.016,.039,.088,.078),
                (x,.014,.161,.080,.072),
                (x+side*.018,-.005,.308,.072,.062),
                (x+side*.029,-.037,.409,.065,.064),
                (x+side*.032,-.109,.445,.060,.057),
                (x+side*.039,-.260,foot+.027,.052,.050),
                (x+side*.039,-.463,foot-.021,.042,.041),
                (x+side*.039,-.604,foot-.038,.037,.036),
            ),cloth,20)
            d.gl.PushMatrix()
            d.gl.Translatef(x+side*.039,-VALE_HIP_Y,foot-.083)
            d.gl.Rotatef(side*9,0,1,0)
            d.rounded_box(-.048,.001,0,.096,.022,.232,color('181923'),.019)
            d.ellipsoid(0,.034,.143,.048,.034,.089,color('323136'),20)
            d.ellipsoid(0,.059,.060,.044,.050,.074,color('292930'),20)
            for lace in range(3):
                d.floor(-.018,.095-lace*.008,.082+lace*.015,.036,.004,color('6f666d'))
            d.gl.PopMatrix()

    def captain_arm(self, side, breath):
        fabric = color('385269')
        shoulder = (side*.163,.447+breath*.004,.047)
        elbow = (side*.244,.185,.22)
        wrist = (side*.165,.100,.352)
        sx,sy,sz = shoulder
        ex,ey,ez = elbow
        wx,wy,wz = wrist
        sleeve_top = blend(shoulder,elbow,.25)
        upper = blend(shoulder,elbow,.59)
        fore = blend(elbow,wrist,.56)
        self.garment((
            (sx,sy,sz,.056,.053),
            (*sleeve_top,.076,.075),
            (*upper,.065,.064),
            (ex,ey+.015,ez-.019,.057,.060),
            (ex,ey,ez+.029,.055,.049),
            (*fore,.047,.044),
            (wx,wy,wz,.035,.033),
            (wx,wy,wz+.017,.033,.032),
        ),fabric,14)
        d,gl = self.d,self.gl
        gl.PushMatrix()
        gl.Translatef(wx,wy,wz+.015)
        gl.Rotatef(9*side,0,1,0)
        gl.Rotatef(15,1,0,0)
        gl.CallList(self.geometry+7)
        gl.PopMatrix()

    def captain_hand(self):
        d = self.d
        skin = color('b88b78')
        d.ellipsoid(0,-.008,.014,.036,.029,.022,color('ccc0aa'),16)
        d.ellipsoid(0,-.011,.046,.033,.020,.038,skin,20)
        for i,length in enumerate((.040,.048,.044,.032)):
            x = -.021+i*.013
            d.ellipsoid(x,-.013,.067+length*.36,.007,.009,length*.62,skin,12)
        d.ellipsoid(-.026,-.018,.038,.012,.011,.027,skin,14)

    def opponent(self, elapsed):
        gl = self.gl
        shot = self.shot
        aiming = shot is not None and shot.actor=='ai'
        hand,grip,engagement = self.peg_pose(shot,True) if aiming else (None,0,0)
        breath = math.sin(elapsed*1.54)
        gl.PushMatrix()
        gl.Translatef(0,VALE_HIP_Y,VALE_HIP_Z)
        gl.CallList(self.geometry+8)
        gl.PushMatrix()
        gl.Translatef(.025*engagement,0,.094*engagement)
        gl.Rotatef(2+engagement*17+breath*.6,1,0,0)
        gl.CallList(self.geometry+6)
        self.captain_arm(-1,breath)
        if not aiming:
            self.captain_arm(1,breath)
        gl.PushMatrix()
        gl.Translatef(.005,.691+breath*.003,.017)
        gl.Rotatef(-2+math.sin(elapsed*.73)*3-engagement*7,0,1,0)
        gl.Rotatef(2+engagement*3+breath*.55,1,0,0)
        gl.CallList(self.geometry+5)
        self.captain_eyes(elapsed,engagement)
        gl.PopMatrix()
        gl.PopMatrix()
        gl.PopMatrix()
        if aiming:
            shoulder = (.183,VALE_HIP_Y+.442,VALE_HIP_Z+.061+.239*engagement)
            self.vale_hands.reach(shoulder,hand,back=(.012,.027,-.087),
                                  pole=(.87,-.75,-.21),roll=13,grip=grip)
            self.held_peg(shot,hand,True)

    def cell(self, row, col):
        return GRID_X+col*CELL, GRID_Z+row*CELL

    def ship(self, row, col, length, horizontal, tint):
        d, gl = self.d, self.gl
        x,z = self.cell(row,col)
        gl.PushMatrix()
        gl.Translatef(x+CELL/2,.006,z+CELL/2)
        if not horizontal:
            gl.Rotatef(-90,0,1,0)
        tail,bow = -.024,(length-.5)*CELL-.004
        outline = ((tail,-.011),(tail+.012,-.017),(bow-.024,-.017),
                   (bow,-.003),(bow,.003),(bow-.024,.017),(tail+.012,.017),(tail,.011))
        for (x0,z0),(x1,z1) in zip(outline,outline[1:]+outline[:1]):
            d.poly(((x0,0,z0),(x1,0,z1),(x1,.016,z1),(x0,.016,z0)),tint)
        d.poly(tuple((xx,.016,zz) for xx,zz in outline),tint)
        bridge = CELL*(length-1)*.45
        d.box(bridge-.02,.014,-.013,.042,.016,.026,color('687c93'))
        d.box(bridge-.013,.028,-.010,.027,.008,.020,color('b8c8cc'))
        for n in range(length):
            if n != length//2:
                d.box(n*CELL-.010,.014,-.007,.019,.011,.014,color('6d8da3'))
        gl.PopMatrix()

    def outline(self, row, col, tint):
        x,z = self.cell(row,col)
        for edge in (0,CELL-.004):
            self.d.floor(x+edge,.007,z,.004,CELL,tint)
            self.d.floor(x,.008,z+edge,CELL,.004,tint)

    def marks(self, board, heat, show_fleet, targeting):
        d,gl = self.d,self.gl
        if heat:
            unknown = [(r,c) for r in range(rules.GRID) for c in range(rules.GRID)
                       if (r,c) not in board.shots]
            highest = max((heat[r][c] for r,c in unknown),default=0)
            if highest:
                for r,c in unknown:
                    level = (heat[r][c]/highest)**.7
                    if level > .02:
                        x,z = self.cell(r,c)
                        tint = (.18+.69*level,.39+.24*level,.57-.24*level,1)
                        d.floor(x+.003,.005,z+.003,CELL-.006,CELL-.006,tint)
        for ship in board.ships:
            if show_fleet or ship.sunk:
                tint = color('776983' if ship.sunk else 'a6bcc9')
                self.ship(ship.r,ship.c,ship.length,ship.horiz,tint)
        for (r,c),outcome in board.shots.items():
            x,z = self.cell(r,c)
            ship = board.occupied.get((r,c))
            gl.PushMatrix()
            height = .025 if ship and (show_fleet or ship.sunk) else .004
            gl.Translatef(x+CELL/2,height,z+CELL/2)
            gl.CallList(self.geometry+(1 if outcome=='miss' else 3 if ship.sunk else 2))
            gl.PopMatrix()
        if targeting:
            return
        for name,r,c,age,kind in self.game.effects:
            effect_board = self.game.player_board if name=='player' else self.game.enemy_board
            if effect_board is board:
                x,z = self.cell(r,c)
                radius = .011+age*(.062 if kind=='sunk' else .043)
                for i in range(12):
                    a,b = i*math.tau/12,(i+1)*math.tau/12
                    ring = tuple((x+CELL/2+rr*math.cos(t),.036,z+CELL/2+rr*math.sin(t))
                                 for rr,t in ((radius,a),(radius,b),(radius-.002,b),(radius-.002,a)))
                    d.poly(ring,PAPER if kind=='miss' else RED)

    @staticmethod
    def case_point(x,y,z,enemy):
        sign = -1 if enemy else 1
        return ((CASE_X+x*CASE_SCALE)*sign,
                TABLETOP_Y+(y-TABLETOP_Y)*CASE_SCALE,
                (CASE_FORWARD+z*CASE_SCALE)*sign)

    def peg_pose(self, shot, enemy):
        x,z = self.cell(shot.row,shot.col)
        x,z = x+CELL/2,(z+CELL/2)*LID_DEPTH_SCALE
        angle = math.radians(LID_ANGLE)
        target = self.case_point(x,LID_ORIGIN[0]-z*math.sin(angle)+.036*math.cos(angle),
                                 LID_ORIGIN[1]+z*math.cos(angle)+.036*math.sin(angle),enemy)
        source = self.case_point(.311,1.050,.529,enemy)
        idle = self.case_point(.406,1.117,.793,enemy)
        pick_time = .24
        if shot.age<pick_time:
            return motion(idle,source,shot.age/pick_time,lift=.032),ease(shot.age/pick_time),0
        if shot.age<PEG_RELEASE or not shot.committed:
            progress = (shot.age-pick_time)/(PEG_RELEASE-pick_time)
            advance = ease(progress)
            return motion(source,target,progress,lift=.078),1,advance
        passed = shot.age-PEG_RELEASE
        clear = (target[0],target[1]+.028,target[2]+(-.074 if enemy else .074))
        hand = return_motion(target,clear,idle,passed/PEG_RETURN)
        return hand,1-ease(passed/.13),1-ease(passed/PEG_RETURN)

    def held_peg(self, shot, hand, enemy):
        if shot.committed or shot.age<.24:
            return
        gl = self.gl
        gl.PushMatrix()
        gl.Translatef(hand[0],hand[1]-.010,hand[2])
        if enemy:
            gl.Rotatef(180,0,1,0)
        gl.Rotatef(ease((shot.age-.24)/(PEG_RELEASE-.24))*LID_ANGLE,1,0,0)
        gl.Scalef(CASE_SCALE,CASE_SCALE,CASE_SCALE)
        gl.CallList(self.geometry+3)
        gl.PopMatrix()

    def player_peg(self):
        shot = self.shot
        if shot is None or shot.actor!='player':
            return
        hand,grip,engagement = self.peg_pose(shot,False)
        self.player_hands.player(hand,shoulder_z=.998-.201*engagement,
                                 shoulder_y=1.455,camera_z=1.375,grip=grip,down=.14)
        self.held_peg(shot,hand,False)

    def world(self, elapsed, seated):
        gl,g = self.gl,self.game
        gl.PushMatrix()
        gl.Translatef(TABLE_X,0,TABLE_Z)
        if self.net_chair==1:
            gl.Rotatef(180,0,1,0)
        gl.CallList(self.geometry)
        if not self.net_vale_away:
            self.opponent(elapsed)
        elif self.shot and self.shot.actor=='ai':
            hand,grip,engagement = self.peg_pose(self.shot,True)
            shoulder = (.183,VALE_HIP_Y+.442,VALE_HIP_Z+.061+.239*engagement)
            self.vale_hands.reach(shoulder,hand,back=(.012,.027,-.087),
                                  pole=(.87,-.75,-.21),roll=13,grip=grip)
            self.held_peg(self.shot,hand,True)
        for enemy_side in (False,True):
            gl.PushMatrix()
            self.case_frame(enemy_side)
            gl.CallList(self.geometry+4)
            if g.state in ('PLACE','BATTLE','GAMEOVER'):
                self.playing_boards(enemy_side,seated)
            gl.PopMatrix()
        if seated:
            self.player_peg()
        gl.PopMatrix()

    def playing_boards(self, enemy_side, seated):
        gl,g = self.gl,self.game
        battle = g.state in ('BATTLE','GAMEOVER')
        for targeting in (False,True):
            gl.PushMatrix()
            self.board_frame(targeting)
            is_enemy_board = enemy_side != targeting
            board = g.enemy_board if is_enemy_board else g.player_board
            show_fleet = (not targeting and not enemy_side) or g.state=='GAMEOVER'
            heat = None
            if battle and not enemy_side:
                if targeting and g.show_hint:
                    heat = g.advisor.heat
                if not targeting and g.show_ai_heat:
                    heat = g.ai.heat
            self.marks(board,heat,show_fleet,targeting)
            if seated and not enemy_side:
                if not targeting and g.state=='PLACE' and not g.placing_ready:
                    _,length = rules.FLEET[g.place_index]
                    r,c = g.cursor
                    valid = g.player_board.can_place(length,r,c,g.place_horiz)
                    for rr,cc in rules.ship_cells(r,c,length,g.place_horiz):
                        self.outline(rr,cc,TEAL if valid else RED)
                elif g.state=='BATTLE':
                    if targeting:
                        self.outline(*g.cursor,BRASS if g.turn=='player' else MUTED)
                    elif self.impact is not None:
                        self.outline(*self.impact,PAPER if int(self.impact_age*5)%2==0 else RED)
                    elif g.show_ai_heat and g.ai.best is not None and g.turn=='player' and int(g.t*4)%2==0:
                        self.outline(*g.ai.best,PAPER)
            gl.PopMatrix()

    def hud(self,w,h):
        d,g = self.d,self.game
        d.rect(27,25,250,63,PANEL)
        d.rect(27,25,3,63,TEAL)
        d.words('BATTLESHIP',42,36,2.8,PAPER)
        d.words('ARCADE  /  TABLE GAME',43,68,1.05,MUTED)
        d.rect(w-228,25,201,55,PANEL)
        d.words('FRIEND' if self.net_send else 'CAPTAIN VALE',w-41,37,1.7,BRASS,align='right')
        d.words('ESC  MENU',w-41,63,1.25,PAPER,align='right')
        if self.net_send and not self.net_state:
            d.rect(w/2-185,h-72,370,40,PANEL)
            d.words(self.net_status,w/2,h-58,1.4,TEAL,align='center')
            return
        if g.state == 'MENU':
            labels = (
                'START MATCH', 'AI / '+rules.AI_TYPES[g.ai_index].name,
                'AI HEATMAP / '+('ON' if g.show_ai_heat else 'OFF'),
                'TURN SPEED / '+rules.SPEEDS[g.speed_index][0], 'HOW TO PLAY', 'STAND UP',
            )
            panel_width = 241
            d.rect(27,102,panel_width,174,PANEL)
            for i,label in enumerate(labels):
                y = 114+i*21
                chosen = i==g.menu_sel
                d.words(('> ' if chosen else '  ')+label,38,y,1.23,TEAL if chosen else PAPER)
            d.words('ARROWS SELECT  /  ENTER',40,250,1.1,MUTED)
        elif g.state == 'HELP':
            d.rect(27,102,281,150,PANEL)
            for i,text in enumerate((
                'PLACE ALL FIVE SHIPS.',
                'FIRE AT THE ENEMYS GRID.',
                'SINK EVERY SHIP TO WIN.',
                'H SHOWS AI HEAT / T SHOWS HINTS.',
                'ENTER BACK TO SETUP',
            )):
                d.words(text,40,114+25*i,1.24,TEAL if i==4 else PAPER)
        if g.state == 'PLACE':
            detail = 'FLEET READY  /  ENTER TO START' if g.placing_ready else (
                'PLACE '+rules.FLEET[g.place_index][0]+' / '+str(rules.FLEET[g.place_index][1])+' CELLS'
            )
            controls = 'CLICK OR ARROWS + SPACE  /  R ROTATE  /  A AUTO  /  BACKSPACE UNDO'
            if self.net_send and self.net_state['ready'][self.net_role]:
                detail = 'WAITING FOR FRIEND TO DEPLOY'
        elif g.state in ('BATTLE','GAMEOVER'):
            if g.state=='GAMEOVER':
                detail = 'VICTORY' if g.winner=='player' else 'FRIEND WINS' if self.net_send else 'CAPTAIN VALE WINS'
                controls = 'WAITING FOR REMATCH' if self.net_vote else 'R REMATCH' if self.net_send else 'R REMATCH  /  ENTER SETUP  /  H AI HEAT  /  T HINTS'
            else:
                if self.shot is not None and self.shot.actor=='player':
                    detail = 'PLACING PEG / '+rules.coord_name(self.shot.row,self.shot.col)
                elif g.turn=='ai':
                    detail = 'FRIEND AIMING' if self.net_send else 'CAPTAIN VALE IS AIMING'
                elif self.waiting>0 or self.shot is not None:
                    detail = ('FRIEND FIRED / ' if self.net_send else 'VALE FIRED / ')+rules.coord_name(*self.impact)
                else:
                    detail = 'YOUR SHOT / '+rules.coord_name(*g.cursor)
                controls = 'CLICK OR ARROWS + SPACE  /  H AI HEAT  /  T HINTS'
            d.rect(w-228,86,201,58,PANEL)
            d.words('YOUR FLEET   '+str(g.player_board.afloat)+'/5',w-215,98,1.2,TEAL)
            d.words('ENEMY FLEET  '+str(self.net_state['other']['afloat'] if self.net_send else g.enemy_board.afloat)+'/5',w-215,120,1.2,BRASS)
            if g.messages:
                message = g.messages[0][0]
                message_width = max(290,len(message)*8.3+32)
                d.rect((w-message_width)/2,h-82,message_width,23,PANEL)
                d.words(message,w/2,h-75,1.26,PAPER,align='center')
        else:
            return
        span = min(630,w-48)
        d.rect((w-span)/2,h-53,span,43,PANEL)
        d.rect((w-span)/2,h-53,span,2,TEAL)
        d.words(detail,w/2,h-44,1.55,TEAL,align='center')
        d.words(controls,w/2,h-24,min(1.18,span/420),PAPER,align='center')
