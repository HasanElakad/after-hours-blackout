"""Camera-space sleeves and fitted OpenGL grips for the worker's tools."""
import math

from arcade import rgb
from table_hands import lerp, limb

SKIN = rgb('b78471')
KNUCKLE = rgb('bf8b77')
THUMB = rgb('b38170')
SLEEVE = rgb('455364')
CUFF = rgb('323d4d')


class ViewHands:
    def __init__(self,draw,skin=SKIN):
        self.d,self.gl = draw,draw.gl
        self.skin = skin
        self.knuckle = tuple(min(1,c*1.045) for c in skin[:3])+(1,)
        self.thumb = tuple(c*.98 for c in skin[:3])+(1,)
        gl = self.gl
        self.mesh = gl.GenLists(6)
        draw_meshes = (self.sleeve_mesh,self.cuff_mesh,
                       lambda:self.shaft_grip(-.105,.018),
                       lambda:self.shaft_grip(.102,.034,left=True),
                       self.sidearm_grip,self.magazine_grip)
        for i,draw_mesh in enumerate(draw_meshes):
            gl.NewList(self.mesh+i,4864)
            draw_mesh()
            gl.EndList()

    def sleeve_mesh(self):
        d = self.d
        d.lathe(((-.56,.83,.78,0),(-.42,1,.84,0),(-.19,.96,.77,.03),
                 (.08,.88,.72,.06),(.31,.77,.64,.05),(.54,.64,.60,0)),SLEEVE)
        # Two cloth folds at the wrist end, in the direction of the taper.
        d.lathe(((.32,.762,.638,.05),(.36,.787,.659,.045),(.40,.741,.637,.04)),rgb('4a596a'))

    def cuff_mesh(self):
        d = self.d
        d.lathe(((-.54,.95,.87,0),(-.36,1,.92,0),(.31,.96,.89,0),(.54,.91,.80,0)),CUFF)
        for lo in (-.47,.31):
            d.lathe(((lo,.956,.899,0),(lo+.10,1,.925,0)),rgb('48566a'))

    def finger(self,nodes,color):
        # Tapered overlapping pads keep the bend continuous between joints.
        gl,d = self.gl,self.d
        for index,((ax,ay,az,ar),(bx,by,bz,br)) in enumerate(zip(nodes,nodes[1:])):
            dx,dy,dz = bx-ax,by-ay,bz-az
            length = math.hypot(dx,dy,dz)
            gl.PushMatrix()
            gl.Translatef((ax+bx)/2,(ay+by)/2,(az+bz)/2)
            horizontal = math.hypot(dx,dz)
            if horizontal>1e-6:
                gl.Rotatef(math.degrees(math.atan2(horizontal,dy)),dz,0,-dx)
            elif dy<0:
                gl.Rotatef(180,1,0,0)
            radius = (ar+br)/2
            d.ellipsoid(0,0,0,radius,(length*.62+radius*.58),radius*.86,
                        self.knuckle if index==0 else color,14)
            gl.PopMatrix()

    def shaft_grip(self,y,radius,left=False):
        d,gl = self.d,self.gl
        gl.PushMatrix()
        if left:
            gl.Scalef(-1,1,1)
        hold = radius+.026
        d.ellipsoid(hold+.021,y-.025,.018,.036,.032,.025,self.skin,22)
        d.ellipsoid(hold+.004,y-.005,.012,.031,.042,.029,self.skin,22)
        d.ellipsoid(hold+.015,y-.027,.026,.031,.028,.017,self.thumb,18)
        for i,(dy,extent,width) in enumerate(((.028,1.67,.0118),(.009,1.93,.0121),
                                               (-.010,1.87,.0112),(-.028,1.60,.0094))):
            ring = radius+.008
            nodes = [(hold+.002,y+dy,.030,width),(radius+.011,y+dy,.034,width)]
            for j in range(1,6):
                angle = .80-(.80+extent)*j/5
                nodes.append((math.sin(angle)*ring,y+dy-.002*j/5,
                              math.cos(angle)*ring+.004,width*(1-.35*j/5)))
            self.finger(nodes,self.skin)
        self.finger(((hold+.015,y-.037,-.002,.016),(hold-.002,y-.015,-.030,.014),
                     (radius*.44,y+.007,-radius-.017,.012),(-.005,y+.018,-radius-.014,.010)),self.thumb)
        gl.PopMatrix()

    def sidearm_grip(self):
        d = self.d
        d.ellipsoid(.050,-.070,.050,.037,.043,.036,self.skin,22)
        d.ellipsoid(.043,-.048,.040,.035,.044,.029,self.skin,22)
        d.ellipsoid(.047,-.087,.064,.034,.025,.024,self.thumb,18)
        for i,y in enumerate((-.041,-.065,-.088)):
            width = .0114-i*.001
            self.finger(((.058,y,.034,width),(.060,y,-.031,width),(.040,y,-.074,width*.94),
                         (.008,y,-.077,width*.87),(-.018,y,-.066,width*.71)),self.skin)
        self.finger(((.064,-.022,.021,.011),(.067,-.011,-.025,.0105),
                     (.065,.001,-.067,.010),(.064,.004,-.108,.008)),self.skin)
        self.finger(((.045,-.065,.075,.015),(.007,-.041,.075,.014),
                     (-.030,-.018,.045,.012),(-.047,-.015,.019,.0095)),self.thumb)

    def magazine_grip(self):
        gl = self.gl
        gl.PushMatrix()
        gl.Translatef(-.010,-.133,-.023)
        self.shaft_grip(0,.026,left=True)
        gl.PopMatrix()

    @staticmethod
    def transformed(point,origin,roll,pitch):
        x,y,z = point
        c,s = math.cos(math.radians(pitch)),math.sin(math.radians(pitch))
        height,depth = y*c-z*s,y*s+z*c
        c,s = math.cos(math.radians(roll)),math.sin(math.radians(roll))
        return origin[0]+x*c-height*s,origin[1]+x*s+height*c,origin[2]+depth

    def arm(self,tool,origin,roll,pitch,side=1,local_offset=(0,0,0)):
        local = {'broom':(.068,-.141,.026),
                 'sidearm':(.061,-.098,.070),
                 'light':(-.080,.077,.024),
                 'magazine':(-.090,-.161,.002)}[tool]
        wrist = self.transformed(tuple(a+b for a,b in zip(local,local_offset)),origin,roll,pitch)
        elbow = (side*.415,-.55,-.15)
        limb(self.d,elbow,wrist,.053,self.mesh)
        limb(self.d,lerp(elbow,wrist,.80),lerp(elbow,wrist,.97),.033,self.mesh+1)
        limb(self.d,lerp(elbow,wrist,.92),wrist,.025,self.mesh+1)

    def grip(self,tool,offset=(0,0,0)):
        gl = self.gl
        gl.PushMatrix()
        gl.Translatef(*offset)
        gl.CallList(self.mesh+{'broom':2,'light':3,'sidearm':4,'magazine':5}[tool])
        gl.PopMatrix()

    def flashlight(self,service,sway,*,left=True,lower=0):
        d,gl = self.d,self.gl
        side = -1 if left else 1
        origin = (side*.253+sway,-.229+sway-lower,-.541+min(.16,lower*.29))
        roll,pitch = (-7 if left else 7),263
        gl.PushMatrix()
        gl.LoadIdentity()
        if not left:
            gl.Scalef(-1,1,1)
            origin = (-origin[0],origin[1],origin[2])
            roll = -roll
        self.arm('light',origin,roll,pitch,side=-1)
        gl.Translatef(*origin)
        gl.Rotatef(roll,0,0,1)
        gl.Rotatef(pitch,1,0,0)
        gl.CallList(service.geometry+2)
        self.grip('light')
        gl.PopMatrix()
