"""Render and blend baked character poses with indexed OpenGL meshes."""
from functools import lru_cache
import ctypes as C
from dataclasses import dataclass
import gzip
import json
import math
from pathlib import Path
import struct
from time import monotonic

ASSETS = Path(__file__).resolve().parent.parent / 'characters'
WARDROBES = ('jade', 'rose', 'gold')


@lru_cache(maxsize=8)
def base_mesh(name):
    import numpy as np
    with gzip.open(ASSETS / (name+'.mesh.gz'),'rb') as file:
        size, = struct.unpack('<I',file.read(4))
        header = json.loads(file.read(size))
        indices = C.create_string_buffer(file.read(header['indices']*2))
        packed = np.frombuffer(file.read(),dtype='<f4').reshape(-1,header['vertices']*4)
    return header,indices,packed


class CharacterMesh:
    def __init__(self,name):
        import numpy as np
        self.offset = None
        if name.startswith('disguise-'):
            with gzip.open(ASSETS/(name+'.pose.gz'),'rb') as file:
                name = file.readline().strip().decode('ascii')
                delta = np.frombuffer(file.read(),dtype='<i2')
        else:
            delta = None
        header,self.indices,packed = base_mesh(name)
        self.count = header['indices']
        self.clips = header['clips']
        self.position_bytes = header['vertices']*12
        self.xyz = packed[:,:header['vertices']*3]
        if delta is not None:
            poses = delta.reshape(self.xyz.shape)
            self.offset = poses[0].astype('f4')/16384
            self.corrections = {i:row.copy() for i,row in enumerate(poses[1:],1) if row.any()}

    def frame(self,index):
        points = self.xyz[index]
        if self.offset is None:
            return points
        points = points+self.offset
        if index in self.corrections:
            points += self.corrections[index].astype('f4')/16384
        return points

    def pose(self, clip, phase):
        start,count,_ = self.clips[clip]
        position = (phase%1)*count
        index = int(position)
        return start+index,start+(index+1)%count,position-index

    def prepare_arm(self):
        import numpy as np
        self.rest = self.xyz[self.clips['idle'][0]].reshape(-1,3)
        points,inverse = np.unique(self.rest.round(4),axis=0,return_inverse=True)
        triangles = inverse[np.frombuffer(self.indices,dtype='<u2',count=self.count)].reshape(-1,3)
        neighbors = [set() for _ in points]
        for a,b,c in triangles:
            neighbors[a].update((b,c))
            neighbors[b].update((a,c))
            neighbors[c].update((a,b))
        # Follow the connected limb below the sleeve so nearby hip vertices
        # cannot get pulled forward by the elbow bend.
        palm = int(((points-(-.215,.69,.025))**2).sum(axis=1).argmin())
        selected = {palm}
        stack = [palm]
        while stack:
            for j in neighbors[stack.pop()]:
                if j not in selected and points[j,1]<1.21:
                    selected.add(j)
                    stack.append(j)
        x,y,z = self.rest.T
        sleeve = (x<-.125)&(y>=1.21)&(y<1.43)
        color_address = self.xyz[0].ctypes.data+self.position_bytes
        rgba = np.ctypeslib.as_array((C.c_uint8*(len(self.rest)*4)).from_address(color_address)).reshape(-1,4)
        forearm = np.isin(inverse,list(selected)) & (y>.80) & (y<1.12)
        self.hand_color = tuple(np.median(rgba[forearm,:3],axis=0)/255)+(1,)
        self.arm = np.flatnonzero(np.isin(inverse,list(selected))|sleeve)
        arm = self.rest[self.arm]
        self.shoulder = np.array([-.165,1.36,.025],dtype='f4')
        self.elbow = np.array([-.212,1.04,.025],dtype='f4')
        self.wrist = np.array([-.22,.788,.035],dtype='f4')
        self.shoulder_id = int(((self.rest-self.shoulder)**2).sum(axis=1).argmin())
        self.arm_weight = np.where(arm[:,1]<1.21,1,
            np.clip((1.415-arm[:,1])/.13,0,1)*np.clip((-.122-arm[:,0])/.052,0,1))[:,None]
        self.elbow_weight = np.clip((1.10-arm[:,1])/.12,0,1)[:,None]
        self.hand = arm[:,1]<self.wrist[1]

    def equipped_arm(self,values,angles):
        import numpy as np
        if not hasattr(self,'arm'):
            self.prepare_arm()
        def rotate(points,degrees):
            rad = math.radians(degrees)
            c,s = math.cos(rad),math.sin(rad)
            return points @ np.array(((1,0,0),(0,c,s),(0,-s,c)),dtype='f4')
        upper,lower = angles
        points = values.reshape(-1,3).copy()
        shoulder = self.shoulder + points[self.shoulder_id]-self.rest[self.shoulder_id]
        elbow = shoulder + rotate(self.elbow-self.shoulder,upper)
        wrist = elbow + rotate(self.wrist-self.elbow,lower)
        arm = self.rest[self.arm]
        upper_points = shoulder+rotate(arm-self.shoulder,upper)
        lower_points = elbow+rotate(arm-self.elbow,lower)
        bent = upper_points+(lower_points-upper_points)*self.elbow_weight
        # The tool carries its own closed fingers. End the original open hand
        # inside the wrist joint, leaving one continuous forearm and grip.
        bent[self.hand] = wrist
        points[self.arm] += (bent-points[self.arm])*self.arm_weight
        return points,wrist

    def looking(self,values,look,equipped):
        import numpy as np
        if not hasattr(self,'neck_ids'):
            rest = self.xyz[self.clips['idle'][0]].reshape(-1,3)
            height = rest[:,1]
            self.neck_ids = np.flatnonzero((height>1.40)&(height<1.46)&(np.abs(rest[:,0])<.085))
            self.head_ids = np.flatnonzero(height>1.405)
            self.head_weight = np.clip((height[self.head_ids]-1.405)/.075,0,1)
            self.body_weight = np.clip((1.50-height)/.16,0,1)
        yaw,pitch = look
        points = values.reshape(-1,3).copy()
        if abs(yaw)>.01:
            angle = math.radians(yaw)*self.body_weight
            if equipped:
                angle[self.arm] *= 1-self.arm_weight[:,0]
            c,s = np.cos(angle),np.sin(angle)
            x,z = points[:,0].copy(),points[:,2].copy()
            points[:,0],points[:,2] = x*c+z*s,z*c-x*s
        if abs(pitch)>.01 and len(self.neck_ids):
            pivot = points[self.neck_ids].mean(axis=0)
            ids = self.head_ids
            angle = math.radians(max(-55,min(55,pitch)))*self.head_weight
            c,s = np.cos(angle),np.sin(angle)
            y,z = points[ids,1]-pivot[1],points[ids,2]-pivot[2]
            points[ids,1],points[ids,2] = pivot[1]+y*c+z*s,pivot[2]+z*c-y*s
        return points

    def draw(self, gl, pose, previous, transition, arm_angles=None, look=None):
        index,next_index,amount = pose
        colors = self.xyz[index].ctypes.data+self.position_bytes
        values = self.frame(index)
        if index!=next_index and amount>.005:
            values = values+(self.frame(next_index)-values)*amount
        if transition<1:
            old = self.frame(previous)
            values = old+(values-old)*transition
        if arm_angles is not None:
            values,wrist = self.equipped_arm(values,arm_angles)
        if look and any(look):
            values = self.looking(values,look,arm_angles is not None)
        vertices = values.ctypes.data
        gl.EnableClientState(0x8074)  # GL_VERTEX_ARRAY
        gl.EnableClientState(0x8076)  # GL_COLOR_ARRAY
        gl.VertexPointer(3,0x1406,0,vertices)
        gl.ColorPointer(4,0x1401,0,colors)
        gl.DrawElements(0x0004,self.count,0x1403,self.indices)
        gl.DisableClientState(0x8076)
        gl.DisableClientState(0x8074)
        if arm_angles is not None:
            return tuple(map(float,wrist))


@dataclass
class Motion:
    clip: str
    pose: tuple
    origin: tuple
    time: float
    changed: float
    previous: int


class Avatars:
    def __init__(self, gl):
        self.gl = gl
        self.meshes = {}
        self.motion = {}

    def draw(self, name, x, z, yaw, clip, phase, height=0, *, identity=None, scale=(1,1,1), tilt=0, attachment=None, arm_angles=None, interpolated=False, look=None):
        if name not in self.meshes:
            self.meshes[name] = CharacterMesh(name)
        mesh = self.meshes[name]
        requested = (x,height,z,yaw)
        pose = mesh.pose(clip,phase)
        now = monotonic()
        key = name if identity is None else (name,identity)
        last = self.motion.get(key)
        if last is None or now-last.time>.4:
            last = Motion(clip,pose,requested,now,now-.25,pose[0])
            self.motion[key] = last
        if last.clip!=clip:
            last.previous = last.pose[0]
            last.changed = now
            last.clip = clip
        x0,y0,z0,a0 = last.origin
        dt = now-last.time
        if interpolated or math.hypot(x-x0,z-z0)>4:
            last.origin = requested
        else:
            blend = 1-math.exp(-dt*16)
            turn = (yaw-a0+180)%360-180
            last.origin = (x0+(x-x0)*blend,y0+(height-y0)*blend,z0+(z-z0)*blend,a0+turn*blend)
        last.pose = pose
        last.time = now
        transition = min(1,(now-last.changed)/(.32 if clip=='sit' else .19))
        transition *= transition*(3-2*transition)
        x,height,z,yaw = last.origin
        gl = self.gl
        gl.PushMatrix()
        gl.Translatef(x,height,z)
        gl.Rotatef(yaw,0,1,0)
        gl.Rotatef(tilt,1,0,0)
        gl.Scalef(*scale)
        palm = mesh.draw(gl,pose,last.previous,transition,arm_angles,look)
        if attachment is not None:
            gl.Translatef(*palm)
            attachment(mesh.hand_color,palm)
        gl.PopMatrix()
