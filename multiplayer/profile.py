"""Player identity and third-person look shared by both arcade modes."""
import math
from time import monotonic

LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -_'
MODELS = {'Girl':'jade','Boy':'rose'}


def display_name(peer):
    return peer.get('name') or f"PLAYER {peer['avatar']+1}"


def draw_tag(game,x,z,peer,color,repairing=False):
    gl,d = game.gl,game.d
    label = display_name(peer)
    half = max(.29,len(label)*.036)
    gl.PushMatrix()
    gl.Translatef(x,1.99,z)
    gl.Rotatef(-game.camera.yaw,0,1,0)
    d.rect(-half,-.045,2*half,.128,(.058,.047,.095,.93))
    d.sign(label,0,.046,.004,.011,color,align='center')
    if repairing:
        d.sign('REPAIRING',0,-.064,.004,.008,(.98,.90,.84,1),align='center')
    gl.PopMatrix()


class PlayerSetup:
    def init_profile(self):
        self.player_name = ''
        self.character = 'Girl'
        self.body_headings = {}

    def profile_buttons(self):
        return [(f"NAME   {self.player_name or 'TYPE YOUR NAME'}",'edit_name'),
                (f"CHARACTER   {self.character.upper()}",'character'),
                ('CONTINUE','profile_done'),('BACK','back')]

    def edit_profile(self,event):
        if self.selected==0:
            if event[0]=='text':
                char = event[1].upper()
                if len(char)==1 and char in LETTERS and len(self.player_name)<14:
                    self.player_name += char
                return True
            if event[0]=='down' and event[1]==51:
                self.player_name = self.player_name[:-1]
                return True
        if self.selected==1 and event[0]=='down' and event[1] in (123,124):
            self.select('character')
            return True
        return False

    def body_offset(self,slot,yaw,speed):
        now = monotonic()
        body,previous = self.body_headings.get(slot,(yaw,now))
        angle = (yaw-body+180)%360-180
        limit = 52 if speed<.28 else 12
        angle = max(-limit,min(limit,angle))
        if speed>=.28:
            angle *= math.exp(-8*max(0,now-previous))
        self.body_headings[slot] = yaw-angle,now
        return -angle

    def draw_profile(self,w,h):
        game = self.a
        d,gl = game.d,game.gl
        x,y,_,_ = self.button_bounds(0)
        _,_,_,end = self.button_bounds(3)
        left = (w-min(w*.86,580))/2
        width = x-left-8
        d.rect(left,y,width,end-y,(.105,.088,.155,1))
        d.rect(left,y,width,2,(.45,.92,.89,1))
        size = min((end-y-13)/1.8,width*1.4)
        gl.Clear(256)
        gl.Enable(2929)
        if hasattr(d,'white'):
            gl.BindTexture(3553,d.white)
        gl.PushMatrix()
        gl.Translatef(left+width*.5,-end+6,0)
        gl.Scalef(size,size,.65)
        now = monotonic()
        self.avatars.draw(MODELS[self.character],0,0,-15,'idle',now*.52,identity='preview')
        gl.PopMatrix()
        gl.Disable(2929)
