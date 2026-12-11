"""OpenGL service room fittings, door, flashlight, and the damaged harness."""
import math
from dataclasses import dataclass
from pathlib import Path
from arcade import rgb, WHITE

ROOT = Path(__file__).resolve().parent
DOOR_Z = -24.93
SIDE_WALL = 3.38
REAR_WALL = -32.87
MOUNT_DEPTH = .28
LABELS = ('01  LINE TRACE','02  LOAD BALANCE','03  SIGNAL ROUTER')


@dataclass(frozen=True)
class Breaker:
    x: float
    z: float
    yaw: int
    nx: int
    nz: int

    def local(self,x,z):
        dx,dz = x-self.x,z-self.z
        return self.nz*dx-self.nx*dz,self.nx*dx+self.nz*dz

    def blocks(self,x,z):
        lateral,depth = self.local(x,z)
        return abs(lateral)<.85 and depth<.35


PANELS = (
    Breaker(-SIDE_WALL+MOUNT_DEPTH,-27.56,90,1,0),
    Breaker(SIDE_WALL-MOUNT_DEPTH,-28.75,-90,-1,0),
    Breaker(0,REAR_WALL+MOUNT_DEPTH,0,0,1),
)
STEEL = rgb('717a81')
TRIM = rgb('383842')
BLACK = rgb('161b24')
AMBER = rgb('ffc377')
TEAL = rgb('90ead6')


class ServiceRoom:
    def __init__(self,d,brick):
        self.d,self.gl = d,d.gl
        gl = self.gl
        self.metal = gl.texture(512,512,(ROOT/'assets'/'steel.rgba').read_bytes(),repeat=True)
        self.geometry = gl.GenLists(3)
        gl.NewList(self.geometry,4864)
        self.build(brick)
        gl.EndList()
        gl.NewList(self.geometry+1,4864)
        self.door_mesh()
        gl.EndList()
        gl.NewList(self.geometry+2,4864)
        self.torch_mesh()
        gl.EndList()

    def metal_front(self,x,y,z,w,h,scale=1.0):
        self.d.wall(x,y,z,w,h,WHITE,self.metal,(scale,scale))

    def door_mesh(self):
        d = self.d
        d.rounded_box(0,.035,-.075,1.53,2.38,.112,rgb('313944'),.034)
        self.metal_front(.025,.068,.039,1.48,2.30,1.2)
        d.wall(.105,1.50,.042,1.31,.23,rgb('292f38'))
        d.sign('SERVICE',.77,1.67,.048,.028,rgb('d9c6b4'),align='center')
        d.sign('STAFF ONLY',.77,1.35,.048,.014,rgb('a2aab0'),align='center')
        d.rounded_box(1.22,.91,.033,.19,.28,.033,rgb('3d414c'),.016)
        d.box(1.08,1.06,.059,.29,.040,.065,rgb('a7a0a4'))
        for y in (.26,1.91):
            d.cylinder(.018,y,.039,.035,.16,STEEL,14)

    def torch_mesh(self):
        d = self.d
        d.cylinder(0,0,0,.032,.195,rgb('252c33'),16)
        for n in range(8):
            d.cylinder(0,.035+n*.011,0,.034,.003,rgb('414953'),16)
        d.cylinder(0,.15,0,.036,.035,rgb('8b775e'),18,.050)
        d.cylinder(0,.181,0,.050,.026,rgb('494a4f'),18)
        d.cylinder(0,.207,0,.041,.004,TEAL,18)
        d.cylinder(0,.004,0,.034,.008,rgb('786152'),16)

    def door(self,amount):
        g = self.gl
        g.PushMatrix()
        g.Translatef(-.765,0,DOOR_Z)
        g.Rotatef(amount*100,0,1,0)
        g.CallList(self.geometry+1)
        g.PopMatrix()

    def torch(self,x,y,z,pitch=89):
        g = self.gl
        g.PushMatrix()
        g.Translatef(x,y,z)
        g.Rotatef(pitch,1,0,0)
        g.CallList(self.geometry+2)
        g.PopMatrix()

    def build(self,brick):
        d = self.d
        d.floor(-.80,.006,-25.62,1.60,1.1,rgb('82818a'),self.metal)
        d.floor(-3.40,.004,-32.90,6.80,7.94,rgb('aaa9a3'),self.metal,(3.7,4.3))
        d.floor(-3.4,3.08,-32.90,6.8,7.94,rgb('262730'),self.metal,(3.0,3.2))
        d.wall(-3.40,0,REAR_WALL,6.8,3.07,rgb('9f9fa4'),brick,(3.2,2.1))
        for x in (-SIDE_WALL,SIDE_WALL):
            d.poly(((x,0,-32.87),(x,0,-24.98),(x,3.08,-24.98),(x,3.08,-32.87)),
                   rgb('a3a1a8'),brick,((0,0),(3.8,0),(3.8,2.2),(0,2.2)))
            d.box(x-.025,.026,-32.87,.05,.17,7.85,TRIM)
        for x in (-.86,.79):
            d.box(x,0,-25.10,.075,2.53,.23,rgb('5c6267'))
        d.box(-.86,2.44,-25.10,1.725,.10,.23,rgb('5c6267'))
        d.wall(-.54,2.71,-24.96,1.08,.30,BLACK)
        d.sign('SERVICE ROOM',0,2.93,-24.945,.016,AMBER,align='center')
        for x,z in ((-2.67,-30.84),(2.7,-26.45)):
            self.shelf(x,z)
        for z in (-26.62,-29.82,-32.23):
            d.box(-.43,2.94,z,.86,.09,.22,rgb('454950'))
            d.floor(-.38,2.935,z+.029,.76,.153,rgb('acbbb2'))
        for i,panel in enumerate(PANELS):
            self.breaker_frame(panel)
            self.rack(i)
            self.gl.PopMatrix()
        for x in (-3.30,3.30):
            self.tube((x,2.30,-31.80),(x,2.30,-26.05),.039,rgb('6b554b'))
            for z in (-31.5,-29.5,-27.6,-26.3):
                d.box(x-.045,2.245,z,.13,.105,.042,STEEL)
        self.harness()

    def breaker_frame(self,panel):
        self.gl.PushMatrix()
        self.gl.Translatef(panel.x,0,panel.z)
        self.gl.Rotatef(panel.yaw,0,1,0)

    def rack(self,index):
        d = self.d
        d.box(-.57,.46,-MOUNT_DEPTH-.006,1.14,1.41,.051,STEEL)
        d.rounded_box(-.53,.43,-.25,1.06,1.45,.28,TRIM,.043)
        if index<2:
            self.tube((0,1.87,-.228),(0,2.96,-.228),.037,rgb('787374'))
            for height in (1.95,2.44,2.84):
                d.box(-.073,height,-.28,.146,.041,.095,STEEL)
        for side in (-1,1):
            for height in (.57,1.71):
                d.wall(side*.549-.011,height,-.229,.022,.035,rgb('2d2f37'))
        self.metal_front(-.49,.47,.032,.98,1.36)
        d.rounded_box(-.43,.97,.036,.86,.55,.062,BLACK,.033)
        d.wall(-.378,1.04,.101,.756,.356,rgb('303843'))
        d.sign(LABELS[index],0,1.35,.106,min(.009,.67/(len(LABELS[index])*6-1)),rgb('dbe6e1'),align='center')
        d.sign('SERVICE DIAGNOSTIC',0,1.18,.106,.0062,rgb('baa98a'),align='center')
        for u in range(8):
            d.wall(-.39+u*.112,.68,.037,.057,.15,rgb('2b3139'))
        for x in (-.45,.42):
            for y in (.545,1.78):
                d.box(x,y,.038,.038,.038,.022,STEEL)

    def shelf(self,x,z):
        d = self.d
        for dx in (-.49,.43):
            for dz in (-.49,.50):
                d.box(x+dx,.015,z+dz,.057,2.15,.06,STEEL)
        for y in (.27,.92,1.57,2.14):
            d.rounded_box(x-.51,y,z-.54,1.03,.055,1.10,TRIM,.014)
        for y in (.33,.98,1.63):
            d.rounded_box(x-.42,y,z-.25,.35,.28,.49,rgb('676059'),.035)
            d.wall(x-.37,y+.16,z+.249,.22,.052,rgb('a79677'))
            d.rounded_box(x+.048,y,z-.30,.33,.215,.54,rgb('46535a'),.023)
            d.wall(x+.095,y+.107,z+.244,.20,.045,rgb('a69880'))

    def tube(self,a,b,radius,color):
        g = self.gl
        dx,dy,dz = (e-s for s,e in zip(a,b))
        length = math.hypot(dx,dy,dz)
        g.PushMatrix()
        g.Translatef(*a)
        span = math.hypot(dx,dz)
        if span>1e-6:
            g.Rotatef(math.degrees(math.atan2(span,dy)),dz,0,-dx)
        elif dy<0:
            g.Rotatef(180,1,0,0)
        self.d.cylinder(0,0,0,radius,length,color,11)
        g.PopMatrix()

    def harness(self):
        d = self.d
        wall = REAR_WALL
        d.rounded_box(-.24,2.59,wall-.014,.48,.33,.145,STEEL,.018)
        d.box(-.202,2.64,wall+.133,.404,.21,.029,TRIM)
        d.sign('JCT 03',0,2.79,wall+.166,.010,WHITE,align='center')
        d.box(-.223,1.867,wall+.036,.446,.18,.22,STEEL)
        for offset,shade in ((-.128,'b57c41'),(-.046,'a85443'),(.038,'697e85'),(.123,'51464a')):
            x = offset
            color = rgb(shade)
            route = ((x,2.62,wall+.094),(x,2.42,wall+.083),(x,2.28,wall+.125),(x,2.22,wall+.153))
            for first,second in zip(route,route[1:]):
                self.tube(first,second,.022,color)
            self.tube((x,2.035,wall+.157),(x,1.906,wall+.162),.022,color)
            for strand in (-1,0,1):
                gap = strand*.009
                self.tube((x+gap,2.224,wall+.153),(x+gap*1.35,2.175,wall+.17),.0036,rgb('e6ac70'))
                self.tube((x+gap,2.033,wall+.157),(x+gap*1.5,2.075,wall+.185),.0036,rgb('d6a273'))
        for y in (2.41,2.48):
            d.box(-.185,y,wall+.001,.37,.033,.113,rgb('7c777a'))
        d.wall(.31,2.40,wall+.011,1.05,.25,BLACK)
        d.sign('RAT DAMAGE',.835,2.57,wall+.018,.014,AMBER,align='center')

    def indicators(self,stage,*,done=None,locks=None):
        for index,panel in enumerate(PANELS):
            self.breaker_frame(panel)
            repaired = index<stage if done is None else index in done
            available = index==stage if done is None else locks[index] is None
            color = TEAL if repaired else AMBER if available else rgb('552d34')
            self.d.wall(-.036,.908,.101,.072,.035,color)
            self.gl.PopMatrix()
