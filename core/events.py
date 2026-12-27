from enum import StrEnum, auto
from PySide6.QtCore import QObject, Signal


class State(StrEnum):
    DORMANT = auto()
    ACTIVATING = auto()
    READY = auto()
    LISTENING = auto()
    TRANSCRIBING = auto()
    THINKING = auto()
    EXECUTING = auto()
    SPEAKING = auto()
    SUCCESS = auto()
    ERROR = auto()
    DEACTIVATING = auto()


class Events(QObject):
    # A session id prevents late worker callbacks from reopening a dismissed UI.
    received = Signal(int, str, object)
    changed = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.state = State.DORMANT
        self.session = 0

    def move(self, state: State, text=""):
        S = State
        edges = {
            S.DORMANT: (S.ACTIVATING,),
            S.ACTIVATING: (S.READY, S.LISTENING, S.TRANSCRIBING, S.THINKING),
            S.READY: (S.LISTENING, S.THINKING),
            S.LISTENING: (S.TRANSCRIBING, S.READY, S.THINKING),
            S.TRANSCRIBING: (S.THINKING, S.READY),
            S.THINKING: (S.EXECUTING, S.SUCCESS, S.READY),
            S.EXECUTING: (S.EXECUTING, S.SUCCESS, S.READY, S.THINKING),
            S.SUCCESS: (S.SPEAKING, S.THINKING, S.EXECUTING, S.READY),
            S.SPEAKING: (S.SUCCESS, S.READY, S.THINKING, S.EXECUTING),
            S.ERROR: (S.READY, S.THINKING),
            S.DEACTIVATING: (S.DORMANT,),
        }
        if state not in edges[self.state] and not (
            state in (S.DEACTIVATING, S.ERROR)
            and self.state not in (S.DORMANT, S.DEACTIVATING)
        ):
            return False
        if state in (S.ACTIVATING, S.DEACTIVATING):
            self.session += 1
        self.state = state
        self.changed.emit(state.value, text)
        return True
