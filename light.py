"""OpenGL 2.1 lighting for the copied scene geometry."""
import ctypes as C
import math
import sys
from arcade import Draw

VERTEX = """#version 120
varying vec3 eyePosition;
varying vec4 tint;
varying vec2 uv;
void main() {
  eyePosition = (gl_ModelViewMatrix * gl_Vertex).xyz;
  tint = gl_Color;
  uv = gl_MultiTexCoord0.xy;
  gl_Position = ftransform();
}
"""
FRAGMENT = """#version 120
uniform sampler2D image;
uniform float torch;
uniform float power;
uniform float transition;
uniform float emergency;
uniform float peer_torch;
uniform vec3 peer_position;
uniform vec3 peer_direction;
uniform vec3 bar;
uniform vec3 lounge;
varying vec3 eyePosition;
varying vec4 tint;
varying vec2 uv;
void main() {
  vec4 base = texture2D(image, uv) * tint;
  float distance = max(length(eyePosition), 0.01);
  float aim = dot(normalize(eyePosition), normalize(vec3(0.04, -0.09, -1.0)));
  float spot = smoothstep(0.932, 0.995, aim) / (1.0 + 0.038*distance*distance);
  vec3 light = vec3(0.18,0.19,0.28) + torch * spot * vec3(1.04,0.94,0.73);
  vec3 peer_ray = eyePosition - peer_position;
  float peer_range = max(length(peer_ray),0.01);
  float peer_spot = smoothstep(.927,.989,dot(peer_ray/peer_range,peer_direction))
                    / (1.0+.043*peer_range*peer_range);
  light += vec3(.96,.84,.65)*peer_spot*peer_torch;
  float a = max(0.0, 1.0 - length(eyePosition - bar)/6.8);
  float b = max(0.0, 1.0 - length(eyePosition - lounge)/6.5);
  light += vec3(0.27,0.72,0.77) * a*a * (emergency*0.64 + smoothstep(0.0,1.0,power));
  light += vec3(0.94,0.45,0.22) * b*b * smoothstep(1.0,2.0,power);
  light = mix(light,vec3(1.0),transition);
  gl_FragColor = vec4(base.rgb*light,base.a);
}
"""


class MaterialDraw(Draw):
    def __init__(self,gl):
        super().__init__(gl)
        self.white = gl.texture(1,1,b'\xff\xff\xff\xff')
        self.shaded = False

    def poly(self, points, color, texture=0, uv=None, colors=None):
        if self.shaded and not texture:
            self.gl.BindTexture(3553,self.white)
        super().poly(points,color,texture,uv,colors)


class Lighting:
    def __init__(self):
        library = C.WinDLL('opengl32.dll') if sys.platform=='win32' else C.CDLL('/System/Library/Frameworks/OpenGL.framework/OpenGL')
        if sys.platform=='win32':
            address = library.wglGetProcAddress
            address.argtypes,address.restype = (C.c_char_p,),C.c_void_p
        u,i,f,p = C.c_uint,C.c_int,C.c_float,C.c_char_p
        self.fn = {}
        for name, result, args in (
            ('CreateShader',u,[u]),('ShaderSource',None,[u,i,C.POINTER(p),C.POINTER(i)]),
            ('CompileShader',None,[u]),('GetShaderiv',None,[u,u,C.POINTER(i)]),
            ('GetShaderInfoLog',None,[u,i,C.c_void_p,C.c_void_p]),
            ('CreateProgram',u,[]),('AttachShader',None,[u,u]),('LinkProgram',None,[u]),
            ('GetProgramiv',None,[u,u,C.POINTER(i)]),('GetProgramInfoLog',None,[u,i,C.c_void_p,C.c_void_p]),
            ('DeleteShader',None,[u]),('UseProgram',None,[u]),('GetUniformLocation',i,[u,p]),
            ('Uniform1f',None,[i,f]),('Uniform3f',None,[i,f,f,f]),('Uniform1i',None,[i,i]),
        ):
            if sys.platform=='win32':
                pointer = address(('gl'+name).encode())
                if pointer in (None,0,1,2,3,C.c_void_p(-1).value):
                    raise RuntimeError('OpenGL 2.1 function unavailable: '+name)
                proc = C.WINFUNCTYPE(result,*args)(pointer)
            else:
                proc = getattr(library,'gl'+name)
                proc.restype,proc.argtypes = result,args
            self.fn[name] = proc
        self.program = self.fn['CreateProgram']()
        for kind,source in ((0x8B31,VERTEX),(0x8B30,FRAGMENT)):
            shader = self.fn['CreateShader'](kind)
            text = p(source.encode())
            self.fn['ShaderSource'](shader,1,C.byref(text),None)
            self.fn['CompileShader'](shader)
            self.check('Shader',shader,0x8B81)
            self.fn['AttachShader'](self.program,shader)
            self.fn['DeleteShader'](shader)
        self.fn['LinkProgram'](self.program)
        self.check('Program',self.program,0x8B82)
        self.locations = {name:self.fn['GetUniformLocation'](self.program,name.encode())
                          for name in ('image','torch','power','transition','emergency','bar','lounge','peer_torch','peer_position','peer_direction')}

    def check(self, kind, handle, status):
        passed = C.c_int()
        self.fn['Get'+kind+'iv'](handle,status,C.byref(passed))
        if not passed.value:
            message = C.create_string_buffer(2048)
            self.fn['Get'+kind+'InfoLog'](handle,len(message),None,message)
            raise RuntimeError(message.value.decode())

    @staticmethod
    def eye(camera, point):
        dx,dy,dz = (a-b for a,b in zip(point,(camera.x,camera.y,camera.z)))
        y,p = math.radians(camera.yaw),math.radians(camera.pitch)
        x,z = dx*math.cos(y)+dz*math.sin(y),-dx*math.sin(y)+dz*math.cos(y)
        return x,dy*math.cos(p)+z*math.sin(p),-dy*math.sin(p)+z*math.cos(p)

    def begin(self,camera,torch,power,transition,emergency=1,peer=None):
        self.fn['UseProgram'](self.program)
        self.fn['Uniform1i'](self.locations['image'],0)
        for key,value in (('torch',torch),('power',power),('transition',transition),('emergency',emergency)):
            self.fn['Uniform1f'](self.locations[key],value)
        self.fn['Uniform1f'](self.locations['peer_torch'],float(peer is not None))
        if peer is not None:
            x,y,z,yaw,pitch = peer
            yaw,pitch = math.radians(yaw),math.radians(pitch)
            location = self.eye(camera,(x,y-.18,z))
            tip = self.eye(camera,(x+math.sin(yaw)*math.cos(pitch),
                                   y-.18+math.sin(pitch),z-math.cos(yaw)*math.cos(pitch)))
            self.fn['Uniform3f'](self.locations['peer_position'],*location)
            self.fn['Uniform3f'](self.locations['peer_direction'],*(b-a for a,b in zip(location,tip)))
        for key,point in (('bar',(5.8,2.5,-18.8)),('lounge',(-5.0,2.5,-18.0))):
            self.fn['Uniform3f'](self.locations[key],*self.eye(camera,point))

    def end(self):
        self.fn['UseProgram'](0)
