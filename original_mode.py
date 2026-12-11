"""The original arcade runs with its original world and network implementation."""
from original.arcade import Arcade
from original.multiplayer.client import Online


class OriginalMenu(Online):
    def buttons(self):
        buttons = super().buttons()
        return [*buttons,('MODE SELECT','mode_select')] if self.screen=='title' else buttons

    def select(self,action):
        if action=='mode_select':
            self.a.return_to_modes = True
            self.a.running = False
            self.close()
        else:
            super().select(action)


class OriginalArcade(Arcade):
    def __init__(self,window,gl):
        super().__init__(window,gl,start_menu=True)
        self.online = OriginalMenu(self,self.online.hands)
        self.return_to_modes = False
