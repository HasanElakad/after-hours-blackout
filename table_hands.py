"""OpenGL hand poses and joint-driven sleeves for the tabletop games."""

import math


def lerp(a, b, t):
    return tuple(x+(y-x)*t for x,y in zip(a,b))


def ease(t):
    t = min(1,max(0,t))
    return t*t*(3-2*t)


def motion(start, end, t, *, lift=0):
    """A continuous reach that eases in and out at both contact points."""
    u = ease(t)
    x,y,z = lerp(start,end,u)
    return x,y+4*u*(1-u)*lift,z


def return_motion(start, clearance, end, t):
    u = ease(t)
    # Keep one continuous curved path after releasing the piece.
    control = tuple(c+(c-a)*.68 for a,c in zip(start,clearance))
    return lerp(lerp(start,control,u),lerp(control,end,u),u)


def offset(point, vector):
    return tuple(a+b for a,b in zip(point,vector))


def unit(vector):
    length = math.hypot(*vector)
    return tuple(v/max(length,1e-8) for v in vector)


def elbow_joint(shoulder, wrist, pole, upper=.300, lower=.277):
    direction = unit(tuple(b-a for a,b in zip(shoulder,wrist)))
    distance = math.dist(shoulder,wrist)
    if distance>upper+lower-.012:
        # A small forward weight shift keeps the arm at its modeled length.
        shift = distance-(upper+lower-.012)
        shoulder = offset(shoulder,tuple(v*shift for v in direction))
        distance -= shift
    distance = max(.040,distance)
    along = (upper*upper-lower*lower+distance*distance)/(2*distance)
    projection = sum(a*b for a,b in zip(pole,direction))
    perpendicular = unit(tuple(a-b*projection for a,b in zip(pole,direction)))
    height = math.sqrt(max(0,upper*upper-along*along))
    elbow = offset(shoulder,tuple(a*along+b*height for a,b in zip(direction,perpendicular)))
    return shoulder,elbow


def limb(draw, start, end, radius, mesh):
    gl = draw.gl
    dx,dy,dz = tuple(b-a for a,b in zip(start,end))
    length = math.hypot(dx,dy,dz)
    if length<1e-6:
        return
    gl.PushMatrix()
    gl.Translatef(*lerp(start,end,.5))
    horizontal = math.hypot(dx,dz)
    if horizontal>1e-6:
        gl.Rotatef(math.degrees(math.atan2(horizontal,dy)),dz,0,-dx)
    elif dy<0:
        gl.Rotatef(180,1,0,0)
    gl.Scalef(radius,length,radius)
    gl.CallList(mesh)
    gl.PopMatrix()


class Hands:
    def __init__(self, draw, sleeve, skin):
        self.d = draw
        self.gl = draw.gl
        self.mesh = self.gl.GenLists(5)
        cuff = lerp(sleeve,(.78,.73,.74,1),.27)
        self.gl.NewList(self.mesh,4864)
        draw.lathe(((-.57,.77,.77,0),(-.45,1,1,0),(-.16,.95,.94,0),
                    (.16,.85,.82,0),(.55,.67,.65,0)),sleeve,20)
        self.gl.EndList()
        self.gl.NewList(self.mesh+1,4864)
        draw.lathe(((-.53,.83,.86,0),(-.35,1,1,0),(.31,1,1,0),
                    (.53,.85,.86,0)),cuff,20)
        self.gl.EndList()
        self.gl.NewList(self.mesh+2,4864)
        draw.ellipsoid(0,0,-.016,.024,.014,.025,skin,16)
        draw.ellipsoid(-.002,-.002,-.039,.028,.015,.029,skin,20)
        self.gl.EndList()
        self.gl.NewList(self.mesh+3,4864)
        draw.ellipsoid(0,0,-.48,.98,.95,.64,skin,12)
        self.gl.EndList()
        self.gl.NewList(self.mesh+4,4864)
        draw.ellipsoid(.024,-.006,-.042,.011,.011,.021,skin,15)
        self.gl.EndList()

    def fingers(self,grip):
        gl = self.gl
        gl.CallList(self.mesh+2)
        gl.CallList(self.mesh+4)
        for index,length in enumerate((.032,.040,.044,.037)):
            curl = grip*(.74 if index==3 else 1)
            gl.PushMatrix()
            gl.Translatef(-.024+index*.0145,-.003,-.060)
            gl.Rotatef(-7-curl*49,1,0,0)
            gl.PushMatrix()
            gl.Scalef(.0071,.007,length*.57)
            gl.CallList(self.mesh+3)
            gl.PopMatrix()
            gl.Translatef(0,0,-length*.52)
            gl.Rotatef(-10-curl*38,1,0,0)
            gl.Scalef(.0063,.0066,length*.50)
            gl.CallList(self.mesh+3)
            gl.PopMatrix()
        gl.PushMatrix()
        gl.Translatef(.033,-.010,-.052)
        gl.Rotatef(-15-26*grip,1,0,0)
        gl.Rotatef(-23+52*grip,0,1,0)
        gl.Scalef(.009,.009,.029)
        gl.CallList(self.mesh+3)
        gl.PopMatrix()

    def reach(self, shoulder, tip, *, back, pole, roll=0, grip=0, radius=.041, sleeve_origin=None):
        wrist = offset(tip,back)
        shoulder,elbow = elbow_joint(shoulder,wrist,pole)
        limb(self.d,sleeve_origin or shoulder,elbow,radius,self.mesh)
        limb(self.d,elbow,wrist,radius*.87,self.mesh)
        limb(self.d,lerp(elbow,wrist,.875),wrist,radius*.62,self.mesh+1)
        dx,dy,dz = tuple(a-b for a,b in zip(tip,wrist))
        gl = self.gl
        gl.PushMatrix()
        gl.Translatef(*wrist)
        gl.Rotatef(math.degrees(math.atan2(-dx,-dz)),0,1,0)
        gl.Rotatef(math.degrees(math.atan2(dy,math.hypot(dx,dz))),1,0,0)
        gl.Rotatef(roll,0,0,1)
        self.fingers(min(1,max(0,grip)))
        gl.PopMatrix()

    def player(self, tip, *, shoulder_z, shoulder_y, camera_z, grip, down=0):
        x,_,_ = tip
        shoulder = (.229,shoulder_y,shoulder_z)
        self.reach(shoulder,tip,back=(.023,.018+down*.055,.085-down*.041),
                   pole=(.8,-.8,.21),roll=-17+12*x,grip=grip,radius=.038,
                   sleeve_origin=(.40,shoulder_y-.39,camera_z+.06))
