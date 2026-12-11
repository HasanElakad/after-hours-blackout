"""The arcade sidearm's cosmetic mesh and reload pose, drawn in tool space."""
import math

from arcade import rgb, smooth

FRAME = rgb('292e3b')
METAL = rgb('616b80')
DARK = rgb('151921')
EDGE = rgb('8792a4')
GRIP = rgb('343b47')


def disk(d,x,y,z,radius,length,shade,yaw=0,pitch=0):
    gl = d.gl
    gl.PushMatrix()
    gl.Translatef(x,y,z)
    gl.Rotatef(yaw,0,0,1)
    gl.Rotatef(pitch,1,0,0)
    d.cylinder(0,0,0,radius,length,shade,18)
    gl.PopMatrix()


def draw_sidearm(d,hands,sway,recoil,flash,reload_progress,empty):
    """All motion is shared by the gun and the first-person grip."""
    gl = d.gl
    loading = reload_progress is not None
    progress = reload_progress if loading else 0
    dip = math.sin(math.pi*progress)
    origin = (.205-.052*dip,-.181+sway-.035*dip,-.582+.050*recoil)
    roll,pitch = -7-30*dip,12*recoil-20*dip
    hands.arm('sidearm',origin,roll,pitch)
    travel = magazine_travel(progress)
    reach = smooth((progress-.045)/.17)*(1-smooth((progress-.76)/.18))
    hand_offset = (-.055*(1-reach),-travel-.29*(1-reach),.08*(1-reach))
    if loading:
        hands.arm('magazine',origin,roll,pitch,side=-1,local_offset=hand_offset)
    gl.Translatef(*origin)
    gl.Rotatef(roll,0,0,1)
    gl.Rotatef(pitch,1,0,0)
    model(d,.049*recoil+(.034 if empty and progress<.77 else 0),travel)
    hands.grip('sidearm')
    if loading:
        hands.grip('magazine',offset=hand_offset)
    if flash:
        muzzle_flash(d)


def magazine_travel(progress):
    if not progress:
        return 0
    return .092*smooth((progress-.12)/.26)*(1-smooth((progress-.48)/.32))


def body(d):
    d.rounded_box(-.059,.025,-.303,.118,.073,.344,FRAME,.012)
    d.rounded_box(-.053,-.117,-.065,.106,.151,.108,GRIP,.016)
    d.rounded_box(-.048,-.023,-.170,.096,.022,.122,FRAME,.010)
    d.rounded_box(-.050,-.031,-.176,.100,.076,.024,FRAME,.009)
    d.rounded_box(-.016,-.006,-.105,.033,.036,.017,METAL,.006)
    for side in (-1,1):
        x = side*.051
        # Side insets, recessed dots, and separate sheet-metal edges.
        d.box(x,-.079,-.049,.004,.081,.075,DARK)
        for row in range(5):
            for column in range(4):
                z = -.041+column*.017+(row%2)*.004
                d.box(x+side*.003,-.089+row*.017,z,.002,.006,.007,EDGE if row%3==0 else METAL)
        d.box(side*.059,.035,-.259,.004,.012,.126,EDGE)
        for z in (-.012,-.058):
            disk(d,side*.057,.055,z,.007,.004,DARK,yaw=-90*side)
        d.box(side*.060,.027,-.064,.008,.014,.036,METAL)


def slide(d, travel):
    gl = d.gl
    disk(d,0,.103,-.326,.020,.025,DARK,pitch=-90)
    disk(d,0,.103,-.349,.013,.004,rgb('0c1019'),pitch=-90)
    gl.PushMatrix()
    gl.Translatef(0,0,travel)
    d.rounded_box(-.055,.075,-.320,.110,.064,.353,METAL,.013)
    d.rounded_box(-.051,.113,-.300,.102,.019,.317,EDGE,.008)
    d.box(-.041,.131,-.195,.082,.007,.075,DARK)
    d.box(-.018,.138,-.191,.036,.005,.059,rgb('adb4c0'))
    for side in (-1,1):
        d.box(side*.055,.085,-.262,.004,.018,.128,rgb('414c61'))
        for z in (-.092,-.077,-.062,-.047,-.032,-.017):
            d.box(side*.055,.090,z,.005,.039,.004,DARK)
    d.rounded_box(-.022,.134,-.012,.044,.015,.025,DARK,.004)
    d.box(-.006,.150,-.015,.012,.004,.010,rgb('7bbdb4'))
    d.box(-.009,.132,-.285,.018,.016,.014,DARK)
    d.box(-.004,.148,-.285,.008,.004,.006,rgb('d9d98c'))
    gl.PopMatrix()


def magazine(d,travel):
    d.rounded_box(-.041,-.108-travel,-.053,.082,.093,.071,METAL,.009)
    d.rounded_box(-.053,-.128-travel,-.067,.106,.021,.102,FRAME,.008)


def muzzle_flash(d):
    glow,hot = rgb('ffb65f'),rgb('fff2c3')
    d.poly(((0,.18,-.361),(.083,.104,-.42),(0,.039,-.361)),glow)
    d.poly(((-.073,.106,-.39),(0,.15,-.53),(.047,.075,-.370)),hot)
    d.poly(((-.04,.130,-.34),(.048,.122,-.36),(0,.058,-.446)),hot)

def model(d,recoil=0,travel=0):
    gl = d.gl
    if not hasattr(d,'sidearm_lists'):
        d.sidearm_lists = gl.GenLists(3)
        for offset,draw in enumerate((lambda:body(d),lambda:slide(d,0),lambda:magazine(d,0))):
            gl.NewList(d.sidearm_lists+offset,4864)
            draw()
            gl.EndList()
    gl.CallList(d.sidearm_lists)
    gl.PushMatrix()
    gl.Translatef(0,0,recoil)
    gl.CallList(d.sidearm_lists+1)
    gl.PopMatrix()
    gl.PushMatrix()
    gl.Translatef(0,-travel,0)
    gl.CallList(d.sidearm_lists+2)
    gl.PopMatrix()
