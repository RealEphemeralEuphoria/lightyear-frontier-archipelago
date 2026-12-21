"""Track game acknowledgements while waiting for a durable save."""
import time


class GrantReceipts:
    def __init__(self, *, clock=time.monotonic, retry_after=300):
        self.clock = clock
        self.retry_after = retry_after
        self.timestamps = {}

    def add(self, index):
        self.timestamps[index] = self.clock()

    def awaiting_save(self):
        now = self.clock()
        return frozenset(index for index, acknowledged in self.timestamps.items()
                         if now - acknowledged < self.retry_after)
