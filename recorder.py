import time
from pynput import mouse, keyboard

MOVE_THROTTLE = 0.03  # seconds, limits how many "move" events get recorded
PAUSE_RESUME_KEY = keyboard.Key.f8


class Recorder:
    def __init__(self):
        self.events = []
        self.start_time = None
        self._last_move_t = -1.0
        self._mouse_listener = None
        self._kb_listener = None
        self._paused = False
        self._pause_started_at = None
        self._total_paused = 0.0

    def _elapsed(self):
        return time.time() - self.start_time - self._total_paused

    def pause(self):
        if not self._paused:
            self._paused = True
            self._pause_started_at = time.time()

    def resume(self):
        if self._paused:
            self._total_paused += time.time() - self._pause_started_at
            self._pause_started_at = None
            self._paused = False

    def is_paused(self):
        return self._paused

    def _on_move(self, x, y):
        if self._paused:
            return
        now = self._elapsed()
        if now - self._last_move_t < MOVE_THROTTLE:
            return
        self._last_move_t = now
        self.events.append({"type": "move", "t": now, "x": x, "y": y})

    def _on_click(self, x, y, button, pressed):
        if self._paused:
            return
        self.events.append({
            "type": "click", "t": self._elapsed(),
            "x": x, "y": y, "button": button.name, "pressed": pressed,
        })

    def _on_scroll(self, x, y, dx, dy):
        if self._paused:
            return
        self.events.append({"type": "scroll", "t": self._elapsed(), "x": x, "y": y, "dx": dx, "dy": dy})

    def _on_press(self, key):
        if key == keyboard.Key.esc:
            if self._mouse_listener:
                self._mouse_listener.stop()
            return False  # stop the keyboard listener -> recording finished
        if key == PAUSE_RESUME_KEY:
            self.resume() if self._paused else self.pause()
            return
        if self._paused:
            return
        self.events.append({"type": "key_press", "t": self._elapsed(), "key": self._key_to_str(key)})

    def _on_release(self, key):
        if key == PAUSE_RESUME_KEY:
            return
        if self._paused:
            return
        self.events.append({"type": "key_release", "t": self._elapsed(), "key": self._key_to_str(key)})

    @staticmethod
    def _key_to_str(key):
        if isinstance(key, keyboard.KeyCode):
            return key.char if key.char is not None else str(key)
        return str(key)

    def start(self):
        """Start recording without blocking. Call stop()/join() to end it."""
        self.events = []
        self.start_time = time.time()
        self._last_move_t = -1.0
        self._paused = False
        self._pause_started_at = None
        self._total_paused = 0.0
        self._mouse_listener = mouse.Listener(on_move=self._on_move, on_click=self._on_click, on_scroll=self._on_scroll)
        self._kb_listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        self._mouse_listener.start()
        self._kb_listener.start()

    def stop(self):
        """Request recording to stop from any thread (e.g. a GUI Stop button)."""
        if self._kb_listener:
            self._kb_listener.stop()
        if self._mouse_listener:
            self._mouse_listener.stop()

    def join(self):
        if self._mouse_listener:
            self._mouse_listener.join()
        if self._kb_listener:
            self._kb_listener.join()

    def is_running(self):
        return self._kb_listener is not None and self._kb_listener.is_alive()

    def record(self):
        """Blocking mode: record until ESC is pressed. Used by the simple CLI menu."""
        print("Recording... press ESC to stop, F8 to pause/resume.")
        self.start()
        self.join()
        print(f"Recording finished: {len(self.events)} events.")
        return self.events
