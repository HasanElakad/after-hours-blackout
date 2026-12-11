"""Access to the optional tools on the personal copy of the arcade."""
from hashlib import sha256
from hmac import compare_digest
import os
from pathlib import Path
import stat
import time

from owner_build import OWNER_FINGERPRINT


def owner_proof():
    if os.name == 'nt':
        profile = Path(os.environ.get('LOCALAPPDATA', Path.home()/'AppData'/'Local'))
        marker = profile/'After Hours Blackout Trial'/'owner.key'
    else:
        marker = Path.home()/'Library'/'Application Support'/'After Hours Blackout Trial'/'owner.key'
    try:
        flags = os.O_RDONLY | getattr(os,'O_BINARY',0) | getattr(os,'O_NOFOLLOW',0) | getattr(os,'O_NONBLOCK',0)
        with os.fdopen(os.open(marker,flags),'rb') as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=getattr(os,'getuid',lambda:info.st_uid)() or (os.name != 'nt' and info.st_mode&0o077):
                return None
            key = file.read(33)
            if len(key)==32 and compare_digest(sha256(key).hexdigest(),OWNER_FINGERPRINT):
                return key.hex()
    except OSError:
        return None


class OwnerShortcut:
    def __init__(self):
        self.enabled = owner_proof() is not None
        self.count = 0
        self.last = 0
        self.six_down = False
        self.swallow_enter = False

    def input(self,event,available):
        if not self.enabled:
            return False
        kind = event[0]
        if kind=='blur':
            # Focus transitions can eat key-up events. The inter-key deadline
            # still expires the sequence if the player actually leaves the game.
            self.six_down = self.swallow_enter = False
            return False
        if kind not in ('down','up'):
            return False
        key = event[1]
        if key in (36,76) and self.swallow_enter:
            if kind=='up':
                self.swallow_enter = False
            return 'consume'
        if not available:
            self.count = 0
            self.six_down = False
            return False
        if key in (22,88):
            if kind=='up':
                self.six_down = False
            elif not self.six_down:
                now = time.monotonic()
                self.count = self.count+1 if now-self.last<2.5 else 1
                self.last = now
                self.six_down = True
            return 'consume'
        if kind=='down':
            valid = key in (36,76) and self.count==3 and time.monotonic()-self.last<2.5
            self.count = 0
            if valid:
                self.swallow_enter = True
                return 'open'
        return False
