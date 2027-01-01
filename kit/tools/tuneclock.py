"""tools/tuneclock.py - a working clock for the face tune's time limit (L1529): the seconds a run was frozen are left
out of the count.

A machine that shares its time with other work (a release check) may freeze the tune's programs while that work runs,
for hours. The tune's limit (tools/facetune.py TUNE_SECONDS, L1528) read the wall clock, so one frozen round spent the
whole limit. A frozen process freezes this clock's ticker too: a tick that comes FROZEN or more seconds late marks a
freeze, and its gap is taken off the working seconds.

Flow: start() begins the ticker thread once; now() gives the working seconds so far.
Works with: tools/facetune.py (tune_rounds and counted time each round with it).
"""

import threading
import time

TICK = 2.0
FROZEN = 30.0


class WorkClock:
    """Seconds of work: the monotonic clock less every gap the ticker found frozen."""

    def __init__(self):
        """A clock not yet ticking: no frozen seconds, no thread."""
        self.frozen, self.thread, self.lock = 0.0, None, threading.Lock()

    def start(self):
        """Starts the ticker once (a daemon thread, so it never holds a run open)."""
        if self.thread is None:
            self.thread = threading.Thread(target=self.tick, daemon=True)
            self.thread.start()
        return self

    def tick(self):
        """Sleeps TICK at a time; a wake FROZEN late adds its gap past TICK to the frozen seconds."""
        last = time.monotonic()
        while True:
            time.sleep(TICK)
            now = time.monotonic()
            self.add_gap(now - last)
            last = now

    def add_gap(self, gap):
        """Counts one tick's gap: only its part past TICK, and only when it came FROZEN late."""
        if gap - TICK >= FROZEN:
            with self.lock:
                self.frozen += gap - TICK

    def now(self):
        """The working seconds: the monotonic clock less the frozen seconds found so far."""
        with self.lock:
            return time.monotonic() - self.frozen


CLOCK = WorkClock()
