#!/usr/bin/env python3
"""After Hours, a first-person arcade for macOS. Run with Python 3.10+."""

import ctypes as C
import math
import platform
import random
import sys
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

from battleship_table import BattleshipTable, TABLE_X, TABLE_Z
from connect4_table import ConnectFourTable, X as CONNECT_X, Z as CONNECT_Z
from table_hands import Hands
from multiplayer.client import Online


class Point(C.Structure):
    _fields_ = [('x', C.c_double), ('y', C.c_double)]


class Size(C.Structure):
    _fields_ = [('width', C.c_double), ('height', C.c_double)]


class Rect(C.Structure):
    _fields_ = [('origin', Point), ('size', Size)]


P = C.c_void_p
U = C.c_ulong
I = C.c_int
F = C.c_float
DOUBLE = C.c_double
B = C.c_bool


class MacWindow:
    """Small Cocoa and OpenGL context binding. All drawing goes through GL."""

    def __init__(self, width=1280, height=800):
        C.CDLL('/System/Library/Frameworks/AppKit.framework/AppKit')
        self.objc = C.CDLL('/usr/lib/libobjc.A.dylib')
        self.objc.objc_getClass.argtypes = [C.c_char_p]
        self.objc.objc_getClass.restype = P
        self.objc.sel_registerName.argtypes = [C.c_char_p]
        self.objc.sel_registerName.restype = P
        self.signatures = {}
        self.classes = {}
        self.selectors = {}
        self.pool = self.call(self.cls('NSAutoreleasePool'), 'new', P)
        self.app = self.call(self.cls('NSApplication'), 'sharedApplication', P)
        self.call(self.app, 'setActivationPolicy:', B, (C.c_long,), 0)
        frame = Rect(Point(0, 0), Size(width, height))
        self.window = self.call(self.call(self.cls('NSWindow'), 'alloc', P),
                                'initWithContentRect:styleMask:backing:defer:', P,
                                (Rect, U, U, B), frame, 15, 2, False)
        self.call(self.window, 'setCollectionBehavior:', None, (U,), 1 << 7)
        self.call(self.window, 'setReleasedWhenClosed:', None, (B,), False)
        self.call(self.window, 'setContentMinSize:', None, (Size,), Size(740, 470))
        name = self.string('AFTER HOURS / Blackout')
        self.call(self.window, 'setTitle:', None, (P,), name)
        attrs = (C.c_uint * 13)(5, 8, 24, 11, 8, 12, 24, 73, 55, 1, 56, 4, 0)
        pixel = self.call(self.call(self.cls('NSOpenGLPixelFormat'), 'alloc', P),
                          'initWithAttributes:', P, (P,), attrs)
        if not pixel:
            attrs = (C.c_uint * 9)(5, 8, 24, 11, 8, 12, 24, 73, 0)
            pixel = self.call(self.call(self.cls('NSOpenGLPixelFormat'), 'alloc', P),
                              'initWithAttributes:', P, (P,), attrs)
        if not pixel:
            raise RuntimeError('Cocoa could not create an OpenGL pixel format.')
        self.view = self.call(self.call(self.cls('NSOpenGLView'), 'alloc', P),
                              'initWithFrame:pixelFormat:', P, (Rect, P), frame, pixel)
        self.call(self.view, 'setWantsBestResolutionOpenGLSurface:', None, (B,), False)
        self.call(self.window, 'setContentView:', None, (P,), self.view)
        self.call(self.window, 'setAcceptsMouseMovedEvents:', None, (B,), True)
        self.call(self.window, 'center')
        self.call(self.app, 'finishLaunching')
        self.call(self.window, 'makeKeyAndOrderFront:', None, (P,), None)
        self.call(self.app, 'activateIgnoringOtherApps:', None, (B,), True)
        self.context = self.call(self.view, 'openGLContext', P)
        if not self.context:
            raise RuntimeError('Cocoa could not create an OpenGL context.')
        self.call(self.context, 'makeCurrentContext')
        interval = I(1)
        self.call(self.context, 'setValues:forParameter:', None, (P, C.c_long), C.byref(interval), 222)
        self.mode = self.string('kCFRunLoopDefaultMode')
        self.past = self.call(self.cls('NSDate'), 'distantPast', P)
        core = C.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
        self.associate = core.CGAssociateMouseAndMouseCursorPosition
        self.associate.argtypes = [C.c_uint32]
        self.associate.restype = I
        self.captured = False
        self.windowed_mode = None
        self.intel_bounds = None
        if platform.machine() == 'x86_64':
            self.intel_bounds = C.CFUNCTYPE(None, C.POINTER(Rect), P, P)(
                ('objc_msgSend_stret', self.objc))

    def cls(self, name):
        if name not in self.classes:
            self.classes[name] = self.objc.objc_getClass(name.encode())
        return self.classes[name]

    def call(self, receiver, name, result=None, args=(), *values):
        if name not in self.selectors:
            self.selectors[name] = self.objc.sel_registerName(name.encode())
        signature = (result, args)
        if signature not in self.signatures:
            self.signatures[signature] = C.CFUNCTYPE(result, P, P, *args)(
                ('objc_msgSend', self.objc))
        return self.signatures[signature](receiver, self.selectors[name], *values)

    def string(self, value):
        return self.call(self.cls('NSString'), 'stringWithUTF8String:', P, (C.c_char_p,), value.encode())

    def rect(self, receiver, selector):
        if self.intel_bounds:
            result = Rect()
            self.intel_bounds(C.byref(result),receiver,self.objc.sel_registerName(selector.encode()))
            return result
        return self.call(receiver,selector,Rect)

    def size(self):
        bounds = self.rect(self.view,'bounds').size
        return max(1,round(bounds.width)),max(1,round(bounds.height))

    def capture(self, enabled):
        if self.captured != enabled:
            self.associate(not enabled)
            self.call(self.cls('NSCursor'), 'hide' if enabled else 'unhide')
            self.captured = enabled

    @property
    def fullscreen(self):
        return self.windowed_mode is not None or bool(self.call(self.window,'styleMask',U) & (1 << 14))

    def toggle_fullscreen(self):
        self.capture(False)
        style = self.call(self.window,'styleMask',U)
        if style & (1 << 14):
            self.call(self.window,'toggleFullScreen:',None,(P,),None)
            return
        if self.windowed_mode is None:
            screen = self.call(self.window,'screen',P)
            screen = screen or self.call(self.cls('NSScreen'),'mainScreen',P)
            frame = self.rect(screen,'frame')
            presentation = self.call(self.app,'presentationOptions',U)
            self.windowed_mode = (self.rect(self.window,'frame'),style,presentation)
            style = 1 << 3
            presentation = (1 << 1) | (1 << 3)
        else:
            frame,style,presentation = self.windowed_mode
            self.windowed_mode = None
        self.call(self.app,'setPresentationOptions:',None,(U,),presentation)
        self.call(self.window,'setStyleMask:',None,(U,),style)
        self.call(self.window,'setFrame:display:',None,(Rect,B),frame,True)
        self.call(self.window,'makeKeyAndOrderFront:',None,(P,),None)
        self.call(self.context,'update')

    def events(self):
        pool = self.call(self.cls('NSAutoreleasePool'), 'new', P)
        events = []
        try:
            while event := self.call(self.app, 'nextEventMatchingMask:untilDate:inMode:dequeue:',
                                     P, (U, P, P, B), U(-1).value, self.past, self.mode, True):
                kind = self.call(event, 'type', U)
                if kind in (10, 11):
                    code = self.call(event, 'keyCode', C.c_ushort)
                    modifiers = self.call(event, 'modifierFlags', U)
                    shortcut = code==103 or (code==3 and modifiers & (1 << 20) and modifiers & (1 << 18))
                    if shortcut:
                        if kind==10 and not self.call(event,'isARepeat',B):
                            events.append(('fullscreen',))
                        continue
                    if kind == 10 and code == 12 and modifiers & (1 << 20):
                        events.append(('quit',))
                        continue
                    if not (modifiers & (1 << 20)):
                        events.append(('down' if kind == 10 else 'up', code))
                        if kind == 10 and not modifiers & (1 << 18):
                            chars = self.call(event, 'characters', P)
                            raw = self.call(chars, 'UTF8String', C.c_char_p) if chars else None
                            if raw and len(raw)==1 and 32<=raw[0]<127:
                                events.append(('text', chr(raw[0])))
                        continue
                if kind == 12 and self.call(event, 'keyCode', C.c_ushort) in (56,60):
                    down = self.call(event, 'modifierFlags', U) & (1 << 17)
                    events.append(('down' if down else 'up', SHIFT))
                if kind in (5, 6, 7, 27) and self.captured:
                    events.append(('mouse', self.call(event, 'deltaX', DOUBLE), self.call(event, 'deltaY', DOUBLE)))
                if (kind == 1 or (kind in (5, 6, 7, 27) and not self.captured)) and self.call(event, 'window', P) == self.window:
                    point = self.call(event, 'locationInWindow', Point)
                    width, height = self.size()
                    if kind != 1 or (0 <= point.x < width and 0 <= point.y < height):
                        events.append(('click' if kind == 1 else 'pointer', point.x, height-point.y))
                self.call(self.app, 'sendEvent:', None, (P,), event)
            if not self.call(self.window, 'isVisible', B) and not self.call(self.window, 'isMiniaturized', B):
                events.append(('quit',))
            focused = self.focused()
            if getattr(self,'was_focused',True) and not focused:
                events.append(('blur',))
            self.was_focused = focused
            self.call(self.app, 'updateWindows')
        finally:
            self.call(pool, 'drain')
        return events

    def focused(self):
        return self.call(self.window, 'isKeyWindow', B)

    def swap(self):
        self.call(self.context, 'flushBuffer')

    def close(self):
        if self.windowed_mode is not None:
            self.call(self.app,'setPresentationOptions:',None,(U,),self.windowed_mode[2])
        self.capture(False)
        self.call(self.window, 'close')
        self.call(self.pool, 'drain')


class GL:
    def __init__(self):
        library = (C.WinDLL('opengl32.dll') if sys.platform=='win32' else
                   C.CDLL('/System/Library/Frameworks/OpenGL.framework/OpenGL'))
        signatures = {
            'Begin': [I], 'End': [], 'Color4f': [F]*4, 'TexCoord2f': [F]*2,
            'Vertex3f': [F]*3, 'Enable': [I], 'Disable': [I], 'BindTexture': [I, I],
            'GenTextures': [I, P], 'TexParameteri': [I, I, I],
            'TexImage2D': [I, I, I, I, I, I, I, I, P],
            'TexSubImage2D': [I, I, I, I, I, I, I, I, P], 'DeleteTextures': [I,P],
            'Viewport': [I]*4, 'Clear': [I], 'ClearColor': [F]*4,
            'MatrixMode': [I], 'LoadIdentity': [], 'Frustum': [DOUBLE]*6, 'Ortho': [DOUBLE]*6,
            'Translatef': [F]*3, 'Rotatef': [F]*4, 'Scalef': [F]*3, 'BlendFunc': [I, I],
            'DepthMask': [C.c_ubyte], 'Fogf': [I, F], 'Fogfv': [I, P],
            'NewList': [I, I], 'EndList': [], 'CallList': [I], 'GenLists': [I],
            'PushMatrix': [], 'PopMatrix': [], 'GetError': [],
            'ReadPixels': [I, I, I, I, I, I, P],
            'EnableClientState': [I], 'DisableClientState': [I],
            'VertexPointer': [I, I, I, P], 'ColorPointer': [I, I, I, P],
            'DrawElements': [I, I, I, P],
        }
        for name, args in signatures.items():
            fn = getattr(library, 'gl' + name)
            fn.argtypes = args
            fn.restype = C.c_uint if name in ('GenLists', 'GetError') else None
            setattr(self, name, fn)

    def texture(self, width, height, pixels, *, repeat=False):
        name = I()
        self.GenTextures(1, C.byref(name))
        self.BindTexture(3553, name.value)
        for parameter, value in ((10241, 9729), (10240, 9729),
                                 (10242, 10497 if repeat else 33071),
                                 (10243, 10497 if repeat else 33071)):
            self.TexParameteri(3553, parameter, value)
        self.TexImage2D(3553, 0, 6408, width, height, 0, 6408, 5121, pixels)
        return name.value

    def refresh(self, texture, width, height, pixels):
        self.BindTexture(3553, texture)
        self.TexSubImage2D(3553, 0, 0, 0, width, height, 6408, 5121, pixels)

    def delete_texture(self, texture):
        self.DeleteTextures(1, C.byref(I(texture)))


ALPHABET = dict(zip(
    'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-./:+[]<>!?&',
    (
        '0E11111F111111','1E11111E11111E','0F10101010100F','1E11111111111E',
        '1F10101E10101F','1F10101E101010','0F10101711110F','1111111F111111',
        '1F04040404041F','0702020212120C','11121418141211','1010101010101F',
        '111B1515111111','11191513111111','0E11111111110E','1E11111E101010',
        '0E11111115120D','1E11111E141211','0F10100E01011E','1F040404040404',
        '1111111111110E','11111111110A04','11111115151B11','11110A040A1111',
        '11110A04040404','1F01020408101F','0E11131519110E','040C040404040E',
        '0E11010204081F','1E01010601011E','02060A121F0202','1F101E0101110E',
        '0608101E11110E','1F010204080808','0E11110E11110E','0E11110F01020C',
        '0000001F000000','00000000000C0C','01010204081010','000C0C000C0C00',
        '0004041F040400','0E08080808080E','0E02020202020E','02040810080402',
        '08040201020408','04040404040004','0E110204040004','0C12140C15120D',
    ),
))


def rgb(hex_color, alpha=1.0):
    value = int(hex_color, 16)
    return ((value >> 16)/255, ((value >> 8) & 255)/255, (value & 255)/255, alpha)


WHITE = rgb('ffffff')
INK = rgb('0d0c19')
AMBER = rgb('ffb85f')
MINT = rgb('63f3ef')
PINK = rgb('ff74bf')
CREAM = rgb('ffe5cf')


def mix(a, b, t):
    return tuple(x + (y-x)*t for x, y in zip(a, b))


class Draw:
    def __init__(self, gl):
        self.gl = gl
        self.glyphs = {}
        for letter in (*ALPHABET,' '):
            index = gl.GenLists(1)
            self.glyphs[letter] = index
            gl.NewList(index,4864)
            gl.Begin(7)
            for row, flags in enumerate(glyph(letter)):
                for col in range(5):
                    if flags & (16 >> col):
                        for x,y in ((col,-row-1),(col+1,-row-1),(col+1,-row),(col,-row)):
                            gl.Vertex3f(x,y,0)
            gl.End()
            gl.Translatef(6,0,0)
            gl.EndList()

    def poly(self, points, color, texture=0, uv=None, colors=None):
        gl = self.gl
        if texture:
            gl.Enable(3553)
            gl.BindTexture(3553, texture)
        gl.Color4f(*color)
        gl.Begin(7 if len(points) == 4 else 9)
        for index, point in enumerate(points):
            if texture:
                gl.TexCoord2f(*(uv or ((0, 0), (1, 0), (1, 1), (0, 1)))[index])
            if colors:
                gl.Color4f(*colors[index])
            gl.Vertex3f(*point)
        gl.End()
        if texture:
            gl.Disable(3553)

    def wall(self, x, y, z, width, height, color, texture=0, repeat=(1, 1)):
        u, v = repeat
        self.poly(((x, y, z), (x+width, y, z), (x+width, y+height, z), (x, y+height, z)),
                  color, texture, ((0, 0), (u, 0), (u, v), (0, v)))

    def floor(self, x, y, z, w, d, color, texture=0, repeat=(1, 1), colors=None):
        u, v = repeat
        self.poly(((x, y, z), (x+w, y, z), (x+w, y, z+d), (x, y, z+d)),
                  color, texture, ((0, 0), (u, 0), (u, v), (0, v)), colors)

    def box(self, x, y, z, w, h, d, color):
        hi = mix(color, WHITE, .09)
        dark = mix(color, INK, .31)
        self.wall(x, y, z+d, w, h, color)
        self.wall(x, y, z, w, h, dark)
        self.floor(x, y+h, z, w, d, hi)
        self.floor(x, y, z, w, d, dark)
        for p, shade in ((x, dark), (x+w, mix(color, INK, .14))):
            self.poly(((p,y,z), (p,y,z+d), (p,y+h,z+d), (p,y+h,z)), shade)

    def cylinder(self, x, y, z, radius, height, color, sides=18, top_radius=None):
        r2 = radius if top_radius is None else top_radius
        ring = [(math.cos(i*math.tau/sides), math.sin(i*math.tau/sides)) for i in range(sides)]
        shades = [mix(color, INK, .23+.17*a-.08*b) for a,b in ring]
        for i,(a,b) in enumerate(ring):
            j = (i+1)%sides
            c,d = ring[j]
            self.poly(((x+a*radius,y,z+b*radius),(x+c*radius,y,z+d*radius),
                       (x+c*r2,y+height,z+d*r2),(x+a*r2,y+height,z+b*r2)),color,
                      colors=(shades[i],shades[j],shades[j],shades[i]))
        self.poly(tuple((x+a*r2,y+height,z+b*r2) for a,b in ring), mix(color, WHITE, .12))

    def rounded_box(self, x, y, z, w, h, depth, color, radius=.04):
        corner = min(radius,w/3,depth/3,h/2)
        bevel = corner*.48
        contour = []
        for cx,cz,start in ((w-corner,corner,-90),(w-corner,depth-corner,0),
                            (corner,depth-corner,90),(corner,corner,180)):
            for step in range(5):
                angle = math.radians(start+step*22.5)
                contour.append((cx,cz,math.cos(angle),math.sin(angle)))
        previous = None
        for elevation,inset,light in ((0,bevel,-.10),(bevel*.28,bevel*.30,-.05),
                                      (bevel,0,0),(h-bevel,0,0),
                                      (h-bevel*.28,bevel*.30,.08),(h,bevel,.12)):
            ring = [(x+cx+(corner-inset)*nx,y+elevation,z+cz+(corner-inset)*nz)
                    for cx,cz,nx,nz in contour]
            shades = [mix(mix(color,INK,.17+.095*nx-.07*nz),WHITE,max(0,light))
                      if light>=0 else mix(color,INK,.25+.09*nx-.07*nz)
                      for cx,cz,nx,nz in contour]
            if previous:
                lower,shadow = previous
                for i in range(len(ring)):
                    j = (i+1)%len(ring)
                    self.poly((lower[i],lower[j],ring[j],ring[i]),color,
                              colors=(shadow[i],shadow[j],shades[j],shades[i]))
            previous = ring,shades
        self.poly(ring,mix(color,WHITE,.075))

    def lathe(self, rings, color, sides=24):
        """Draw a smooth-shaded mesh from rings of y, x/z radii, and z center."""
        vertices = []
        shades = []
        for level,(y,rx,rz,center_z) in enumerate(rings):
            row, row_colors = [], []
            for i in range(sides):
                a = i*math.tau/sides
                x,z = math.sin(a),math.cos(a)
                row.append((x*rx,y,center_z+rz*z))
                key = max(0,.32*z-.36*x)
                rim = max(0,.32*x-.17*z)
                lit = mix(mix(color,INK,.26-key*.45),WHITE,.06*level/(len(rings)-1)+key*.13)
                row_colors.append(mix(lit,rgb('799bae'),rim*.29))
            vertices.append(row)
            shades.append(row_colors)
        for row in range(len(rings)-1):
            for i in range(sides):
                j = (i+1)%sides
                self.poly((vertices[row][i],vertices[row][j],vertices[row+1][j],vertices[row+1][i]),
                          color,colors=(shades[row][i],shades[row][j],shades[row+1][j],shades[row+1][i]))
        self.poly(tuple(vertices[-1]),mix(color,WHITE,.12))

    def ellipsoid(self, x, y, z, rx, ry, rz, color, sides=16):
        self.gl.PushMatrix()
        self.gl.Translatef(x,y,z)
        angles = [i*math.pi/9-math.pi/2 for i in range(10)]
        rings = [(ry*math.sin(a),rx*math.cos(a),rz*math.cos(a),0) for a in angles]
        self.lathe(rings,color,sides)
        self.gl.PopMatrix()

    def rect(self, x, y, w, h, color, texture=0):
        self.wall(x, -y-h, 0, w, h, color, texture)

    def circle(self, x, y, radius, color, sides=24):
        points = tuple((x+radius*math.cos(i*math.tau/sides), -y+radius*math.sin(i*math.tau/sides), 0)
                       for i in range(sides))
        self.poly(points, color)

    def words(self, value, x, y, unit, color, *, scale_x=1.0, align='left', shadow=None):
        text_width = (len(value)*6-1)*unit*scale_x
        x -= text_width*(.5 if align == 'center' else (1 if align == 'right' else 0))
        if shadow:
            self.words(value, x+unit*.45, y+unit*.55, unit, shadow, scale_x=scale_x)
        gl = self.gl
        gl.Color4f(*color)
        gl.PushMatrix()
        gl.Translatef(x,-y,0)
        gl.Scalef(unit*scale_x,unit,1)
        for letter in value:
            gl.CallList(self.glyphs.get(letter,self.glyphs[' ']))
        gl.PopMatrix()

    def sign(self, text, x, y, z, unit, color, *, align='left', scale_x=1, shadow=None):
        self.gl.PushMatrix()
        self.gl.Translatef(x, y, z)
        if shadow:
            self.gl.DepthMask(False)
        self.words(text, 0, 0, unit, color, align=align, scale_x=scale_x, shadow=shadow)
        if shadow:
            self.gl.DepthMask(True)
        self.gl.PopMatrix()


@lru_cache(maxsize=None)
def glyph(letter):
    return bytes.fromhex(ALPHABET.get(letter, '00000000000000'))


def carpet_texture(gl):
    rng = random.Random(310)
    size = 256
    pixels = bytearray()
    accents = ((43, 25, 61), (62, 31, 62), (26, 41, 60), (61, 44, 62))
    marks = [(rng.randrange(size), rng.randrange(size), rng.randrange(4), rng.randrange(7, 23))
             for _ in range(50)]
    for y in range(size):
        for x in range(size):
            n = rng.randrange(13) + (2 if (x+y)%3 else 0)
            if x%64 in (0, 1) or y%64 in (0, 1):
                n -= 5
            red, green, blue = 28+n, 19+n, 38+n
            pixels.extend((red, green, blue, 255))
    for x, y, palette, length in marks:
        for step in range(length):
            for trace in range(2):
                xx = x+step+trace
                yy = y+(step//2 if palette%2 else -step//2)+trace*3
                index = ((yy%size)*size+xx%size)*4
                pixels[index:index+3] = bytes(accents[palette])
    return gl.texture(size, size, bytes(pixels), repeat=True)


def brick_texture(gl):
    rng = random.Random(41)
    pixels = bytearray()
    for y in range(128):
        for x in range(256):
            row = y//32
            edge = min(y%32, (x+64*(row%2))%128)
            delta = rng.randrange(-4, 5)
            color = (22, 19, 31) if edge < 2 else (48+row*2, 37+row, 54+row*2)
            pixels.extend((*[c+delta for c in color], 255))
    return gl.texture(256, 128, bytes(pixels), repeat=True)


def glow_texture(gl):
    size = 96
    pixels = bytearray()
    for y in range(size):
        for x in range(size):
            distance = math.hypot((x+.5)*2/size-1,(y+.5)*2/size-1)
            opacity = max(0, 1-distance)**2.25
            pixels.extend((255, 255, 255, round(255*opacity)))
    return gl.texture(size, size, bytes(pixels))


def wood_grain_texture(gl):
    width,height = 192,128
    rng = random.Random(607)
    pixels = bytearray()
    for y in range(height):
        plank = y//16
        for x in range(width):
            warp = (
                1.7*math.sin(math.tau*x/width+plank*.65)
                + .44*math.sin(3*math.tau*x/width+y*.29)
            )
            grain = 4*math.sin((y+warp)*2.5)+7*math.sin((y+warp)*.63)
            shade = round(219+grain+rng.uniform(-4,4)-(plank%4)*3)
            if y%16==0:
                shade -= 22
            pixels.extend((shade,min(255,shade+2),min(255,shade+4),255))
    return gl.texture(width,height,bytes(pixels),repeat=True)


def crt_glass_texture(gl):
    width,height = 128,192
    pixels = bytearray()
    for y in range(height):
        for x in range(width):
            vx,vy = 2*x/(width-1)-1,2*y/(height-1)-1
            vignette = max(0,vx*vx+vy*vy-.63)*36
            reflection = max(0,1-abs(vx+vy*.82+.18)*4.6)*max(0,.20+vy)*33
            if reflection > vignette+3:
                pixels.extend((163,189,221,round(reflection)))
            else:
                pixels.extend((3,5,13,min(104,round(vignette)+(22 if y%3==0 else 0))))
    return gl.texture(width,height,bytes(pixels))


@dataclass(frozen=True)
class Cabinet:
    title: str
    genre: str
    number: str
    x: float
    z: float
    yaw: float
    color: tuple
    module: str
    preview: str

    def screen_frame(self, gl):
        gl.Translatef(-.64,1.797,.330)
        gl.Rotatef(-27.85,1,0,0)

    def world(self, x, y, z):
        angle = math.radians(self.yaw)
        return (self.x+x*math.cos(angle)+z*math.sin(angle), y,
                self.z-x*math.sin(angle)+z*math.cos(angle))


CABINETS = (
    Cabinet('AI PAC-MAN', 'MAZE / CHASE', '01', -3.45, -6.8, 24, AMBER, 'AIpacman', 'pacman'),
    Cabinet('TRON', 'LIGHTCYCLE / DUEL', '02', 3.45, -6.8, -24, MINT, 'lightcycle', 'tron'),
)


@dataclass(frozen=True)
class TrafficCar:
    model: int
    lane: float
    direction: int
    speed: float
    offset: float

    def x(self, elapsed):
        return (self.offset+self.speed*elapsed)%84*self.direction-42*self.direction


TRAFFIC = (
    TrafficCar(0,7.12,1,7.1,1), TrafficCar(2,7.12,1,7.1,24),
    TrafficCar(1,7.12,1,7.1,48), TrafficCar(3,7.12,1,7.1,68),
    TrafficCar(2,10.20,-1,6.1,12), TrafficCar(3,10.20,-1,6.1,34),
    TrafficCar(0,10.20,-1,6.1,63), TrafficCar(1,10.20,-1,6.1,78),
)


class Street:
    def __init__(self, draw, glow):
        self.d = draw
        self.gl = draw.gl
        self.glow = glow
        self.geometry = self.gl.GenLists(6)
        self.gl.NewList(self.geometry,4864)
        self.build()
        self.gl.EndList()
        self.gl.NewList(self.geometry+1,4864)
        self.light_pools()
        self.gl.EndList()
        for index, (color, tall) in enumerate((
            ('b55d67',False),('536a86',False),('a99070',True),('425e70',False),
        )):
            self.gl.NewList(self.geometry+2+index,4864)
            self.car(rgb(color),tall)
            self.gl.EndList()

    def building(self, x, width, height, facade, sign, accent):
        d = self.d
        d.box(x,0,16.75,width,height,4.4,facade)
        d.box(x-.14,height-.21,16.55,width+.28,.25,4.72,mix(facade,rgb('9a8498'),.22))
        d.box(x,.06,16.67,width,3.22,.07,mix(facade,INK,.3))
        for column in range(math.floor(width/1.75)):
            px = x + .5 + column*1.75
            for row in range(math.floor((height-3.1)/1.26)):
                y = 3.72+row*1.26
                d.box(px-.05,y-.065,16.64,.81,.08,.28,rgb('57526b'))
                d.wall(px,y,16.60,.70,.79,rgb('1c2034'))
                lit = (column*3+row*5+int(x))%7 in (0,1,3)
                window = mix(accent,rgb('171d32'),.52) if lit else rgb('263347')
                d.wall(px+.06,y+.055,16.59,.58,.68,window)
                d.wall(px+.34,y+.05,16.58,.025,.70,rgb('323047'))
                d.wall(px+.065,y+.49,16.58,.56,.02,rgb('323047'))
        d.box(x+.45,.11,16.29,width-.90,2.41,.36,rgb('393a51'))
        d.wall(x+.61,.22,16.27,width-1.22,2.14,rgb('172437'))
        for j in range(1,4):
            px = x+.50+(width-1.0)*j/4
            d.box(px,.17,16.19,.065,2.24,.07,rgb('4b455d'))
        for j in range(4):
            ww = (width-1.35)/4
            px = x+.67+(width-1.0)*j/4
            color = mix(accent,rgb('26314a'),.63 if j != 1 else .46)
            d.wall(px,.58,16.26,ww-.10,1.53,color)
            d.wall(px,.63,16.25,ww-.10,.025,mix(color,WHITE,.17))
        d.box(x+.28,2.53,16.08,width-.56,.51,.55,rgb('2b253e'))
        d.wall(x+.36,2.55,16.07,width-.72,.026,accent)
        self.gl.PushMatrix()
        self.gl.Translatef(x+width/2,2.93,16.065)
        self.gl.Rotatef(180,0,1,0)
        d.sign(sign,0,0,0,.035,accent,align='center')
        self.gl.PopMatrix()

    def lamp(self,x,z):
        d = self.d
        d.cylinder(x,.013,z,.16,.18,rgb('374251'),12)
        d.cylinder(x,.18,z,.047,3.95,rgb('465164'),10)
        d.box(x-.044,3.99,z-.67,.084,.08,.69,rgb('465164'))
        d.box(x-.24,3.94,z-.72,.49,.10,.34,rgb('292b41'))
        d.floor(x-.19,3.932,z-.69,.38,.25,rgb('fce3ae'))

    def build(self):
        d = self.d
        d.wall(-53,0,35,106,34,rgb('1e2748'))
        d.wall(-53,7.4,34.9,106,8.30,rgb('283454'))
        d.floor(-48,-.13,5.25,96,7.36,rgb('1e2133'))
        d.floor(-48,-.11,5.90,96,.045,rgb('554957'))
        d.floor(-48,-.11,11.89,96,.045,rgb('544f63'))
        for x in range(-47,49,4):
            d.floor(x,-.116,8.67,2.05,.08,rgb('80736e'))
            d.floor(x+.18,-.115,8.82,1.65,.034,rgb('534b5e'))
        for x,z,width in [(-48,2,3.25),(-48,12.60,4.12)]:
            d.floor(x,0,z,96,width,rgb('3b3b50'))
            for seam in range(-48,49,2):
                d.floor(seam,.006,z,.019,width,rgb('262c3e'))
            d.floor(x,.007,z+.22,96,.025,rgb('505069'))
        d.box(-48,-.13,5.19,96,.13,.080,rgb('5b5361'))
        d.box(-48,-.13,12.56,96,.13,.075,rgb('5b5361'))
        for x in [-10.4,11.0]:
            for z in range(8):
                d.floor(x,-.113,5.43+z*.91,2.45,.41,rgb('676378'))
            d.floor(x,-.110,5.39,2.45,.044,rgb('a08a8c'))
        rng = random.Random(451)
        for index in range(210):
            x,z = rng.uniform(-46,46),rng.uniform(5.38,12.45)
            width = rng.uniform(.035,.51)
            d.floor(x,-.121,z,width,rng.uniform(.014,.070),
                    mix(rgb('232638'),rgb('62627f'),rng.random()*.47))
        for index in range(17):
            x = -49.0+index*6.2
            h = rng.uniform(4.4,13.4)
            d.box(x,0,25+rng.random()*4,5.6,h,2,rgb(('252943','2a2b48','32314d')[index%3]))
            for floor in range(3,math.floor(h),2):
                for slot in range(3):
                    if rng.random()<.27:
                        d.wall(x+.6+slot*1.51,floor,24.96,.21,.37,rgb('8e777e'))
        for x, width, height, wall, sign, light in (
            (-34,8,7.0,'454156','NORTH','b395b4'),
            (-26,8.15,8.9,'544452','RECORDS','e089ab'),
            (-17.85,6.7,6.8,'3a4b59','COFFEE','d0a096'),
            (-11.15,7.55,8.5,'484255','NIGHT MARKET','e89791'),
            (-3.6,7.2,7.9,'42475f','LAUNDROMAT','89d0d9'),
            (3.6,8.1,8.9,'554354','HOTEL','e4a590'),
            (11.7,7.05,6.6,'404b60','DELI','a6a5e1'),
            (18.75,8,9,'493c51','STUDIO','d28bbc'),
            (26.75,8,7.2,'415164','METRO','84c8cb'),
        ):
            self.building(x,width,height,rgb(wall),sign,rgb(light))
        for x in (-31,-17,-7.1,7.4,17.5,31):
            self.lamp(x,13.22)
        for x in (-17.5,17.5):
            self.lamp(x,4.30)
        for x in (-6.9,6.5):
            d.cylinder(x,.012,4.50,.145,.52,rgb('65516b'),12)
            d.cylinder(x,.51,4.50,.148,.066,rgb('805d74'),12,.09)
            d.box(x-.18,.37,4.459,.36,.116,.086,rgb('8e6275'))
        # Bus shelter, bench, and timetable across from the store.
        for x in (10.17,13.66):
            d.box(x,.03,13.98,.073,2.35,.98,rgb('394458'))
            d.box(x,.03,13.54,.073,2.35,.071,rgb('53556c'))
        d.box(10.02,2.37,13.39,3.94,.13,1.69,rgb('4d4c68'))
        d.box(10.32,.44,14.33,3.16,.078,.45,rgb('686078'))
        d.wall(12.81,.62,14.83,.61,1.48,rgb('a99bb4'))
        d.cylinder(9.53,0,13.40,.035,2.29,rgb('4e536c'),10)
        d.box(9.37,1.93,13.36,.32,.30,.07,rgb('72a0bb'))

    def light_pools(self):
        d = self.d
        for x in (-31,-17,-7.1,7.4,17.5,31):
            d.floor(x-2.7,.013,12.65,5.4,3.86,rgb('ffd39a',.36),self.glow)
            d.floor(x-1.27,-.105,9.56,2.54,2.93,rgb('ffc18c',.17),self.glow)
        for x,color in [(-7.4,rgb('d59092',.27)),(0,rgb('79dbee',.44)),(7.5,rgb('ffba86',.29))]:
            d.floor(x-3.19,.012,13.46,6.38,3.26,color,self.glow)
            d.wall(x-3,2.04,16.015,6,2.2,color,self.glow)
        d.floor(-5.2,.011,2.0,10.4,3.25,rgb('e480bb',.23),self.glow)

    def car(self, paint, tall):
        d,g = self.d,self.gl
        roof = 1.24 if tall else 1.03
        body = .57 if tall else .47
        d.box(-1.96,.23,-.75,3.95,body,.1+1.40,mix(paint,INK,.20))
        d.box(-2.005,.23,-.68,4.045,.11,1.36,rgb('282638'))
        d.floor(-1.92,.23+body,-.68,3.84,1.36,paint)
        side_glass = rgb('35435f')
        for side in (-1,1):
            z = side*.59
            d.poly(((-1.30,.23+body,z),(1.09,.23+body,z),(.65,roof,z*.79),(-.90,roof,z*.79)),side_glass)
            d.poly(((-.15,.23+body,z*1.007),(-.087,.23+body,z*1.007),
                    (-.12,roof,z*.795),(-.18,roof,z*.795)),mix(paint,INK,.17))
        d.poly(((1.09,.23+body,-.59),(1.09,.23+body,.59),(.65,roof,.466),(.65,roof,-.466)),rgb('667088'))
        d.poly(((-1.30,.23+body,-.59),(-1.30,.23+body,.59),(-.90,roof,.466),(-.90,roof,-.466)),rgb('4e556c'))
        d.floor(-.90,roof,-.47,1.55,.94,paint)
        for ax in (-1.29,1.23):
            for side in (-1,1):
                g.PushMatrix()
                g.Translatef(ax,.275,side*.73)
                g.Rotatef(90*side,1,0,0)
                d.cylinder(0,-.062,0,.276,.13,rgb('161624'),14)
                d.cylinder(0,.070,0,.133,.018,rgb('68687a'),12)
                g.PopMatrix()
        for z in (-.61,.35):
            d.box(1.982,.502,z,.051,.105,.26,rgb('ffedbe'))
            d.box(-2.019,.507,z,.061,.086,.26,rgb('ff646d'))

    def draw_opaque(self,elapsed):
        g = self.gl
        g.CallList(self.geometry)
        for car in TRAFFIC:
            g.PushMatrix()
            g.Translatef(car.x(elapsed),-.11,car.lane)
            if car.direction < 0:
                g.Rotatef(180,0,1,0)
            g.CallList(self.geometry+2+car.model)
            g.PopMatrix()

    def draw_lights(self,elapsed):
        d,g = self.d,self.gl
        g.CallList(self.geometry+1)
        for car in TRAFFIC:
            x = car.x(elapsed)
            front = x+car.direction*3.33
            tail = x-car.direction*2.20
            d.floor(front-2.45,-.100,car.lane-1.39,4.90,2.78,rgb('ffe0a7',.43),self.glow)
            d.floor(tail-.90,-.098,car.lane-.65,1.8,1.3,rgb('ff4260',.37),self.glow)


class ArcadeRoom:
    def __init__(self, draw):
        self.d = draw
        self.gl = draw.gl
        self.carpet = carpet_texture(self.gl)
        self.brick = brick_texture(self.gl)
        self.glow = glow_texture(self.gl)
        self.crt = crt_glass_texture(self.gl)
        self.wood = wood_grain_texture(self.gl)
        self.solids = []
        self.static = self.gl.GenLists(4)
        self.gl.NewList(self.static, 4864)
        self.build()
        self.gl.EndList()
        self.gl.NewList(self.static+1, 4864)
        self.lighting()
        self.gl.EndList()
        self.gl.NewList(self.static+2,4864)
        self.storefront_glass()
        self.gl.EndList()
        self.gl.NewList(self.static+3,4864)
        self.contact_shadows()
        self.gl.EndList()

    def obstacle(self, x, z, w, depth):
        self.solids.append((x,z,x+w,z+depth))

    def cabinet(self, c):
        d,g = self.d,self.gl
        accent = c.color
        casing = mix(rgb('211f2d'),accent,.15)
        edge = mix(rgb('352938'),accent,.60)
        dark = rgb('12131c')
        g.PushMatrix()
        g.Translatef(c.x,0,c.z)
        g.Rotatef(c.yaw,0,1,0)
        profile = ((.61,.06),(.61,.88),(.79,1.11),(.79,1.21),(.58,1.30),
                   (.30,1.83),(.47,1.96),(.47,2.29))
        back,half = -.64,.76
        for i,((z,y),(z1,y1)) in enumerate(zip(profile,profile[1:])):
            shade = mix(casing,WHITE,.08) if i in (1,3,5) else dark
            d.poly(((-half,y,z),(half,y,z),(half,y1,z1),(-half,y1,z1)),shade)
            for side in (-1,1):
                x = side*half
                d.poly(((x,y,back),(x,y,z),(x,y1,z1),(x,y1,back)),casing)
                lip = x+side*.006
                d.poly(((lip,y,z-.033),(lip,y,z+.006),(lip,y1,z1+.006),
                        (lip,y1,z1-.033)),edge)
                d.poly(((lip,y,z-.038),(lip,y,z-.031),(lip,y1,z1-.031),
                        (lip,y1,z1-.038)),mix(edge,WHITE,.24))
        d.floor(-half,2.29,back,2*half,1.11,casing)
        d.wall(-half,.06,back,2*half,2.23,dark)
        d.rounded_box(-.80,.015,-.69,1.60,.14,1.35,rgb('171520'),.046)
        d.box(-.727,1.976,.464,1.454,.283,.030,rgb('242330'))
        d.poly(((-.693,2.00,.497),(.693,2.00,.497),(.693,2.232,.497),(-.693,2.232,.497)),
               dark,colors=(mix(dark,accent,.18),mix(dark,accent,.12),
                            mix(dark,accent,.48),mix(dark,accent,.30)))
        d.wall(-.680,2.227,.500,1.36,.009,accent)
        d.wall(-.680,2.001,.500,1.36,.008,mix(accent,WHITE,.30))
        d.sign(c.title,0,2.176,.509,.017,CREAM,align='center',shadow=edge)
        d.sign('AFTER HOURS  /  '+c.number,0,2.037,.510,.0046,accent,align='center')
        # The speaker grille sits in the fascia above the recessed CRT.
        for side in (-1,1):
            for i in range(6):
                x = side*.525-.060+i*.019
                d.poly(((x,1.860,.346),(x+.010,1.860,.346),(x+.010,1.925,.434),(x,1.925,.434)),dark)
        g.PushMatrix()
        c.screen_frame(g)
        d.rect(-.055,-.036,1.39,.036,rgb('393849'))
        d.rect(-.055,.544,1.39,.027,rgb('363344'))
        d.rect(-.054,0,.054,.544,rgb('292836'))
        d.rect(1.28,0,.054,.544,rgb('32313f'))
        d.rect(.60,.551,.084,.006,edge)
        g.PopMatrix()
        # Brushed steel coin door, return chute and air vents.
        d.box(-.48,.225,.609,.96,.53,.011,rgb('272631'))
        d.box(-.332,.31,.620,.664,.376,.012,rgb('4d4b54'))
        d.wall(-.306,.335,.633,.612,.32,rgb('302f3d'))
        for x in (-.184,.049):
            d.box(x,.483,.634,.135,.112,.014,rgb('696470'))
            d.wall(x+.015,.552,.650,.101,.022,accent)
            d.wall(x+.023,.561,.653,.085,.006,dark)
            d.wall(x+.032,.503,.651,.070,.023,rgb('1a1927'))
        d.sign('25C',0,.456,.636,.010,mix(WHITE,accent,.25),align='center')
        for x in (-.311,.297):
            for y in (.328,.653):
                d.wall(x,y,.638,.015,.012,rgb('aaa092'))
        for i in range(12):
            d.wall(-.534+i*.092,.178,.613,.052,.012,rgb('373343'))
        # Hardware and artwork on the sloping control deck.
        g.PushMatrix()
        g.Translatef(0,1.304,.579)
        g.Rotatef(23,1,0,0)
        d.floor(-.68,.004,0,1.36,.226,mix(rgb('211e2a'),accent,.21))
        d.floor(-.66,.006,.199,1.32,.006,edge)
        d.floor(-.62,.007,.025,.52,.150,mix(casing,dark,.62))
        d.floor(.14,.007,.025,.49,.150,mix(casing,dark,.62))
        d.cylinder(-.423,.010,.125,.088,.013,rgb('4b4956'),24)
        d.cylinder(-.423,.023,.125,.063,.012,dark,24)
        d.cylinder(-.423,.035,.125,.023,.090,rgb('908d9a'),16)
        d.ellipsoid(-.423,.137,.125,.065,.058,.065,accent,20)
        for x,z,tint in ((.242,.143,accent),(.410,.105,mix(accent,CREAM,.39)),(.555,.075,accent)):
            d.cylinder(x,.009,z,.059,.011,rgb('535464'),20)
            d.cylinder(x,.02,z,.044,.017,tint,20,.037)
        for x in (-.20,-.10):
            d.cylinder(x,.008,.045,.021,.010,rgb('827984'),14)
            d.cylinder(x,.017,.045,.014,.009,CREAM,14)
        g.PopMatrix()
        self.cabinet_livery(c, casing)
        g.PopMatrix()
        self.obstacle(c.x-1,c.z-1.05,2,2.01)

    def cabinet_livery(self,c,casing):
        d,g = self.d,self.gl
        for side in (-1,1):
            g.PushMatrix()
            g.Translatef(side*.770,0,.36 if side>0 else -.62)
            g.Rotatef(90*side,0,1,0)
            accent = c.color
            field = mix(casing,INK,.37)
            d.wall(.04,.32,0,.94,1.35,field)
            d.wall(.04,.32,.001,.94,.012,mix(accent,field,.45))
            d.wall(.04,1.659,.001,.94,.012,mix(accent,field,.60))
            if c.number=='01':
                routes = (
                    ((.12,.52),(.83,.52),(.83,1.34),(.68,1.34),(.68,1.06),(.43,1.06)),
                    ((.20,.67),(.59,.67),(.59,.91),(.24,.91),(.24,1.28),(.47,1.28)),
                    ((.35,.79),(.74,.79),(.74,.92)),
                )
                for path in routes:
                    for (x,y),(xx,yy) in zip(path,path[1:]):
                        d.wall(min(x,xx)-.012,min(y,yy)-.012,.003,abs(x-xx)+.024,abs(y-yy)+.024,
                               mix(accent,casing,.30))
                for i in range(5):
                    d.wall(.30+i*.083,1.47,.004,.031,.029,CREAM)
            else:
                for i in range(7):
                    x,y = .08+i*.055,.48+i*.087
                    d.poly(((x,y,.003),(x+.53,y+.32,.003),(x+.53,y+.344,.003),(x,y+.024,.003)),
                           mix(accent,field,.27+i*.057))
                for i in range(4):
                    d.wall(.48+i*.092,1.44,.004,.061,.013,CREAM)
            d.sign(c.number,.51,.449,.005,.012,CREAM,align='center')
            g.PopMatrix()

    def panel(self, x, z, c):
        d = self.d
        trim = mix(rgb('201e32'),c.color,.39)
        d.box(x-1.40,0,z-.13,2.80,3.17,.13,rgb('221a2d'))
        d.wall(x-1.27,.14,z+.006,2.54,2.91,rgb('282035'))
        for j in range(11):
            d.wall(x-1.15+j*.23,.17,z+.009,.018,2.58,rgb('1d192b'))
        for side in [-1,1]:
            xx = x+side*1.36
            d.wall(xx-.014,.20,z+.015,.028,2.78,trim)
            d.wall(xx-.006,2.15,z+.018,.012,.81,c.color)
        d.wall(x-1.22,2.46,z+.018,2.44,.47,rgb('14121d'))
        d.sign(c.number,x-.98,2.80,z+.023,.032,c.color)
        d.sign(c.genre,x-.48,2.76,z+.023,.010,CREAM)
        d.wall(x-.48,2.61,z+.023,1.36,.008,trim)
        self.obstacle(x-1.4,z-.20,2.8,.23)

    def booth(self, x, z):
        d = self.d
        d.rounded_box(x,.11,z,2.17,.37,.87,rgb('4e293f'),.060)
        d.rounded_box(x,.44,z,2.17,.75,.28,rgb('573047'),.055)
        for section in range(3):
            xx = x+.068+section*.682
            d.rounded_box(xx,.445,z+.235,.659,.140,.644,rgb('87455f'),.052)
            d.rounded_box(xx,.582,z+.123,.659,.526,.182,rgb('773b56'),.047)
            # Padded vinyl bows between the sewn perimeter and the two tuft anchors.
            def upholstery(u,v):
                crown = math.sin(math.pi*u)*math.sin(math.pi*v)
                dents = sum(math.exp(-((u-center)/.11)**2-((v-.52)/.16)**2)
                            for center in (.364,.64))
                bulge = crown*(1-.87*dents)
                return ((xx+.038+.583*u,.608+.469*v,z+.306+.034*bulge),
                        mix(rgb('773b56'),CREAM,.025+.07*bulge))
            grid = [[upholstery(i/16,j/10) for i in range(17)] for j in range(11)]
            for j in range(10):
                for i in range(16):
                    quad = (grid[j][i],grid[j][i+1],grid[j+1][i+1],grid[j+1][i])
                    d.poly(tuple(q[0] for q in quad),CREAM,colors=tuple(q[1] for q in quad))
            for button in range(2):
                d.ellipsoid(xx+.24+button*.182,.854,z+.314,.019,.015,.013,rgb('542e48'),12)
        d.wall(x+.10,.403,z+.874,1.965,.016,rgb('9a6372'))
        for xx in (x+.15,x+1.94):
            d.box(xx,0,z+.09,.095,.128,.67,rgb('322734'))
        center = x+1.08
        table_z = z+1.49
        d.cylinder(center,.004,table_z,.27,.058,rgb('312a3b'),24)
        d.cylinder(center,.059,table_z,.078,.67,rgb('50424b'),22)
        d.cylinder(center,.706,table_z,.469,.052,rgb('5b3c40'),32)
        d.cylinder(center,.755,table_z,.489,.030,rgb('ab746d'),32,.468)
        self.drink(center+.09,.789,table_z+.16,rgb('aa5265'))
        self.drink(center-.17,.789,table_z-.04,rgb('599090'))
        d.box(center+.16,.79,table_z-.23,.155,.018,.112,rgb('b99483'))
        self.obstacle(x,z,2.17,.90)
        self.obstacle(x+.6,z+1.0,.96,.96)

    def drink(self, x, y, z, body):
        d = self.d
        d.cylinder(x,y,z,.043,.146,body,18,.065)
        d.cylinder(x,y+.039,z,.049,.041,mix(body,CREAM,.52),18,.056)
        d.cylinder(x,y+.146,z,.069,.012,rgb('dac6be'),18,.062)
        d.cylinder(x+.017,y+.156,z-.016,.006,.091,rgb('bfc6c6'),10)

    def plant(self, x, z):
        d = self.d
        d.cylinder(x,.006,z,.217,.463,rgb('534754'),26,.303)
        d.cylinder(x,.427,z,.306,.054,rgb('9b6c70'),24,.311)
        d.cylinder(x,.470,z,.273,.009,rgb('302b32'),26)
        for index in range(13):
            angle = index*2.40
            dx,dz = math.cos(angle),math.sin(angle)
            width = .093+.014*(index%3)
            radius = .23+(index%4)*.074
            height = .86+(index%5)*.121
            base = (x+dx*.039,.478,z+dz*.039)
            joint = (x+dx*radius*.47,height-.25,z+dz*radius*.47)
            mid = (x+dx*radius*.82,height-.064,z+dz*radius*.82)
            tip = (x+dx*radius,height-.084,z+dz*radius)
            d.poly(((base[0]-.007,base[1],base[2]),(base[0]+.007,base[1],base[2]),
                    (joint[0]+.009,joint[1],joint[2]),(joint[0]-.009,joint[1],joint[2])),
                   rgb('516753'))
            light = mix(rgb('376d60'),rgb('6e8c67'),(index%6)*.13)
            left = (mid[0]+dz*width,mid[1]-.062,mid[2]-dx*width)
            right = (mid[0]-dz*width,mid[1]-.064,mid[2]+dx*width)
            d.poly((joint,left,mid),mix(light,INK,.25))
            d.poly((joint,mid,right),light)
            d.poly((mid,left,tip),mix(light,INK,.12))
            d.poly((mid,tip,right),mix(light,CREAM,.15))
        self.obstacle(x-.31,z-.31,.62,.62)

    def concessions(self):
        d = self.d
        # Keep the center of the counter open for a person seated on either side.
        for x,width in ((3.60,1.02),(6.32,1.62)):
            d.rounded_box(x,0,-19.4,width,1.04,.79,rgb('493143'),.06)
            d.wall(x+.05,.115,-18.600,width-.10,.038,rgb('79576b'))
            d.wall(x+.05,.864,-18.599,width-.10,.028,rgb('c08a92'))
            for j in range(int(width/.245)):
                d.box(x+.12+j*.245,.20,-18.608,.039,.66,.022,rgb('5c3e54'))
        d.box(4.61,.971,-18.655,1.72,.074,.038,rgb('60465b'))
        d.rounded_box(3.56,1.00,-19.47,4.41,.135,.95,rgb('86616b'),.055)
        d.floor(3.615,1.137,-19.415,4.30,.84,rgb('9d7d7e'),self.wood,(1.3,.76))
        self.obstacle(3.55,-19.51,4.44,1)
        d.box(3.72,0,-21.4,4.11,2.28,.38,rgb('292239'))
        for y in (.52,1.12,1.65,2.12):
            d.rounded_box(3.72,y,-21.11,4.13,.058,.31,rgb('644655'),.022)
            d.wall(3.84,y+.016,-20.795,3.90,.013,rgb('8c696f'))
        for row in range(2):
            for i in range(14):
                tint = ('b26168','d09467','897588','56867d')[i%4]
                x = 3.92+i*.269
                y = 1.18+row*.53
                d.cylinder(x,y,-20.96,.061,.171,rgb(tint),18)
                d.cylinder(x,y+.056,-20.96,.062,.061,mix(rgb(tint),CREAM,.43),18)
                d.cylinder(x,y+.162,-20.96,.061,.009,rgb(tint),24,.054)
                d.cylinder(x,y+.171,-20.96,.056,.005,rgb('bab8b6'),24)
                d.ellipsoid(x,y+.176,-20.952,.011,.002,.017,rgb('74727a'),10)
                d.cylinder(x,y,-20.96,.056,.006,rgb('aba6a3'),24)
                d.sign(('COLA','FIZZ','SODA','LIME')[i%4],x,y+.100,-20.897,.0026,
                       rgb('f5dec5'),align='center')
        d.sign('SNACK BAR',5.78,2.98,-20.99,.053,MINT,align='center',shadow=INK)
        d.sign('SODA  /  POPCORN',5.78,2.44,-20.99,.014,CREAM,align='center')
        self.obstacle(3.72,-21.4,4.11,.60)
        self.popcorn(7.32,-19.08)
        self.drink(4.12,1.137,-18.96,rgb('9b596e'))
        self.plant(8.8,-19.8)
        for x in (4.26,7.23):
            d.cylinder(x,.005,-17.59,.31,.046,rgb('383344'),26)
            d.cylinder(x,.046,-17.59,.063,.58,rgb('81707b'),22)
            d.cylinder(x,.61,-17.59,.36,.042,rgb('554352'),30)
            d.cylinder(x,.652,-17.59,.353,.074,rgb('935771'),30,.322)
            self.obstacle(x-.32,-17.91,.64,.64)

    def popcorn(self,x,z):
        d = self.d
        steel = rgb('987477')
        red = rgb('9e465a')
        d.rounded_box(x-.323,1.141,z-.235,.646,.150,.47,red,.040)
        d.box(x-.28,1.29,z-.192,.56,.02,.385,rgb('654556'))
        d.wall(x-.283,1.309,z-.177,.566,.46,rgb('503948'))
        for dx in (-.281,.253):
            for dz in (-.172,.181):
                d.box(x+dx,1.289,z+dz,.027,.508,.026,steel)
        d.rounded_box(x-.327,1.754,z-.23,.654,.127,.467,red,.034)
        d.wall(x-.236,1.786,z+.241,.473,.054,rgb('3b2735'))
        d.sign('POPCORN',x,1.829,z+.243,.0062,CREAM,align='center')
        d.cylinder(x,1.555,z-.018,.114,.076,rgb('a3887b'),18)
        d.cylinder(x,1.633,z-.018,.122,.013,steel,18)
        rng = random.Random(403)
        for i in range(32):
            xx = x+rng.uniform(-.247,.247)
            zz = z+rng.uniform(-.135,.163)
            y = 1.318+rng.random()*.035
            d.ellipsoid(xx,y,zz,.022,.020,.018,rgb(('ebc089','c68960','ffda9b')[i%3]),8)

    @staticmethod
    def storefront_panes():
        return ((-8.35,-5.16),(-5.08,-1.83),(-1.29,-.037),(.037,1.29),(1.83,5.08),(5.16,8.35))

    def storefront(self):
        d,gl = self.d,self.gl
        brick = self.brick
        d.wall(-9.7,2.96,2,19.4,1.24,WHITE,brick,(9.7,1))
        for x,w in [(-9.7,1.27),(8.43,1.27),(-1.78,.35),(1.43,.35)]:
            d.wall(x,0,2,w,2.96,WHITE,brick,(max(.3,w/2),2.5))
        for x in (-8.43,1.77):
            d.wall(x,0,2,6.66,.52,WHITE,brick,(3.3,.47))
            d.box(x,.50,1.86,6.66,.071,.19,rgb('66526d'))
        frame = rgb('5e536a')
        for x in [-8.44,-5.16,-1.83,1.76,5.08,8.35]:
            d.box(x,.51,1.86,.081,2.42,.18,frame)
        d.box(-8.43,2.89,1.84,16.86,.10,.23,frame)
        d.box(-1.40,.012,1.81,2.8,.043,.25,rgb('827385'))
        gl.PushMatrix()
        gl.Translatef(0,0,1.839)
        gl.Rotatef(180,0,1,0)
        d.sign('STREET',0,2.784,.010,.018,CREAM,align='center')
        d.sign('AFTER HOURS',4.55,3.50,.010,.027,PINK,align='center',shadow=INK)
        d.sign('OPEN LATE',-4.55,3.50,.010,.024,MINT,align='center',shadow=INK)
        gl.PopMatrix()

    def storefront_glass(self):
        d = self.d
        for index,(left,right) in enumerate(self.storefront_panes()):
            if index in (2,3):
                continue
            y,height = .57,2.31
            width = right-left
            d.wall(left,y,1.91,width,height,rgb('60547f',.13))
            d.wall(left+.015,y+height-.060,1.904,width-.03,.030,rgb('e69ad4',.27))
            d.poly(((left+.20,y+.39,1.903),(left+.35,y+.39,1.903),
                    (left+1.17,y+1.88,1.903),(left+1.02,y+1.88,1.903)),
                   rgb('b68bbd',.080))

    def sliding_doors(self,amount):
        d,g = self.d,self.gl
        for side in (-1,1):
            left = (-1.35 if side<0 else .027)+side*1.24*amount
            for x in (left,left+1.28):
                d.box(x,.057,1.80,.043,2.45,.085,rgb('71647b'))
            for y in (.055,1.06,2.46):
                d.box(left,y,1.80,1.323,.046,.085,rgb('71647b'))
            d.box(left+(1.17 if side<0 else .095),1.10,1.752,.061,.24,.062,rgb('aa9498'))
            g.Enable(3042)
            g.BlendFunc(770,771)
            g.DepthMask(False)
            d.wall(left+.043,.101,1.848,1.237,2.359,rgb('656784',.14))
            d.wall(left+.043,1.008,1.85,1.237,.050,rgb('b58a9f',.26))
            g.DepthMask(True)
            g.Disable(3042)

    def build(self):
        d = self.d
        # Adjacent carpet sections share edges so each floor pixel has one base surface.
        left_aisle_u = 7 * (9.7 - 2) / 19.4
        right_aisle_u = 7 * (9.7 + 2) / 19.4
        for left, right, color, u0, u1 in (
            (-9.7, -2, WHITE, 0, left_aisle_u),
            (-2, 2, rgb('6e6489'), 0, 1.4),
            (2, 9.7, WHITE, right_aisle_u, 7),
        ):
            d.poly(((left,0,-25),(right,0,-25),(right,0,2),(left,0,2)),
                   color,self.carpet,((u0,0),(u1,0),(u1,10),(u0,10)))
        for x in [-2.04,2.02]:
            d.floor(x,.012,-23.7,.021,25.7,rgb('464056'))
        for z in range(-23,2,2):
            for x in [-1.99,1.88]:
                d.floor(x,.013,z,.11,.033,rgb('695068'))
        for z in [-3.2,-9.5,-15.3,-21.4]:
            for x in [-1.88,1.88]:
                d.floor(x-.085,.014,z,.17,.071,rgb('8f6274'))
        for x,w in ((-9.7,8.9),(.80,8.90)):
            d.wall(x,0,-25,w,4.2,WHITE,self.brick,(w*.5,3.5))
            d.wall(x,.01,-24.984,w,.16,rgb('302437'))
        d.wall(-.80,2.46,-25,1.60,1.74,WHITE,self.brick,(.8,1.45))
        for x in [-9.7,9.7]:
            d.poly(((x,0,-25),(x,0,2),(x,4.2,2),(x,4.2,-25)),WHITE,self.brick,
                   ((0,0),(13.5,0),(13.5,3.5),(0,3.5)))
            d.box(x-.02,0,-25,.045,.15,27,rgb('352739'))
            for z in [-23,-18,-13,-8,-3,1.6]:
                d.box(x-.15,0,z,.30,4.2,.33,rgb('30263b'))
        d.floor(-9.7,4.14,-25,19.4,27,rgb('211c2d'))
        for z in range(-24,3,3):
            d.box(-9.7,3.91,z,19.4,.25,.20,rgb('2b2436'))
        for x in [-8,-5,-2,2,5,8]:
            d.box(x,4.03,-25,.07,.11,27,rgb('301f32'))
        for x in [-2.13,2.07]:
            d.box(x,3.79,-24.5,.08,.10,25.7,rgb('12111d'))
            for z in [-24.3,-18.1,-12.0,-5.9,.25]:
                d.floor(x+.007,3.78,z,.067,4.35,mix(PINK,AMBER,.23) if x<0 else MINT)
        for z in [-4,-11.7,-15.5,-20.5,-23]:
            for x in (-.78,.74):
                d.box(x,3.76,z+.07,.042,.35,.045,rgb('443747'))
            d.rounded_box(-.88,3.71,z,1.76,.095,.25,rgb('3e3445'),.029)
            d.floor(-.76,3.704,z+.035,1.52,.18,rgb('e0b9a6'))
            d.floor(-.72,3.702,z+.105,1.44,.052,rgb('ffe1b9'))
        for c in CABINETS:
            self.panel(c.x,-8.09,c)
            self.cabinet(c)
        for x in [-7.0,7.0]:
            d.box(x-.79,0,-9,1.58,.26,2.9,rgb('232135'))
            d.box(x-.79,0,-9,1.58,.028,.040,mix(INK, PINK,.55))
            self.obstacle(x-.79,-9,1.58,2.9)
            self.plant(x,-7.9)
        self.storefront()
        # Lounge and concessions.
        d.box(-8.0,0,-20.15,5.18,3.13,.13,rgb('302339'))
        self.obstacle(-8.0,-20.15,5.18,.14)
        for x in [-7.8,-5.17]:
            self.booth(x,-19.5)
        self.plant(-8.95,-17.0)
        d.wall(-8.0,1.39,-20.01,5.18,1.51,rgb('241b31'))
        d.box(-8.0,1.38,-20.10,5.18,.043,.17,rgb('945675'))
        d.sign('THE LOUNGE',-5.43,2.46,-19.99,.049,AMBER,align='center',shadow=INK)
        d.sign('TAKE A BREATHER',-5.43,1.86,-19.99,.014,rgb('ad7e91'),align='center')
        for i in range(4):
            d.wall(-7.70+i*.12,2.61,-19.98,.048,.029,PINK)
        self.concessions()
        for x, color in [(-9.45,AMBER),(9.45,MINT)]:
            self.gl.PushMatrix()
            self.gl.Translatef(x,0,-12.1)
            self.gl.Rotatef(90 if x<0 else -90,0,1,0)
            d.box(-1.14,1.12,-.04,2.28,1.44,.06,rgb('392438'))
            d.wall(-1.06,1.20,.025,2.12,1.28,rgb('1e1b2e'))
            d.sign('GAME FLOOR',0,2.20,.03,.029,color,align='center')
            d.sign('LOUNGE  /  SNACKS',0,1.74,.03,.014,CREAM,align='center')
            self.gl.PopMatrix()

    def contact_shadows(self):
        d = self.d
        for x,z,w,depth in (
            (-3.45,-6.8,2.9,2.65),(3.45,-6.8,2.9,2.65),
            (TABLE_X,TABLE_Z,5.5,3.4),(CONNECT_X,CONNECT_Z+.83,1.35,1.3),
            (-6.7,-19.0,4.9,2.5),(-4.1,-19.0,4.9,2.5),(5.7,-19.0,5.6,2.8),
            (TABLE_X,TABLE_Z+1.73,1.9,1.42),(TABLE_X,TABLE_Z-1.71,1.9,1.42),
            (TABLE_X-.143,TABLE_Z-1.23,.34,.48),(TABLE_X+.143,TABLE_Z-1.13,.34,.48),
        ):
            d.floor(x-w/2,.018,z-depth/2,w,depth,rgb('070713',.74),self.glow)

    def lighting(self):
        d = self.d
        for x,z,w,depth,color in [
            (-3.45,-6.8,7.6,8.7,rgb('ff8c48',.48)),
            (3.45,-6.8,7.4,8.6,rgb('39f5ff',.48)),
            (-5.9,-18.1,7.6,7.5,rgb('ff5f9b',.44)),
            (6.1,-18.5,7.8,7.9,rgb('54d9e9',.38)),
            (0,-2.0,9,7.6,rgb('9f6ff5',.37)),
            (0,-12.5,8.4,7.7,rgb('a678ff',.37)),
            (0,-15.85,6.4,5.0,rgb('e6a598',.23)),
            (CONNECT_X,CONNECT_Z,6.0,5.0,rgb('bd77a5',.32)),
            (5.8,-17.53,6.7,4.2,rgb('bd6e9a',.22)),
        ]:
            d.floor(x-w/2,.023,z-depth/2,w,depth,color,self.glow)
        for c in CABINETS:
            d.wall(c.x-2,1.42,-8.055,4.0,2.3,mix(c.color,(0,0,0,.57),.27),self.glow)
        d.wall(3.34,1.05,-20.98,4.8,3.4,rgb('41fff7',.29),self.glow)
        d.wall(-8.22,.79,-19.98,5.5,2.5,rgb('ff706d',.28),self.glow)
        for z in [-22,-16,-10,-4,1]:
            d.floor(-4.2,4.13,z-3.15,5.0,6.30,rgb('ff58a5',.39),self.glow)
            d.floor(-.82,4.125,z-3.15,5.0,6.30,rgb('4defff',.29),self.glow)


W, A, S, D, E = 13, 0, 1, 2, 14
ESC, ENTER, SHIFT = 53, 36, 56


def view_scale(width,height):
    return min(height/800,width/1000)


def room_fov(aspect):
    half = math.tan(math.radians(63)/2)
    return math.degrees(2*math.atan(half*min(1,1.6/aspect)))
LEFT, RIGHT, DOWN, UP = 123, 124, 125, 126


class Attract:
    def __init__(self, gl, cabinet):
        self.gl = gl
        archive = Path(__file__).resolve().parent / 'attract' / (cabinet.preview+'.zip')
        with ZipFile(archive) as frames:
            self.frames = [frames.read(name) for name in sorted(frames.namelist())]
        self.index = 0
        self.texture = gl.texture(384,256,self.frames[0])

    def tick(self, elapsed):
        index = int(elapsed*4)%len(self.frames)
        if self.index != index:
            self.index = index
            self.gl.refresh(self.texture,384,256,self.frames[index])


@dataclass
class Camera:
    x: float = 0
    y: float = 1.66
    z: float = -.25
    yaw: float = 0
    pitch: float = 0

    @classmethod
    def at_cabinet(cls, cabinet):
        x,y,z = cabinet.world(0,1.62,1.22)
        return cls(x,y,z,-cabinet.yaw,-7)

    def toward(self, other, amount):
        yaw_delta = (other.yaw-self.yaw+180)%360-180
        return Camera(self.x+(other.x-self.x)*amount,
                      self.y+(other.y-self.y)*amount,
                      self.z+(other.z-self.z)*amount,
                      self.yaw+yaw_delta*amount,
                      self.pitch+(other.pitch-self.pitch)*amount)


def smooth(t):
    t = max(0,min(1,t))
    return t*t*(3-2*t)


class Arcade:
    make_draw = Draw

    def __init__(self, window, gl, *, start_menu=False):
        self.window = window
        self.gl = gl
        self.d = self.make_draw(gl)
        self.room = ArcadeRoom(self.d)
        hands = Hands(self.d,rgb('67536e'),rgb('bc8b75'))
        self.battleship = BattleshipTable(self.d,self.room.wood,hands)
        self.connect_four = ConnectFourTable(self.d,hands)
        self.tables = (self.battleship,self.connect_four)
        for bounds in self.battleship.obstacles:
            self.room.obstacle(*bounds)
        self.table_target = None
        self.seated_table = None
        self.seat_amount = 0
        self.standing_from = None
        self.street = Street(self.d,self.room.glow)
        self.demos = [Attract(gl, cabinet) for cabinet in CABINETS]
        self.camera = Camera()
        self.keys = set()
        self.velocity = (0,0)
        self.step_phase = 0
        self.target = None
        self.active = None
        self.game_texture = 0
        self.game_size = None
        self.restore_capture = False
        self.error_until = 0
        self.transition = 0
        self.mode = 'room'
        self.message_time = 5.0
        self.elapsed = 0
        self.running = True
        self.online = Online(self,hands) if start_menu else None

    def allowed(self,x,z):
        r = .23
        if not (-9.40 < x < 9.40 and -24.37 < z < 1.54):
            return False
        for left,back,width,depth in self.tables[1].obstacles:
            if x+r>left and x-r<left+width and z+r>back and z-r<back+depth:
                return False
        return not any(x+r>left and x-r<right and z+r>back and z-r<front
                       for left,back,right,front in self.room.solids)

    def find_cabinet(self):
        yaw,pitch = math.radians(self.camera.yaw),math.radians(self.camera.pitch)
        look = (math.sin(yaw)*math.cos(pitch),math.sin(pitch),-math.cos(yaw)*math.cos(pitch))
        best = None
        for i,c in enumerate(CABINETS):
            x,y,z = c.world(0,1.62,.48)
            dx,dy,dz = x-self.camera.x,y-self.camera.y,z-self.camera.z
            length = math.sqrt(dx*dx+dy*dy+dz*dz)
            if not .01 < length < 2.65:
                continue
            nx,_,nz = c.world(0,0,1)
            if dx*(nx-c.x)+dz*(nz-c.z) > -.08:
                continue
            facing = (look[0]*dx+look[1]*dy+look[2]*dz)/length
            if facing>.78 and (best is None or facing>best[0]):
                best = (facing,i)
        return None if best is None else best[1]

    def enter(self):
        if self.online and self.online.room:
            self.online.request_station()
            return
        if self.table_target:
            self.seated_table = self.table_target
            self.restore_capture = self.window.captured
            self.window.capture(False)
            self.mode = 'sit'
            return
        if self.target is not None:
            self.enter_cabinet()

    def enter_cabinet(self):
        self.active = self.target
        self.restore_capture = self.window.captured
        self.mode = 'enter'
        self.transition = 0
        self.keys.clear()

    def stand(self):
        self.standing_from = (self.online.seat(self.seated_table)
                              if self.online and self.online.room else self.seated_table.seat)
        if self.online and self.online.room and self.online.snapshot.get('seat') is not None:
            self.online.release()
        self.keys.clear()
        self.mode = 'stand'

    def ui_size(self):
        width,height = self.window.size()
        scale = view_scale(width,height)
        return width/scale,height/scale

    def ui_point(self,x,y):
        scale = view_scale(*self.window.size())
        return x/scale,y/scale

    def event(self,event):
        if event[0]=='fullscreen':
            self.keys.clear()
            self.window.toggle_fullscreen()
            return
        if event[0] in ('click','pointer'):
            event = (event[0],*self.ui_point(*event[1:]))
        if self.online and self.online.event(event):
            return
        kind = event[0]
        if kind == 'quit':
            self.running = False
        elif kind == 'blur':
            self.keys.clear()
            self.velocity = (0,0)
            self.window.capture(False)
        elif kind == 'up':
            self.keys.discard(event[1])
        elif kind in ('click','pointer') and self.mode == 'table':
            seat = (self.online.pointer_seat(self.seated_table)
                    if self.online and self.online.room else self.seated_table.seat)
            self.seated_table.point(*event[1:],*self.ui_size(),Camera(*seat),fire=kind=='click')
        elif kind == 'click':
            if self.mode == 'room':
                if self.window.captured:
                    self.enter()
                else:
                    self.window.capture(True)
        elif kind == 'mouse' and self.mode == 'room' and self.window.captured:
            _,dx,dy = event
            self.camera.yaw = (self.camera.yaw + dx*.18)%360
            self.camera.pitch = min(78,max(-78,self.camera.pitch-dy*.18))
        elif kind == 'down':
            key = event[1]
            first = key not in self.keys
            self.keys.add(key)
            if self.mode == 'room':
                if key in (E,ENTER) and first:
                    self.enter()
                elif key == ESC and first:
                    self.window.capture(False)
                    self.message_time = self.elapsed+5
            elif self.mode in ('sit','table') and key == ESC and first:
                self.stand()
            elif self.mode == 'table' and (first or key in (UP,DOWN,LEFT,RIGHT)):
                if self.seated_table.key(key):
                    self.stand()

    def update(self,dt):
        self.elapsed += dt
        if self.online:
            self.online.poll(dt)
            if self.online.screen is not None:
                self.velocity = (0,0)
                return
        if self.mode != 'room':
            self.velocity = (0,0)
        if self.mode == 'room':
            camera = self.camera
            camera.yaw = (camera.yaw + (int(RIGHT in self.keys)-int(LEFT in self.keys))*105*dt)%360
            camera.pitch = min(78,max(-78,camera.pitch+(int(UP in self.keys)-int(DOWN in self.keys))*83*dt))
            forward = int(W in self.keys)-int(S in self.keys)
            strafe = int(D in self.keys)-int(A in self.keys)
            yaw = math.radians(camera.yaw)
            speed = (4.4 if SHIFT in self.keys else 2.9)/max(1,math.hypot(forward,strafe))
            goal_x = (forward*math.sin(yaw)+strafe*math.cos(yaw))*speed
            goal_z = (-forward*math.cos(yaw)+strafe*math.sin(yaw))*speed
            vx,vz = self.velocity
            ease_in = 1-math.exp(-dt*18)
            vx += (goal_x-vx)*ease_in
            vz += (goal_z-vz)*ease_in
            distance = math.hypot(vx,vz)*dt
            steps = max(1,math.ceil(distance/.11))
            dx,dz = vx*dt/steps,vz*dt/steps
            before = (camera.x,camera.z)
            for _ in range(steps):
                if self.allowed(camera.x+dx,camera.z):
                    camera.x += dx
                if self.allowed(camera.x,camera.z+dz):
                    camera.z += dz
            self.velocity = (vx,vz)
            walked = math.dist(before,(camera.x,camera.z))
            pace = walked/max(dt,.001)
            self.step_phase = (self.step_phase+walked*3.45)%math.tau
            height = 1.66+math.sin(self.step_phase)*min(.004,pace*.0015)
            camera.y += (height-camera.y)*(1-math.exp(-dt*17))
            self.target = self.find_cabinet()
            if self.online and self.online.room and self.target==0 and not getattr(self,'security',None):
                self.target = None
            self.table_target = None
            if self.target is None:
                if self.online and self.online.room:
                    self.table_target = self.online.find_table(camera)
                else:
                    self.table_target = next((table for table in self.tables if table.can_sit(camera)),None)
        elif self.mode == 'sit':
            self.seat_amount = min(1,self.seat_amount+dt/.63)
            if self.seat_amount == 1:
                self.mode = 'table'
        elif self.mode == 'stand':
            self.seat_amount = max(0,self.seat_amount-dt/.55)
            if self.seat_amount == 0:
                self.mode = 'room'
                self.seated_table = None
                self.standing_from = None
                if self.restore_capture and self.window.focused():
                    self.window.capture(True)
        elif self.mode == 'table' and (not self.online or not self.online.room or self.online.npc_playing):
            self.seated_table.update(dt)
        elif self.mode in ('enter','leave'):
            self.transition += dt
            if self.mode == 'enter' and self.transition >= .58:
                self.mode = 'game'
            elif self.mode == 'leave' and self.transition >= .69:
                self.mode = 'room'
                self.active = None
                self.clear_cabinet_frame()
                if self.restore_capture and self.window.focused():
                    self.window.capture(True)

    def clear_cabinet_frame(self):
        if self.game_texture:
            self.gl.delete_texture(self.game_texture)
            self.game_texture = 0
            self.game_size = None

    def play(self):
        from game_bridge import run_game
        self.window.capture(False)
        self.game_started = time.perf_counter()
        try:
            run_game(CABINETS[self.active].module,self)
        except Exception:
            import traceback
            traceback.print_exc()
            self.error_until = self.elapsed+8
        finally:
            self.keys.clear()
            if self.mode == 'game':
                self.mode = 'leave'
                self.transition = 0

    def present_game_frame(self,width,height,pixels):
        if self.game_size != (width,height):
            if self.game_texture:
                self.gl.delete_texture(self.game_texture)
            self.game_texture = self.gl.texture(width,height,pixels)
            self.game_size = (width,height)
        else:
            self.gl.refresh(self.game_texture,width,height,pixels)
        self.render(*self.window.size())
        self.window.swap()

    def cabinet_screens(self):
        gl,d = self.gl,self.d
        gl.DepthMask(False)
        for cabinet,demo in zip(CABINETS,self.demos):
            gl.PushMatrix()
            gl.Translatef(cabinet.x,0,cabinet.z)
            gl.Rotatef(cabinet.yaw,0,1,0)
            cabinet.screen_frame(gl)
            demo.tick(self.elapsed)
            d.rect(0,0,1.28,.544,WHITE,demo.texture)
            gl.Enable(3042)
            gl.BlendFunc(770,771)
            d.rect(0,0,1.28,.544,WHITE,self.room.crt)
            gl.Disable(3042)
            gl.PopMatrix()
        gl.DepthMask(True)

    def scene(self, camera, aspect, fov):
        gl = self.gl
        gl.MatrixMode(5889)
        gl.LoadIdentity()
        half = .08*math.tan(math.radians(fov)/2)
        gl.Frustum(-half*aspect,half*aspect,-half,half,.08,55)
        gl.MatrixMode(5888)
        gl.LoadIdentity()
        gl.Rotatef(-camera.pitch,1,0,0)
        gl.Rotatef(camera.yaw,0,1,0)
        gl.Translatef(-camera.x,-camera.y,-camera.z)
        fog = (F*4)(.055,.039,.079,1)
        gl.Enable(2929)
        gl.Enable(2912)
        gl.Fogf(2917,9729)
        gl.Fogf(2915,9)
        gl.Fogf(2916,40)
        gl.Fogfv(2918,fog)
        gl.CallList(self.room.static)
        storefront_visible = math.cos(math.radians(camera.yaw)) < .65
        if storefront_visible:
            self.street.draw_opaque(self.elapsed)
        self.cabinet_screens()
        self.draw_tables(camera)
        if self.online:
            self.online.world()
        self.world_details()
        gl.Disable(2912)
        gl.Enable(3042)
        gl.DepthMask(False)
        gl.BlendFunc(770,771)
        gl.CallList(self.room.static+3)
        gl.BlendFunc(770,1)
        gl.CallList(self.room.static+1)
        if storefront_visible:
            self.street.draw_lights(self.elapsed)
        gl.BlendFunc(770,771)
        if storefront_visible:
            gl.CallList(self.room.static+2)
        gl.DepthMask(True)
        gl.Disable(2929)

    def draw_tables(self,camera):
        # A conservative bounding sphere also covers the stools and seated actors.
        yaw = math.radians(camera.yaw)
        for table,(x,z) in zip(self.tables,((TABLE_X,TABLE_Z),(CONNECT_X,CONNECT_Z))):
            forward = (x-camera.x)*math.sin(yaw)-(z-camera.z)*math.cos(yaw)
            if forward >= -3.5 or abs(camera.pitch)>50:
                table.world(self.elapsed,self.mode=='table' and self.seated_table is table)

    def entry_is_locked(self):
        return True

    def world_details(self):
        self.room.sliding_doors(0)

    def ortho(self,w,h):
        gl = self.gl
        gl.MatrixMode(5889)
        gl.LoadIdentity()
        gl.Ortho(0,w,-h,0,-1,1)
        gl.MatrixMode(5888)
        gl.LoadIdentity()

    def hud(self,w,h, *, cabinet_title=None, cabinet_action=None, prompt_lift=0, show_brand=True):
        g,d = self.gl,self.d
        tint = self.table_target.tint if self.table_target else CABINETS[self.target].color if self.target is not None else CREAM
        if show_brand:
            d.rect(38,36,3,43,PINK)
            d.words('AFTER HOURS',52,37,3,PINK,scale_x=1.1)
            d.words('ARCADE  /  FREE ROAM',53,68,1.3,rgb('bbadc6'))
        d.rect(w-146,41,104,1,rgb('77536f'))
        zone = 'GAME FLOOR'
        at_storefront = self.camera.z > -4 and math.cos(math.radians(self.camera.yaw)) < -.45
        if at_storefront:
            zone = 'STOREFRONT'
        elif self.camera.z < -14.5:
            if self.camera.x < -2:
                zone = 'LOUNGE'
            elif self.camera.x > 2:
                zone = 'SNACK BAR'
        d.words(zone,w-42,54,1.35,CREAM,align='right')
        d.rect(w/2-5,h/2,11,1,mix(INK,tint,.75))
        d.rect(w/2,h/2-5,1,11,mix(INK,tint,.75))
        if self.target is not None:
            c = CABINETS[self.target]
            d.rect(w/2-158,h-121-prompt_lift,316,76,rgb('10101b',.93))
            d.rect(w/2-158,h-121-prompt_lift,316,2,c.color)
            d.words(cabinet_title or c.title,w/2,h-105-prompt_lift,2.4,c.color,align='center')
            label = 'E  /  TAKE A RIDER SPOT' if self.online and self.online.room else 'E  /  PLAY'
            d.words(cabinet_action or label,w/2,h-72-prompt_lift,1.55,CREAM,align='center')
        elif self.table_target:
            d.rect(w/2-158,h-121-prompt_lift,316,76,rgb('10101b',.93))
            d.rect(w/2-158,h-121-prompt_lift,316,2,tint)
            d.words(self.table_target.title,w/2,h-105-prompt_lift,2.4,tint,align='center')
            label = 'E  /  SIT AT THE TABLE'
            if self.online and self.online.room:
                if self.table_target is self.tables[1]:
                    direction = 'LEFT' if self.online.target_chair==0 else 'RIGHT'
                    label = f'E  /  TAKE THE {direction} STOOL'
                else:
                    label = 'E  /  TAKE THIS CHAIR'
            d.words(label,w/2,h-72-prompt_lift,1.35,CREAM,align='center')
        elif at_storefront and self.entry_is_locked() and self.camera.z > .42 and abs(self.camera.x) < 1.7:
            d.words('DOORS LOCKED',w/2,h-66,1.45,CREAM,align='center',shadow=INK)
        elif self.elapsed < self.message_time or not self.window.captured:
            d.rect(38,h-87,371,49,rgb('12111d',.89))
            text = 'WASD WALK   MOUSE LOOK   E PLAY' if self.window.captured else 'CLICK TO LOOK  /  WASD TO WALK'
            d.words(text,52,h-73,1.5,CREAM)
            d.words('ARROWS ALSO LOOK  /  ESC MENU',52,h-52,1.15,rgb('a99bb8'))
        if self.elapsed < self.error_until:
            d.rect(w/2-235,95,470,42,rgb('16111f',.96))
            d.words('CABINET UNAVAILABLE  /  SEE SETUP README',w/2,111,1.65,PINK,align='center')
        g.Disable(3042)

    @staticmethod
    def game_rect(w,h,width,height):
        scale = min((w-88)/width,(h-152)/height)
        draw_w,draw_h = width*scale,height*scale
        return (w-draw_w)/2,(h-draw_h)/2,draw_w,draw_h

    def game_view(self,w,h):
        d = self.d
        c = CABINETS[self.active]
        d.rect(0,0,w,h,rgb('090914'))
        if self.game_texture:
            x,y,width,height = self.game_rect(w,h,*self.game_size)
            d.rect(x-12,y-12,width+24,height+24,rgb('272137'))
            d.rect(x-12,y-12,width+24,2,c.color)
            d.rect(x,y,width,height,WHITE,self.game_texture)
            d.words('AFTER HOURS  /  CABINET '+c.number,x,y-43,1.5,c.color)
            d.words(c.genre,x+width,y-43,1.35,CREAM,align='right')
            d.words('ESC  /  MENU',w/2,y+height+31,1.55,CREAM,align='center')

    def render(self,w,h):
        self.gl.Viewport(0,0,w,h)
        scale = view_scale(w,h)
        w,h = w/scale,h/scale
        self.render_frame(w,h)
        if self.online and self.online.screen in ('pause','table_choice','owner'):
            self.online.draw_menu(w,h)

    def render_frame(self,w,h):
        gl = self.gl
        gl.ClearColor(.028,.02,.043,1)
        gl.Clear(0x4100)
        gl.Disable(3042)
        if self.online and self.online.screen not in (None,'pause','table_choice','owner'):
            self.scene(Camera(0,1.62,.55,0,0),w/h,room_fov(w/h))
            self.ortho(w,h)
            self.online.draw_menu(w,h)
            return
        if self.mode=='online_tron':
            if self.online.snapshot.get('game'):
                self.ortho(w,h)
                self.online.draw_tron(w,h)
            else:
                self.scene(self.camera,w/h,room_fov(w/h))
                self.ortho(w,h)
                self.d.rect(w/2-204,h-106,408,62,rgb('181426'))
                self.d.words('WAITING FOR SECOND RIDER',w/2,h-92,1.7,MINT,align='center')
                self.d.words('ESC  /  MENU',w/2,h-66,1.3,CREAM,align='center')
            self.online.hud(w,h)
            return
        progress = self.transition
        playing = self.mode == 'game' or (self.mode == 'leave' and progress<.20)
        fade = 0
        if not playing:
            amount = 0
            if self.mode == 'enter':
                amount = smooth(progress/.58)
                fade = smooth((progress-.28)/.30)
            elif self.mode == 'leave':
                amount = 1-smooth((progress-.2)/.49)
                fade = 1-smooth((progress-.20)/.34)
            camera = self.camera if self.active is None else self.camera.toward(Camera.at_cabinet(CABINETS[self.active]),amount)
            base_fov = room_fov(w/h)
            fov = base_fov + (45-base_fov)*amount
            if self.seat_amount:
                seat_progress = smooth(self.seat_amount)
                seat = self.standing_from or (self.online.seat(self.seated_table)
                        if self.online and self.online.room else self.seated_table.seat)
                camera = self.camera.toward(Camera(*seat),seat_progress)
                fov = base_fov+(self.seated_table.fov(w,h)-base_fov)*seat_progress
            self.scene(camera,w/h,fov)
        self.ortho(w,h)
        if playing:
            self.game_view(w,h)
            if self.mode == 'game':
                fade = 1-smooth((time.perf_counter()-self.game_started)/.26)
            elif self.mode == 'leave':
                fade = smooth(progress/.20)
        if self.mode == 'room':
            self.hud(w,h)
        elif self.mode == 'table' and (not self.online or self.online.screen!='table_choice'):
            self.seated_table.hud(w,h)
            gl.Disable(3042)
        if self.online and self.online.room:
            gl.Enable(3042)
            gl.BlendFunc(770,771)
            self.online.hud(w,h)
            gl.Disable(3042)
        if fade:
            gl.Enable(3042)
            gl.BlendFunc(770,771)
            self.d.rect(0,0,w,h,rgb('080711',fade))
            gl.Disable(3042)

    def run(self):
        previous = time.perf_counter()
        while self.running:
            start = time.perf_counter()
            dt = min(.10,start-previous)
            previous = start
            for event in self.window.events():
                self.event(event)
            if not self.running:
                return
            self.update(dt)
            if self.mode == 'game':
                self.play()
                previous = time.perf_counter()
                continue
            self.render(*self.window.size())
            self.window.swap()
            delay = 1/60-(time.perf_counter()-start)
            if delay>0:
                time.sleep(delay)


def main():
    if sys.platform=='win32':
        from multiplayer.windows import WindowsWindow
        window = WindowsWindow()
    elif sys.platform=='darwin':
        window = MacWindow()
    else:
        raise SystemExit('After Hours supports macOS and Windows.')
    arcade = None
    try:
        arcade = Arcade(window,GL(),start_menu=True)
        arcade.run()
    except KeyboardInterrupt:
        pass
    finally:
        if arcade is not None:
            arcade.online.close()
        window.close()


if __name__ == '__main__':
    main()
