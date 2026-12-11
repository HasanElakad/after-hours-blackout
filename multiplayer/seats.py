"""World-space table seats shared by the client and room server."""
import math

BATTLE_X, BATTLE_Z = 0, -15.85
CONNECT_X, CONNECT_Z = 5.47, -19.105
STOOL_X = (-.36,.36)
STOOL_Z = .886
BATTLE_CHAIR_Z = (1.32,-1.32)
TABLE_STATIONS = ('battleship','connect')


def nearest_chair(station, x, z, yaw):
    if station=='battleship':
        chair = int(z<BATTLE_Z)
        cx,cz = BATTLE_X,BATTLE_Z+BATTLE_CHAIR_Z[chair]
        if abs(x-cx)>1.06 or abs(z-cz)>1.34:
            return None
    elif station=='connect':
        chair = int(x>=CONNECT_X)
        cx,cz = CONNECT_X+STOOL_X[chair],CONNECT_Z+STOOL_Z
        if z<cz+.16 or abs(z-cz)>1.42 or abs(x-cx)>.58:
            return None
    else:
        return None
    dx,dz = cx-x,cz-z
    distance = math.hypot(dx,dz)
    heading = math.radians(yaw)
    if distance>.1 and (dx*math.sin(heading)-dz*math.cos(heading))/distance<.33:
        return None
    return chair
