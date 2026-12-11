"""The desktop network link. All socket I/O stays off the render thread."""

import json
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, SimpleQueue
import socket
import ssl
import sys
from threading import Event, Thread
from time import monotonic

MAX_LINE = 32768
VERSION = 3


def load_settings(filenames=('client.json','mac.json')):
    base = Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent.parent))
    places = []
    if getattr(sys, 'frozen', False):
        executable = Path(sys.executable)
        places.append(executable.parent / 'online')
        if sys.platform == 'darwin' and executable.parents[2].suffix == '.app':
            app_directory = executable.parents[3]
            places.extend((app_directory / 'online', app_directory / '.online'))
    for directory in (*places, base / 'online', base / '.online'):
        for filename in filenames:
            path = directory/filename
            if path.is_file():
                settings = json.loads(path.read_text())
                return settings,directory
    raise ValueError('Multiplayer is not configured for this copy.')


class Link:
    settings_files = ('client.json','mac.json')

    def __init__(self, session=None):
        self.input = SimpleQueue()
        self.output = SimpleQueue()
        self.stop = Event()
        self.leave_on_close = False
        self.thread = Thread(target=self.run,args=(session,),daemon=True,name='After Hours network')
        self.thread.start()

    def send(self, kind, **fields):
        if not self.stop.is_set():
            self.input.put({'type':kind,**fields})

    def messages(self):
        while True:
            try:
                yield self.output.get_nowait()
            except Empty:
                return

    def close(self, *, leave=False):
        self.leave_on_close = leave
        self.stop.set()

    @contextmanager
    def open(self, settings, directory):
        host = settings['endpoint']
        if settings.get('relay')=='ssh':
            import paramiko
            with paramiko.SSHClient() as ssh:
                ssh.load_host_keys(str(directory/'known_hosts'))
                ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
                key = directory/settings['key']
                ssh.connect(hostname=host,port=settings['port'],username=settings['user'],
                            key_filename=str(key),allow_agent=False,look_for_keys=False,
                            timeout=8,banner_timeout=8,auth_timeout=8,channel_timeout=8)
                transport = ssh.get_transport()
                transport.sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                with transport.open_session(timeout=8) as channel:
                    channel.exec_command(settings.get('command','after-hours-game'))
                    yield channel
        else:
            context = ssl.create_default_context(cafile=str(directory/'server.pem'))
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            with socket.create_connection((host,settings['port']),timeout=4) as raw:
                with context.wrap_socket(raw,server_hostname=host) as connection:
                    connection.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                    yield connection

    def run(self, session):
        message = 'Server offline or unreachable.'
        try:
            settings,directory = load_settings(self.settings_files)
            with self.open(settings,directory) as connection:
                connection.settimeout(.012)

                def write(payload):
                    connection.sendall(json.dumps(payload,separators=(',',':'),allow_nan=False).encode()+b'\n')

                write({'v':VERSION,'token':settings['token'],'session':session})
                data = b''
                last = request = monotonic()
                while not self.stop.is_set():
                    try:
                        while True:
                            write(self.input.get_nowait())
                            request = monotonic()
                    except Empty:
                        pass
                    if monotonic()-request>3:
                        write({'type':'ping'})
                        request = monotonic()
                    try:
                        chunk = connection.recv(16384)
                    except TimeoutError:
                        if monotonic()-last>9:
                            break
                        continue
                    if not chunk:
                        break
                    last = monotonic()
                    data += chunk
                    while b'\n' in data:
                        line,data = data.split(b'\n',1)
                        if len(line)>MAX_LINE:
                            raise ValueError('Invalid server reply.')
                        packet = json.loads(line)
                        if packet.get('type')=='fatal':
                            message = packet['message']
                            return
                        if packet.get('type')=='state':
                            packet['_received_at'] = last
                        self.output.put(packet)
                    if len(data)>MAX_LINE:
                        raise ValueError('Invalid server reply.')
                if self.leave_on_close:
                    write({'type':'leave'})
        except Exception:
            pass
        finally:
            self.stop.set()
            self.output.put({'type':'closed','message':message})
