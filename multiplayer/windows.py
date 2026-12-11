"""GLFW window with the same event interface as the native Mac window."""

import glfw

KEY_CODES = {
    glfw.KEY_F:3,glfw.KEY_1:18,glfw.KEY_2:19,glfw.KEY_3:20,glfw.KEY_4:21,glfw.KEY_5:23,glfw.KEY_6:22,
    glfw.KEY_KP_1:83,glfw.KEY_KP_2:84,glfw.KEY_KP_3:85,glfw.KEY_KP_6:88,
    glfw.KEY_A:0,glfw.KEY_S:1,glfw.KEY_D:2,glfw.KEY_V:9,glfw.KEY_W:13,
    glfw.KEY_E:14,glfw.KEY_R:15,glfw.KEY_EQUAL:24,glfw.KEY_MINUS:27,
    glfw.KEY_H:4,glfw.KEY_T:17,glfw.KEY_P:35,glfw.KEY_ENTER:36,glfw.KEY_M:46,
    glfw.KEY_TAB:48,glfw.KEY_SPACE:49,glfw.KEY_BACKSPACE:51,glfw.KEY_ESCAPE:53,
    glfw.KEY_LEFT_SHIFT:56,glfw.KEY_RIGHT_SHIFT:56,glfw.KEY_KP_ENTER:76,
    glfw.KEY_F1:122,glfw.KEY_LEFT:123,glfw.KEY_RIGHT:124,glfw.KEY_DOWN:125,glfw.KEY_UP:126,
}


class WindowsWindow:
    def __init__(self,width=1280,height=800):
        if not glfw.init():
            raise RuntimeError('GLFW could not initialize.')
        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR,2)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR,1)
        self.window = glfw.create_window(width,height,'AFTER HOURS / Arcade',None,None)
        if not self.window:
            glfw.terminate()
            raise RuntimeError('OpenGL 2.1 compatibility context unavailable.')
        glfw.make_context_current(self.window)
        glfw.swap_interval(1)
        glfw.set_window_size_limits(self.window,740,470,glfw.DONT_CARE,glfw.DONT_CARE)
        self.pending = []
        self.windowed_bounds = None
        self.captured = False
        self.cursor = glfw.get_cursor_pos(self.window)
        glfw.set_key_callback(self.window,self.key)
        glfw.set_char_callback(self.window,self.text)
        glfw.set_cursor_pos_callback(self.window,self.pointer)
        glfw.set_mouse_button_callback(self.window,self.click)
        glfw.set_window_focus_callback(self.window,self.focus)

    def key(self,window,key,scan,action,mods):
        if key==glfw.KEY_F11:
            if action==glfw.PRESS:
                self.pending.append(('fullscreen',))
            return
        if key in KEY_CODES:
            self.pending.append(('up' if action==glfw.RELEASE else 'down',KEY_CODES[key]))

    def text(self,window,codepoint):
        if 32<=codepoint<127:
            self.pending.append(('text',chr(codepoint)))

    def coords(self,x,y):
        w,h = glfw.get_window_size(self.window)
        dw,dh = self.size()
        return x*dw/max(1,w),y*dh/max(1,h)

    def pointer(self,window,x,y):
        old_x,old_y = self.cursor
        self.cursor = (x,y)
        event = ('mouse',x-old_x,y-old_y) if self.captured else ('pointer',*self.coords(x,y))
        self.pending.append(event)

    def click(self,window,button,action,mods):
        if button==glfw.MOUSE_BUTTON_LEFT and action==glfw.PRESS:
            self.pending.append(('click',*self.coords(*glfw.get_cursor_pos(window))))

    def focus(self,window,focused):
        if not focused:
            self.pending.append(('blur',))

    def events(self):
        glfw.poll_events()
        result,self.pending = self.pending,[]
        if glfw.window_should_close(self.window):
            result.append(('quit',))
        return result

    def size(self):
        return tuple(max(1,value) for value in glfw.get_framebuffer_size(self.window))

    @property
    def fullscreen(self):
        return bool(glfw.get_window_monitor(self.window))

    def toggle_fullscreen(self):
        self.capture(False)
        if self.fullscreen:
            x,y,width,height = self.windowed_bounds
            glfw.set_window_monitor(self.window,None,x,y,width,height,glfw.DONT_CARE)
        else:
            x,y = glfw.get_window_pos(self.window)
            width,height = glfw.get_window_size(self.window)
            self.windowed_bounds = x,y,width,height
            cx,cy = x+width/2,y+height/2
            monitor = glfw.get_primary_monitor()
            for candidate in glfw.get_monitors():
                mx,my,mw,mh = glfw.get_monitor_workarea(candidate)
                if mx<=cx<mx+mw and my<=cy<my+mh:
                    monitor = candidate
                    break
            mode = glfw.get_video_mode(monitor)
            glfw.set_window_monitor(self.window,monitor,0,0,mode.size.width,mode.size.height,mode.refresh_rate)
        glfw.swap_interval(1)

    def capture(self,enabled):
        if self.captured!=enabled:
            glfw.set_input_mode(self.window,glfw.CURSOR,glfw.CURSOR_DISABLED if enabled else glfw.CURSOR_NORMAL)
            self.captured = enabled
            self.cursor = glfw.get_cursor_pos(self.window)

    def focused(self):
        return bool(glfw.get_window_attrib(self.window,glfw.FOCUSED))

    def swap(self):
        glfw.swap_buffers(self.window)

    def close(self):
        glfw.destroy_window(self.window)
        glfw.terminate()
