"""The post-repair Lightcycle match on the cabinet's special service grid."""
import math

from arcade import rgb
from games import tron_rules as rules

MINT = rgb('71efd7')
PINK = rgb('fb87b5')
PAPER = rgb('f6e9d9')
MUTED = rgb('a1a9bb')
GOLD = rgb('ffcb87')
INK = rgb('0d121e')
GRID = rgb('202739')
BARRIER = rgb('536078')
HEADINGS = {13:0,126:0,2:1,124:1,1:2,125:2,0:3,123:3}


class MidnightMatch:
    def __init__(self):
        self.scores = [0,0]
        self.round = 0
        self.winner = None
        self.start_round()

    def start_round(self):
        self.round += 1
        self.state = rules.start_round(self.round)
        rows = (6,21) if self.round%2 else (8,19)
        self.blockers = tuple((x,y) for y in rows for x in range(13,25)
                              if x not in (18,19))
        blocked = sum(rules.bit(cell) for cell in self.blockers)
        first,second = self.state.riders
        self.state = rules.State((first._replace(trail=first.trail|blocked),second))
        self.paths = [[rider.cell] for rider in self.state.riders]
        self.heading = self.state.riders[0].heading
        self.clock = 2.4
        self.crashed = None

    def steer(self,key):
        heading = HEADINGS.get(key)
        if heading is not None and heading in rules.turns(self.state.riders[0].heading):
            self.heading = heading

    def update(self,dt):
        if self.winner is not None:
            return None
        self.clock -= dt
        if self.clock>0:
            return None
        if self.crashed is not None:
            self.start_round()
            return None
        from games.lightcycle import bfs_turn
        opponent = bfs_turn(self.state,1)
        self.state,self.crashed = rules.advance(self.state,(self.heading,opponent))
        for i,rider in enumerate(self.state.riders):
            if not self.crashed[i]:
                self.paths[i].append(rider.cell)
        if not any(self.crashed):
            self.crashed = None
            self.clock = max(.076,.117-(self.round-1)*.008)
            return None
        self.clock = 1.55
        if not all(self.crashed):
            victor = int(self.crashed[0])
            self.scores[victor] += 1
            if self.scores[victor]==2:
                self.winner = victor
                return 'win' if victor==0 else 'loss'
        return 'round'

    def draw(self,d,w,h):
        d.rect(0,0,w,h,INK)
        d.words('MIDNIGHT RUN',w/2,29,4.1,PAPER,align='center')
        d.words('AFTER HOURS  /  LIGHTCYCLE',w/2,68,1.45,MUTED,align='center')
        unit = min((w-180)/rules.COLS,(h-230)/rules.ROWS)
        width,height = rules.COLS*unit,rules.ROWS*unit
        left,top = (w-width)/2,(h-height)/2+23
        d.rect(left-6,top-6,width+12,height+12,rgb('333e56'))
        d.rect(left,top,width,height,rgb('101928'))
        for i in range(rules.COLS):
            d.rect(left+i*unit,top,.8,height,GRID)
        for i in range(rules.ROWS):
            d.rect(left,top+i*unit,width,.8,GRID)
        for x,y in self.blockers:
            d.rect(left+x*unit+.8,top+y*unit+.8,unit-1,unit-1,BARRIER)
        for i,color in enumerate((MINT,PINK)):
            for x,y in self.paths[i]:
                d.rect(left+x*unit+2,top+y*unit+2,unit-4,unit-4,color)
            x,y = self.paths[i][-1]
            d.rect(left+x*unit+3,top+y*unit+3,unit-6,unit-6,PAPER)
        d.words(f'YOU  {self.scores[0]}',left,top-28,2.1,MINT)
        d.words(f'MARA  {self.scores[1]}',left+width,top-28,2.1,PINK,align='right')
        d.words(f'ROUND {self.round}  /  FIRST TO TWO',w/2,top-24,1.37,PAPER,align='center')
        line = None
        if self.winner is not None:
            line = 'HOUSE RECORD SET' if self.winner==0 else 'MARA TAKES THE MATCH'
            sub = 'ENTER  RETURN TO ARCADE' if self.winner==0 else 'R  REMATCH   /   ENTER  RETURN'
        elif self.crashed is not None:
            line = 'DOUBLE CRASH' if all(self.crashed) else 'ROUND TO MARA' if self.crashed[0] else 'ROUND TO YOU'
            sub = 'NEXT ROUND'
        elif len(self.paths[0])==1:
            line = str(max(1,math.ceil(self.clock/.8)))
            sub = 'GRID STARTING'
        if line:
            d.rect(w/2-210,h/2-31,420,107,INK)
            d.rect(w/2-210,h/2-31,420,3,GOLD)
            d.words(line,w/2,h/2-7,2.7,GOLD,align='center')
            d.words(sub,w/2,h/2+39,1.36,PAPER,align='center')
        d.words('WASD OR ARROWS  STEER    /    ESC  PAUSE',w/2,h-35,1.46,MUTED,align='center')
