"""Interactive repair instruments for the three service-room breakers."""
from collections import deque
from itertools import combinations
import math

from arcade import rgb, mix

AMBER = rgb('ffcb85')
SEA = rgb('76eadd')
PAPER = rgb('eee3d4')
MUTED = rgb('acb2bf')
RED = rgb('fc7564')
PANEL = rgb('111821',.98)
WELL = rgb('212936')
HEADERS = ('TRACE THE DAMAGED LINE','BALANCE THE LOADS','ROUTE THE CONTROL SIGNAL')

MAZE_PATH = ((55,290),(105,290),(105,165),(165,165),(165,351),(226,351),
             (226,212),(277,212),(277,151),(345,151),(345,300),(404,300),
             (404,191),(460,191),(460,347),(528,347),(528,229),(581,229))
TRACK_WIDTH = 22
GATES = ((165,274),(460,263))
FUSES = ((226,260),(404,248))
BASE_LOADS = (3,8,2)
TARGET_LOADS = (9,7,10)
RELAYS = ((3,0,1),(0,2,-1),(2,-2,3),(-1,3,2),(1,1,4),(4,-1,-2))
CHANNELS = ('A','B','C')
PACKETS = ((0,2,3,1,2),(1,0,3,2,0,1))
ROUTING = ((2,0,3,1),(1,3,0,2))
DIGIT_KEYS = (18,19,20,21,23,22)
COLORS = (rgb('5ccdbd'),rgb('ffc06f'),rgb('f58992'),rgb('a29eff'))
MAZES = (
    (MAZE_PATH,GATES,FUSES),
    (((55,189),(118,189),(118,337),(194,337),(194,265),(250,265),
      (250,154),(325,154),(325,222),(376,222),(376,345),(475,345),
      (475,171),(549,171),(549,278),(582,278)),
     ((118,257),(475,254)),((250,201),(376,288))),
    (((55,339),(101,339),(101,222),(165,222),(165,152),(266,152),
      (266,344),(348,344),(348,273),(416,273),(416,154),(499,154),
      (499,320),(583,320)),
     ((266,243),(499,219)),((101,279),(416,214))),
)


def puzzle_layout(rng,level):
    maze = rng.randrange(1,len(MAZES))
    if level:
        maze = (maze+level)%len(MAZES)
    path,gates,fuses = MAZES[maze]
    if rng.randrange(2):
        path,gates,fuses = tuple(tuple((638-x,y) for x,y in points) for points in (path,gates,fuses))
    relay_list = list(RELAYS)
    rng.shuffle(relay_list)
    axes = rng.sample(range(3),3)
    relays = tuple(tuple(values[axis] for axis in axes) for values in relay_list)
    bases = tuple(rng.randint(3,9) for _ in range(3))
    solutions = {}
    for count in range(7):
        for chosen in combinations(range(6),count):
            total = tuple(bases[i]+sum(relays[j][i] for j in chosen) for i in range(3))
            solutions.setdefault(total,[]).append(chosen)
    targets = rng.choice([total for total,choices in solutions.items()
                          if len(choices)==1 and len(choices[0])==(3 if level<2 else 4)
                          and all(value>0 for value in total)])
    packets = tuple(tuple(rng.randrange(4) for _ in range(n)) for n in (5+level,6+level))
    first = tuple(rng.sample(range(4),4))
    second = list(first)
    second = second[1:]+second[:1]
    return path,gates,fuses,bases,targets,relays,packets,(first,tuple(second))


DEFAULT_LAYOUT = MAZE_PATH,GATES,FUSES,BASE_LOADS,TARGET_LOADS,RELAYS,PACKETS,ROUTING


class PanelGame:
    def __init__(self,index,start,layout=DEFAULT_LAYOUT):
        self.index = index
        (self.path,self.gates,self.fuse_positions,self.base_loads,self.target_loads,
         self.modules,self.packets,self.routing) = layout
        self.segments = tuple((min(a,c),min(b,e),max(a,c),max(b,e))
                              for (a,b),(c,e) in zip(self.path,self.path[1:]))
        self.reset(start)

    def reset(self,now):
        self.start = now
        self.last = None
        self.trace = deque(maxlen=400)
        self.fuses = set()
        self.relays = set()
        self.packet = 0
        self.step = 0

    @staticmethod
    def origin(w,h):
        return (w-638)/2,(h-468)/2

    def gate_open(self,gate,now):
        return (now-self.start+gate*1.20)%3.7 < 2.08

    def click(self,x,y,now):
        if self.index==0:
            if self.last is None and math.dist((x,y),self.path[0])<=8:
                self.last = x,y
                self.trace.append(self.last)
        elif self.index==1:
            if 183<=x<=453 and 359<=y<=401:
                return self.test_loads()
            for i in range(6):
                left,top = self.relay_bounds(i)
                if left<=x<=left+176 and top<=y<=top+60:
                    return self.toggle_relay(i)
        elif 337<=y<=388:
            for i in range(4):
                left = 43+i*143
                if left<=x<=left+123:
                    return self.route_to(i,now)
        return None

    def key(self,code,now):
        if self.index==1:
            if code==49:
                return self.test_loads()
            if code in DIGIT_KEYS:
                return self.toggle_relay(DIGIT_KEYS.index(code))
        elif self.index==2 and code in DIGIT_KEYS[:4]:
            return self.route_to(DIGIT_KEYS.index(code),now)
        return None

    def pointer(self,x,y,now):
        if self.index!=0 or self.last is None:
            return None
        ax,ay = self.last
        length = math.dist(self.last,(x,y))
        count = max(1,math.ceil(length/2))
        previous = len(self.fuses)
        for i in range(1,count+1):
            t = i/count
            px,py = ax+(x-ax)*t,ay+(y-ay)*t
            half = TRACK_WIDTH/2
            if not any(l-half<=px<=r+half and t-half<=py<=b+half for l,t,r,b in self.segments):
                return 'fault'
            for gate,(gx,gy) in enumerate(self.gates):
                if abs(px-gx)<=11 and abs(py-gy)<=4 and not self.gate_open(gate,now):
                    return 'fault'
            for fuse,(fx,fy) in enumerate(self.fuse_positions):
                if math.hypot(px-fx,py-fy)<=8:
                    self.fuses.add(fuse)
        self.last = x,y
        if length>1:
            self.trace.append(self.last)
        if math.dist(self.last,self.path[-1])<=8 and len(self.fuses)==len(self.fuse_positions):
            return 'pass'
        return 'step' if len(self.fuses)>previous else None

    def loads(self):
        return tuple(base+sum(self.modules[relay][i] for relay in self.relays)
                     for i,base in enumerate(self.base_loads))

    def toggle_relay(self,i):
        self.relays.symmetric_difference_update((i,))
        return 'step'

    def test_loads(self):
        return 'pass' if self.loads()==self.target_loads else 'fault'

    @staticmethod
    def relay_bounds(i):
        return 40+(i%3)*191,211+(i//3)*73

    def packet_source(self):
        return self.packets[0] if self.packet==0 else self.packets[1][::-1]

    def routing_row(self):
        return (self.packet+self.step)%2

    def route_to(self,destination,now):
        if now-self.start<.52:
            return None
        source = self.packet_source()
        if destination!=self.routing[self.routing_row()][source[self.step]]:
            return 'fault'
        self.step += 1
        if self.step<len(source):
            return 'step'
        if self.packet==1:
            return 'pass'
        self.packet = 1
        self.step = 0
        self.start = now
        return 'step'

    def draw(self,d,w,h,now):
        x,y = self.origin(w,h)
        d.rect(x-7,y-7,652,482,rgb('313941'))
        d.rect(x,y,638,468,PANEL)
        d.rect(x,y,638,3,AMBER)
        for at in (x+15,x+623):
            for ay in (y+14,y+451):
                d.circle(at,ay,3,rgb('657078'),10)
        d.words(HEADERS[self.index],x+31,y+27,2.34,PAPER)
        d.words(f'SERVICE DIAGNOSTIC  /  0{self.index+1}',x+32,y+57,1.10,MUTED)
        if self.index==0:
            self.draw_maze(d,x,y,now)
        elif self.index==1:
            self.draw_loads(d,x,y)
        else:
            self.draw_router(d,x,y,now)
        d.rect(x+28,y+414,582,1,rgb('36404c'))
        d.words('ESC  /  CLOSE PANEL',x+33,y+435,1.22,MUTED)

    def draw_maze(self,d,x,y,now):
        d.words('CLICK START AND GUIDE THE CURSOR THROUGH BOTH FUSES.',x+28,y+87,1.25,PAPER)
        d.words('AVOID THE WALLS. CROSS EACH GATE WHEN IT TURNS GREEN.',x+28,y+110,1.17,MUTED)
        for half,color in ((TRACK_WIDTH/2+4,rgb('653441')),(TRACK_WIDTH/2,rgb('1e3739'))):
            for l,t,r,b in self.segments:
                d.rect(x+l-half,y+t-half,r-l+2*half,b-t+2*half,color)
        for a,b in self.trace:
            d.rect(x+a-1,y+b-1,2,2,rgb('4e927e'))
        for index,(a,b) in enumerate(self.gates):
            open_gate = self.gate_open(index,now)
            color = SEA if open_gate else RED
            d.rect(x+a-10,y+b-3,3 if open_gate else 20,6,color)
            if open_gate:
                d.rect(x+a+7,y+b-3,3,6,color)
        for fuse,(a,b) in enumerate(self.fuse_positions):
            d.circle(x+a,y+b,6,SEA if fuse in self.fuses else AMBER)
        for point,color in ((self.path[0],SEA),(self.path[-1],AMBER)):
            d.circle(x+point[0],y+point[1],8,color)
        for label,point,color in (('START',self.path[0],SEA),('EXIT',self.path[-1],AMBER)):
            d.words(label,x+point[0],y+point[1]+18,1.19,color,align='center')
        d.words(f'FUSES {len(self.fuses)}/2',x+603,y+435,1.22,AMBER,align='right')

    def draw_loads(self,d,x,y):
        d.words('TOGGLE self.modules UNTIL ALL THREE LIVE LOADS MATCH THEIR TARGETS.',x+30,y+87,1.18,PAPER)
        d.words('EACH RELAY CAN ADD OR REMOVE LOAD ON MULTIPLE CIRCUITS.',x+30,y+108,1.15,MUTED)
        for i,(label,live,target) in enumerate(zip(CHANNELS,self.loads(),self.target_loads)):
            px = x+40+i*191
            color = SEA if live==target else AMBER
            d.rect(px,y+137,176,57,WELL)
            d.words(f'{label}  /  TARGET {target}',px+10,y+145,1.14,MUTED)
            d.words(str(live),px+164,y+166,2.6,color,align='right')
            d.words('LIVE',px+10,y+171,1.09,PAPER)
        for i,values in enumerate(self.modules):
            left,top = self.relay_bounds(i)
            px,py = x+left,y+top
            on = i in self.relays
            d.rect(px,py,176,60,rgb('294941') if on else WELL)
            d.rect(px,py,3,60,SEA if on else MUTED)
            d.words(f'RELAY {i+1}',px+11,py+10,1.35,PAPER)
            d.words('ON' if on else 'OFF',px+163,py+10,1.23,SEA if on else MUTED,align='right')
            d.words('   '.join(f'{a} {v:+d}' for a,v in zip(CHANNELS,values)),px+11,py+34,1.1,PAPER)
        d.rect(x+183,y+359,270,42,rgb('574433'))
        d.words('SPACE  /  SEND TEST',x+318,y+372,1.68,AMBER,align='center')

    def draw_router(self,d,x,y,now):
        d.words('ROUTE EACH INPUT TO THE OUTPUT IN THE ACTIVE ROW.',x+31,y+86,1.21,PAPER)
        d.words('THE ROW FLIPS AFTER EVERY CORRECT PULSE.',x+31,y+108,1.16,MUTED)
        for row,outputs in enumerate(self.routing):
            py = y+165+row*35
            active = self.routing_row()==row
            d.rect(x+38,py,558,32,rgb('284b45') if active else WELL)
            d.words('ROW '+CHANNELS[row],x+50,py+10,1.44,SEA if active else MUTED)
            for source,out in enumerate(outputs):
                d.words(f'{source+1} TO {out+1}',x+207+source*102,py+11,1.34,PAPER,align='center')
        d.words('ROUTING TABLE',x+42,y+143,1.08,MUTED)
        d.words(f'PACKET {self.packet+1}/2  /  '+('READ RIGHT TO LEFT' if self.packet else 'READ LEFT TO RIGHT'),
                x+319,y+253,1.37,AMBER,align='center')
        first = self.packet==0
        packet = self.packets[self.packet]
        for place,symbol in enumerate(packet):
            order = place if first else len(packet)-place-1
            bx = x+319+(place-(len(packet)-1)/2)*55
            active = order==self.step
            d.rect(bx-21,y+282,42,33,SEA if active else WELL)
            d.words(str(symbol+1),bx,y+291,2,PANEL if active else MUTED if order<self.step else PAPER,align='center')
        for i,color in enumerate(COLORS):
            bx = x+43+i*143
            d.rect(bx,y+337,123,51,mix(WELL,color,.16))
            d.rect(bx,y+337,123,3,color)
            d.words(f'OUT {i+1}',bx+61.5,y+354,1.83,color,align='center')
        d.words('CLICK AN OUTPUT OR PRESS 1 TO 4',x+603,y+435,1.16,MUTED,align='right')
