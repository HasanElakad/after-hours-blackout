"""Client-side interpolation for room poses and authoritative table actions."""
from collections import deque
import math


from multiplayer.motion import PoseTrack


class ActionTime:
    """Advance every frame and reconcile small timing differences without rewinding."""
    def __init__(self):
        self.key = None
        self.age = 0
        self.server_age = 0
        self.since_update = 0

    def sync(self, key, age=0):
        if key!=self.key or age+1<self.server_age:
            self.age = age
        self.key = key
        self.server_age = age
        self.since_update = 0
        return self.age

    def advance(self, dt, paused):
        if self.key is None or paused:
            return self.age
        self.since_update += dt
        target = self.server_age+min(.13,self.since_update)
        rate = min(1.55,max(.42,1+6*(target-self.age-dt)))
        self.age = max(self.age,min(self.server_age+.14,self.age+dt*rate))
        return self.age


def path_pose(points, progress):
    """Sample a path with rounded corners and translate yaw from its tangent."""
    distances = [math.dist(a,b) for a,b in zip(points,points[1:])]
    distance = sum(distances)*max(0,min(1,progress))
    segment = 0
    while segment<len(distances)-1 and distance>distances[segment]:
        distance -= distances[segment]
        segment += 1
    u = distance/distances[segment]
    a,b = points[segment:segment+2]
    before = points[max(0,segment-1)]
    after = points[min(len(points)-1,segment+2)]
    position,velocity = [],[]
    for p0,p1,p2,p3 in zip(before,a,b,after):
        m1,m2 = (p2-p0)*.36,(p3-p1)*.36
        c2 = 3*(p2-p1)-2*m1-m2
        c3 = 2*(p1-p2)+m1+m2
        position.append(p1+u*(m1+u*(c2+u*c3)))
        velocity.append(m1+u*(2*c2+3*c3*u))
    return (*position,math.degrees(math.atan2(*velocity)))
