import time
from pynput import mouse, keyboard


class Player:
    def __init__(self, events):
        self.events = events
        self.mouse = mouse.Controller()
        self.keyboard = keyboard.Controller()
        self._abort = False

    def request_abort(self):
        """Request playback to stop from any thread (e.g. a GUI Stop button)."""
        self._abort = True

    def _start_abort_watcher(self):
        def on_press(key):
            if key == keyboard.Key.esc:
                self._abort = True
                return False
        listener = keyboard.Listener(on_press=on_press)
        listener.start()
        return listener

    def _dispatch(self, ev):
        t = ev["type"]
        if t == "move":
            self.mouse.position = (ev["x"], ev["y"])
        elif t == "click":
            button = getattr(mouse.Button, ev["button"])
            self.mouse.position = (ev["x"], ev["y"])
            if ev["pressed"]:
                self.mouse.press(button)
            else:
                self.mouse.release(button)
        elif t == "scroll":
            self.mouse.position = (ev["x"], ev["y"])
            self.mouse.scroll(ev["dx"], ev["dy"])
        elif t in ("key_press", "key_release"):
            key = self._str_to_key(ev["key"])
            if t == "key_press":
                self.keyboard.press(key)
            else:
                self.keyboard.release(key)

    @staticmethod
    def _str_to_key(key_str):
        if key_str.startswith("Key."):
            return getattr(keyboard.Key, key_str[len("Key."):])
        return key_str

    def play_once(self):
        watcher = self._start_abort_watcher()
        start = time.time()
        for ev in self.events:
            if self._abort:
                break
            target = start + ev["t"]
            delay = target - time.time()
            if delay > 0:
                time.sleep(delay)
            self._dispatch(ev)
        watcher.stop()

    def play(self, repeat=1, delay_between=1.0, on_round=None):
        """Run playback. If given, on_round(count, total) is called before each
        round and replaces the default print output. Returns True if playback
        was aborted (ESC)."""
        self._abort = False
        count = 0
        while repeat == 0 or count < repeat:
            if on_round:
                on_round(count + 1, repeat)
            else:
                label = f"{count + 1}/{repeat}" if repeat else f"{count + 1} (infinite)"
                print(f"Playback #{label}")
            self.play_once()
            count += 1
            if self._abort:
                if not on_round:
                    print("Cancelled (ESC pressed).")
                break
            if repeat == 0 or count < repeat:
                time.sleep(delay_between)
        if not on_round:
            print("Playback finished.")
        return self._abort
