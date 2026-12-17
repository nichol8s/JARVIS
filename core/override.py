import time
import re


class Override:
    """Transient interaction preferences. Deliberately has no permission methods."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.until = 0
        self.one_task = False

    @property
    def active(self):
        return self.clock() < self.until

    def command(self, text, minutes=15):
        cmd = re.sub(r"^jarvis[ ,]+", "", text.lower().strip()).rstrip(".?!")
        if cmd in ("override", "enable override", "/override", "/override on"):
            self.one_task = minutes == -1
            self.until = self.clock() + minutes * 60 if minutes > 0 else float("inf")
            return "Ready."
        if cmd in ("disable override", "normal mode", "stand down", "/override off"):
            self.until = 0
            self.one_task = False
            return "Normal mode."
        return None

    def finish(self):
        if self.one_task:
            self.until = 0
            self.one_task = False

    def prompt(self, prompt):
        if self.active:
            return (
                prompt
                + " Be direct. Use one short sentence where possible. No greetings or filler. Keep necessary safety information."
            )
        return prompt
