"""Elapsed Security run time, independent of the simulation and checkpoints."""
from time import monotonic


def format_time(seconds):
    centiseconds = max(0, int(seconds * 100))
    minutes, remainder = divmod(centiseconds, 6000)
    seconds, fraction = divmod(remainder, 100)
    return f'{minutes:02d}:{seconds:02d}.{fraction:02d}'


class RunTimer:
    def __init__(self):
        self.epoch = None
        self.splits = []
        self.finished = None
        self.practice = False

    def start(self):
        if self.epoch is None:
            self.epoch = monotonic()

    @property
    def elapsed(self):
        if self.finished is not None:
            return self.finished
        return 0.0 if self.epoch is None else monotonic() - self.epoch

    def finish_shift(self, level, final):
        if len(self.splits) != level:
            return
        self.splits.append(self.elapsed)
        if final:
            self.finished = self.splits[-1]

    def snapshot(self):
        return {'elapsed': self.elapsed, 'running': self.epoch is not None and self.finished is None,
                'splits': self.splits.copy(), 'practice': self.practice}

    def sync(self, state):
        self.splits = state['splits']
        self.practice = state['practice']
        elapsed = state['elapsed']
        if state['running']:
            # Keep live digits moving between updates without rewinding on jitter.
            self.epoch = monotonic() - max(elapsed, self.elapsed)
            self.finished = None
        elif state.get('paused'):
            self.finished = elapsed
        elif self.splits:
            self.finished = self.splits[-1]
