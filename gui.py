import os
import sys

from dpi_fix import make_process_dpi_aware

make_process_dpi_aware()

# When built as an exe without a console (--windowed), sys.stdout/stderr are
# None; recorder.py/player.py still call print(), so redirect to null to
# avoid crashing.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from recorder import Recorder
from player import Player
from task_store import save_task, load_task

TASK_ROUND_DELAY = 1.0  # delay between full task repeats


def ask_delay(parent, title, current_ms, default_ms):
    """Small dialog to set a delay: use the default, or a custom value in
    ms/seconds. Returns None (use default), int ms (custom), or the string
    "cancel" if dismissed."""
    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.transient(parent)
    dialog.grab_set()
    dialog.resizable(False, False)

    result = {"value": "cancel"}
    use_default_var = tk.BooleanVar(value=current_ms is None)
    value_var = tk.StringVar(value=str(current_ms if current_ms is not None else default_ms))
    unit_var = tk.StringVar(value="ms")

    ttk.Checkbutton(dialog, text=f"Use default delay ({default_ms} ms)",
                    variable=use_default_var).pack(anchor="w", padx=12, pady=(12, 4))
    row = ttk.Frame(dialog)
    row.pack(padx=12, pady=4)
    ttk.Label(row, text="Custom delay:").pack(side="left")
    ttk.Entry(row, textvariable=value_var, width=10).pack(side="left", padx=5)
    ttk.Combobox(row, textvariable=unit_var, values=["ms", "seconds"], width=8, state="readonly").pack(side="left")

    def on_ok():
        if use_default_var.get():
            result["value"] = None
        else:
            try:
                v = float(value_var.get())
                if v < 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Error", "Delay must be a number >= 0.", parent=dialog)
                return
            ms = v * 1000 if unit_var.get() == "seconds" else v
            result["value"] = int(round(ms))
        dialog.destroy()

    def on_cancel():
        result["value"] = "cancel"
        dialog.destroy()

    btns = ttk.Frame(dialog)
    btns.pack(pady=12)
    ttk.Button(btns, text="OK", command=on_ok).pack(side="left", padx=5)
    ttk.Button(btns, text="Cancel", command=on_cancel).pack(side="left", padx=5)

    dialog.protocol("WM_DELETE_WINDOW", on_cancel)
    dialog.wait_window()
    return result["value"]


class App:
    def __init__(self, root):
        self.root = root
        # Generous default size plus full resizing - exact required size varies
        # with OS font scaling/DPI and is unreliable to auto-compute, so give
        # comfortable room up front and let the user freely resize/maximize.
        root.geometry("850x850")
        root.minsize(650, 600)
        root.resizable(True, True)

        self.recorder = None
        self.items = []  # actions: {"kind":"action","id","name","events","delay_ms"}
        # groups:  {"kind":"group","id","name","member_ids":[...],"delay_ms"}
        self._next_id = 1
        self.sequence = []  # [{"ref_id": int, "loop": int}]
        self.task_title = "Untitled Task"

        self._poll_job = None
        self._task_abort = False
        self._task_running = False
        self._test_running = False
        self._current_player = None

        self._build_ui()
        self._update_window_title()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        # --- Record ---
        frame_rec = ttk.LabelFrame(self.root, text="1. Record")
        frame_rec.pack(fill="x", **pad)

        row = ttk.Frame(frame_rec)
        row.pack(fill="x", padx=8, pady=(8, 2))
        self.btn_start = ttk.Button(row, text="Start", command=self.start_record)
        self.btn_start.pack(side="left")
        self.btn_pause = ttk.Button(row, text="Pause", command=self.toggle_pause, state="disabled")
        self.btn_pause.pack(side="left", padx=6)
        self.btn_stop = ttk.Button(row, text="Stop", command=self.stop_record, state="disabled")
        self.btn_stop.pack(side="left")

        ttk.Label(row, text="Delay:").pack(side="left", padx=(16, 4))
        self.default_delay_value_var = tk.StringVar(value="500")
        ttk.Entry(row, textvariable=self.default_delay_value_var, width=8).pack(side="left")
        self.default_delay_unit_var = tk.StringVar(value="ms")
        ttk.Combobox(row, textvariable=self.default_delay_unit_var, values=["ms", "seconds"],
                     width=8, state="readonly").pack(side="left", padx=(4, 0))

        ttk.Label(frame_rec, text="Minimizes on Start. F8 = pause/resume, ESC = stop.") \
            .pack(anchor="w", padx=8, pady=(2, 0))
        ttk.Label(frame_rec, text="Used between actions/groups with no custom delay set.") \
            .pack(anchor="w", padx=8, pady=(0, 8))

        # --- Action & group list ---
        frame_actions = ttk.LabelFrame(self.root, text="2. Actions & Groups")
        frame_actions.pack(fill="both", expand=True, **pad)

        row = ttk.Frame(frame_actions)
        row.pack(fill="both", expand=True, padx=8, pady=4)
        self.action_listbox = tk.Listbox(row, height=6, selectmode=tk.EXTENDED)
        self.action_listbox.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(row, orient="vertical", command=self.action_listbox.yview)
        scroll.pack(side="left", fill="y")
        self.action_listbox.config(yscrollcommand=scroll.set)

        row2 = ttk.Frame(frame_actions)
        row2.pack(fill="x", padx=8, pady=4)
        ttk.Button(row2, text="Rename", command=self.rename_item).pack(side="left")
        ttk.Button(row2, text="Delete", command=self.delete_item).pack(side="left", padx=6)
        ttk.Button(row2, text="Set Delay", command=self.set_item_delay).pack(side="left", padx=6)
        ttk.Button(row2, text="Group Selected", command=self.group_selected).pack(side="left")
        self.btn_test = ttk.Button(row2, text="Test", command=self.test_item)
        self.btn_test.pack(side="left", padx=6)
        self.btn_test_stop = ttk.Button(row2, text="Stop Test", command=self.stop_test, state="disabled")
        self.btn_test_stop.pack(side="left")
        ttk.Label(frame_actions, text="Ctrl/Shift+Click to multi-select, then Group Selected.") \
            .pack(anchor="w", padx=8, pady=(0, 6))

        # --- Build task sequence ---
        frame_seq = ttk.LabelFrame(self.root, text="3. Build Task Sequence")
        frame_seq.pack(fill="both", expand=True, **pad)

        row = ttk.Frame(frame_seq)
        row.pack(fill="x", padx=8, pady=(8, 4))
        ttk.Label(row, text="Loop count (0 = infinite):").pack(side="left")
        self.seq_loop_var = tk.StringVar(value="1")
        ttk.Entry(row, textvariable=self.seq_loop_var, width=6).pack(side="left", padx=5)
        ttk.Button(row, text="Add to Task", command=self.add_step).pack(side="left", padx=8)

        row2 = ttk.Frame(frame_seq)
        row2.pack(fill="both", expand=True, padx=8, pady=4)
        self.seq_listbox = tk.Listbox(row2, height=4)
        self.seq_listbox.pack(side="left", fill="both", expand=True)
        btns = ttk.Frame(row2)
        btns.pack(side="left", padx=8)
        ttk.Button(btns, text="Move Up", command=self.move_step_up, width=9).pack(pady=2)
        ttk.Button(btns, text="Move Down", command=self.move_step_down, width=9).pack(pady=2)
        ttk.Button(btns, text="Remove", command=self.remove_step, width=9).pack(pady=2)

        # --- Run task ---
        frame_run = ttk.LabelFrame(self.root, text="4. Run Task")
        frame_run.pack(fill="x", **pad)

        row = ttk.Frame(frame_run)
        row.pack(fill="x", padx=8, pady=4)
        ttk.Label(row, text="Repeat entire task (0 = infinite):").pack(side="left")
        self.task_loop_var = tk.StringVar(value="1")
        ttk.Entry(row, textvariable=self.task_loop_var, width=6).pack(side="left", padx=5)

        row2 = ttk.Frame(frame_run)
        row2.pack(fill="x", padx=8, pady=6)
        ttk.Button(row2, text="Save Task...", command=self.save_task_dialog).pack(side="left")
        ttk.Button(row2, text="Open Task...", command=self.load_task_dialog).pack(side="left", padx=6)
        self.btn_run_task = ttk.Button(row2, text="Run Task", command=self.run_task)
        self.btn_run_task.pack(side="left", padx=6)
        self.btn_stop_task = ttk.Button(row2, text="Stop Task", command=self.stop_task, state="disabled")
        self.btn_stop_task.pack(side="left")

        self.status_var = tk.StringVar(value="Ready.")
        status = ttk.Label(self.root, textvariable=self.status_var, relief="sunken", anchor="w", wraplength=580)
        status.pack(fill="x", side="bottom", padx=10, pady=10)

    def set_status(self, text):
        self.status_var.set(text)

    def _update_window_title(self):
        self.root.title(f"Trading Macro Recorder - {self.task_title}")

    def _find_item(self, item_id):
        for it in self.items:
            if it["id"] == item_id:
                return it
        return None

    def _refresh_action_listbox(self):
        self.action_listbox.delete(0, tk.END)
        for it in self.items:
            delay_ms = it.get("delay_ms")
            delay_label = "delay: default" if delay_ms is None else f"delay: {delay_ms} ms"
            if it["kind"] == "action":
                self.action_listbox.insert(tk.END, f"{it['name']}  ({len(it['events'])} events, {delay_label})")
            else:
                self.action_listbox.insert(
                    tk.END, f"[Group] {it['name']}  ({len(it['member_ids'])} actions, {delay_label})")

    def _get_default_delay_ms(self):
        try:
            v = float(self.default_delay_value_var.get())
            if v < 0:
                v = 0
        except ValueError:
            v = 500
        ms = v * 1000 if self.default_delay_unit_var.get() == "seconds" else v
        return int(round(ms))

    # ------------------------------------------------------------- record
    def start_record(self):
        if self._task_running or self._test_running or (self.recorder and self.recorder.is_running()):
            return
        self.recorder = Recorder()
        self.recorder.start()
        self.btn_start.config(state="disabled")
        self.btn_pause.config(state="normal", text="Pause")
        self.btn_stop.config(state="normal")
        self.root.iconify()
        self._poll_recording()

    def toggle_pause(self):
        if not self.recorder or not self.recorder.is_running():
            return
        if self.recorder.is_paused():
            self.recorder.resume()
        else:
            self.recorder.pause()

    def stop_record(self):
        if self.recorder:
            self.recorder.stop()

    def _poll_recording(self):
        if not self.recorder or not self.recorder.is_running():
            self._finish_recording()
            return
        paused = self.recorder.is_paused()
        self.btn_pause.config(text="Resume" if paused else "Pause")
        state = "Paused" if paused else "Recording"
        self.set_status(f"{state}... {len(self.recorder.events)} events captured. (F8 = pause/resume, ESC = stop)")
        self._poll_job = self.root.after(200, self._poll_recording)

    def _finish_recording(self):
        if self._poll_job:
            self.root.after_cancel(self._poll_job)
            self._poll_job = None
        if self.recorder:
            self.recorder.join()
        events = self.recorder.events if self.recorder else []
        self.root.deiconify()
        self.root.lift()
        self.btn_start.config(state="normal")
        self.btn_pause.config(state="disabled", text="Pause")
        self.btn_stop.config(state="disabled")

        if not events:
            self.set_status("Recording was empty, nothing saved.")
            return

        default_name = f"Action {self._next_id}"
        name = simpledialog.askstring(
            "Action Name",
            "Name this recording (e.g. 'Login 1'):",
            initialvalue=default_name,
            parent=self.root,
        )
        if not name:
            self.set_status("Recording discarded, nothing saved.")
            return

        item = {"kind": "action", "id": self._next_id, "name": name.strip() or default_name,
                "events": events, "delay_ms": None}
        self._next_id += 1
        self.items.append(item)
        self._refresh_action_listbox()
        self.set_status(f"Action '{item['name']}' saved ({len(events)} events).")

    # ------------------------------------------------------- actions/groups
    def rename_item(self):
        sel = self.action_listbox.curselection()
        if len(sel) != 1:
            messagebox.showerror("Error", "Select exactly one item to rename.")
            return
        item = self.items[sel[0]]
        new_name = simpledialog.askstring("Rename", "New name:", initialvalue=item["name"], parent=self.root)
        if new_name:
            item["name"] = new_name.strip() or item["name"]
            self._refresh_action_listbox()
            self._refresh_seq_listbox()
            self.set_status(f"Renamed to '{item['name']}'.")

    def delete_item(self):
        sel = self.action_listbox.curselection()
        if len(sel) != 1:
            messagebox.showerror("Error", "Select exactly one item to delete.")
            return
        item = self.items[sel[0]]
        kind_label = "group" if item["kind"] == "group" else "action"
        if not messagebox.askyesno("Delete", f"Delete {kind_label} '{item['name']}'? "
                                              f"Task steps using it will also be removed."):
            return
        item_id = item["id"]
        del self.items[sel[0]]
        self.sequence = [s for s in self.sequence if s["ref_id"] != item_id]
        for it in self.items:
            if it["kind"] == "group" and item_id in it.get("member_ids", []):
                it["member_ids"] = [mid for mid in it["member_ids"] if mid != item_id]
        self._refresh_action_listbox()
        self._refresh_seq_listbox()
        self.set_status(f"'{item['name']}' deleted.")

    def set_item_delay(self):
        sel = self.action_listbox.curselection()
        if len(sel) != 1:
            messagebox.showerror("Error", "Select exactly one item to set its delay.")
            return
        item = self.items[sel[0]]
        default_ms = self._get_default_delay_ms()
        result = ask_delay(self.root, f"Delay after '{item['name']}'", item.get("delay_ms"), default_ms)
        if result == "cancel":
            return
        item["delay_ms"] = result
        self._refresh_action_listbox()
        label = "default" if result is None else f"{result} ms"
        self.set_status(f"Delay for '{item['name']}' set to {label}.")

    def group_selected(self):
        sel = self.action_listbox.curselection()
        if len(sel) < 2:
            messagebox.showerror("Error", "Select at least 2 actions (Ctrl+Click or Shift+Click) to group.")
            return
        selected = [self.items[i] for i in sel]
        if any(it["kind"] != "action" for it in selected):
            messagebox.showerror("Error", "You can only group individual actions, not existing groups.")
            return
        default_name = f"Group {self._next_id}"
        name = simpledialog.askstring("Group Name", "Name this group (e.g. 'Task Login'):",
                                       initialvalue=default_name, parent=self.root)
        if not name:
            self.set_status("Grouping cancelled.")
            return
        group = {"kind": "group", "id": self._next_id, "name": name.strip() or default_name,
                 "member_ids": [it["id"] for it in selected], "delay_ms": None}
        self._next_id += 1
        self.items.append(group)
        self._refresh_action_listbox()
        self.set_status(f"Group '{group['name']}' created with {len(selected)} actions.")

    def test_item(self):
        if self._task_running or self._test_running:
            return
        sel = self.action_listbox.curselection()
        if len(sel) != 1:
            messagebox.showerror("Error", "Select exactly one item to test.")
            return
        item = self.items[sel[0]]
        self._set_test_running(True)
        self.root.iconify()
        self.set_status(f"Testing '{item['name']}'... (ESC or Stop Test to cancel)")
        threading.Thread(target=self._test_item_thread, args=(item,), daemon=True).start()

    def stop_test(self):
        if self._current_player:
            self._current_player.request_abort()

    def _set_test_running(self, running):
        self._test_running = running
        state = "disabled" if running else "normal"
        self.btn_start.config(state=state)
        self.btn_run_task.config(state=state)
        self.btn_test.config(state=state)
        self.btn_test_stop.config(state="normal" if running else "disabled")

    def _test_item_thread(self, item):
        default_delay_ms = self._get_default_delay_ms()
        aborted = self._run_item_once(item, default_delay_ms)
        self.root.after(0, self._test_item_done, item["name"], aborted)

    def _test_item_done(self, name, aborted):
        self._current_player = None
        self._set_test_running(False)
        self.root.deiconify()
        self.root.lift()
        self.set_status(f"Test '{name}' cancelled." if aborted else f"Finished testing '{name}'.")

    # ------------------------------------------------------------ sequence
    def add_step(self):
        sel = self.action_listbox.curselection()
        if len(sel) != 1:
            messagebox.showerror("Error", "Select exactly one action or group from the list above.")
            return
        item = self.items[sel[0]]
        try:
            loop = int(self.seq_loop_var.get())
            if loop < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Error", "Loop must be a whole number >= 0 (0 = infinite).")
            return
        self.sequence.append({"ref_id": item["id"], "loop": loop})
        self._refresh_seq_listbox()

    def _refresh_seq_listbox(self):
        self.seq_listbox.delete(0, tk.END)
        for i, step in enumerate(self.sequence, start=1):
            item = self._find_item(step["ref_id"])
            if item is None:
                label = "(deleted)"
            elif item["kind"] == "group":
                label = f"[Group] {item['name']}"
            else:
                label = item["name"]
            loop_label = "infinite" if step["loop"] == 0 else f"x{step['loop']}"
            self.seq_listbox.insert(tk.END, f"{i}. {label} ({loop_label})")

    def move_step_up(self):
        sel = self.seq_listbox.curselection()
        if not sel or sel[0] == 0:
            return
        i = sel[0]
        self.sequence[i - 1], self.sequence[i] = self.sequence[i], self.sequence[i - 1]
        self._refresh_seq_listbox()
        self.seq_listbox.selection_set(i - 1)

    def move_step_down(self):
        sel = self.seq_listbox.curselection()
        if not sel or sel[0] == len(self.sequence) - 1:
            return
        i = sel[0]
        self.sequence[i + 1], self.sequence[i] = self.sequence[i], self.sequence[i + 1]
        self._refresh_seq_listbox()
        self.seq_listbox.selection_set(i + 1)

    def remove_step(self):
        sel = self.seq_listbox.curselection()
        if not sel:
            return
        del self.sequence[sel[0]]
        self._refresh_seq_listbox()

    # ----------------------------------------------------------- save/load
    def save_task_dialog(self):
        if not self.items:
            messagebox.showerror("Error", "Nothing to save yet - record at least one action first.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Task JSON", "*.json")],
                                             initialfile=f"{self.task_title}.json",
                                             title="Save Task")
        if not path:
            return
        try:
            task_loop = int(self.task_loop_var.get())
        except ValueError:
            task_loop = 1
        title = os.path.splitext(os.path.basename(path))[0]
        save_task(path, self.items, self.sequence, task_loop=task_loop, name=title,
                  default_delay_ms=self._get_default_delay_ms())
        self.task_title = title
        self._update_window_title()
        self.set_status(f"Task saved to {path}")

    def load_task_dialog(self):
        path = filedialog.askopenfilename(filetypes=[("Task JSON", "*.json")], title="Open Task")
        if not path:
            return
        try:
            items, sequence, task_loop, name, default_delay_ms = load_task(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Error", f"Failed to read task: {exc}")
            return
        self.items = items
        self._next_id = (max((it["id"] for it in self.items), default=0)) + 1
        self.sequence = sequence
        self.task_loop_var.set(str(task_loop))
        self.default_delay_value_var.set(str(default_delay_ms))
        self.default_delay_unit_var.set("ms")
        self.task_title = name or os.path.splitext(os.path.basename(path))[0]
        self._update_window_title()
        self._refresh_action_listbox()
        self._refresh_seq_listbox()
        self.set_status(f"Task loaded from {path}")

    # ------------------------------------------------------------- run task
    def _set_task_running(self, running):
        self._task_running = running
        state = "disabled" if running else "normal"
        self.btn_run_task.config(state=state)
        self.btn_start.config(state=state)
        self.btn_stop_task.config(state="normal" if running else "disabled")

    def run_task(self):
        if self._task_running:
            return
        if not self.sequence:
            messagebox.showerror("Error", "Task sequence is empty. Add a step first.")
            return
        try:
            task_loop = int(self.task_loop_var.get())
            if task_loop < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Error", "Repeat entire task must be a whole number >= 0.")
            return

        default_delay_ms = self._get_default_delay_ms()
        self._task_abort = False
        self._set_task_running(True)
        self.root.iconify()
        threading.Thread(target=self._run_task_thread, args=(list(self.sequence), task_loop, default_delay_ms),
                          daemon=True).start()

    def stop_task(self):
        self._task_abort = True
        if self._current_player:
            self._current_player.request_abort()

    def _run_item_once(self, item, default_delay_ms):
        """Play an action once, or play through a group's member actions once
        in order. Returns True if aborted."""
        if item["kind"] == "action":
            player = Player(item["events"])
            self._current_player = player
            return player.play(repeat=1)

        members = [self._find_item(mid) for mid in item.get("member_ids", [])]
        members = [m for m in members if m and m["kind"] == "action"]
        for i, member in enumerate(members, start=1):
            if self._task_abort:
                return True
            player = Player(member["events"])
            self._current_player = player
            if player.play(repeat=1):
                return True
            member_delay_ms = member.get("delay_ms")
            if member_delay_ms is None:
                member_delay_ms = default_delay_ms
            if i < len(members):
                time.sleep(member_delay_ms / 1000.0)
        return False

    def _run_task_thread(self, sequence, task_loop, default_delay_ms):
        task_round = 0
        while task_loop == 0 or task_round < task_loop:
            for step_i, step in enumerate(sequence, start=1):
                if self._task_abort:
                    break
                item = self._find_item(step["ref_id"])
                if not item:
                    continue
                delay_ms = item.get("delay_ms")
                if delay_ms is None:
                    delay_ms = default_delay_ms
                delay_seconds = delay_ms / 1000.0

                loop_count = 0
                while step["loop"] == 0 or loop_count < step["loop"]:
                    if self._task_abort:
                        break
                    task_label = f"{task_round + 1}/{task_loop}" if task_loop else f"{task_round + 1} (infinite)"
                    step_label = f"{step_i}/{len(sequence)}"
                    loop_label = f"{loop_count + 1}/{step['loop']}" if step["loop"] else f"{loop_count + 1} (infinite)"
                    self.root.after(0, self.set_status,
                                     f"Task {task_label} - Step {step_label} ({item['name']}) - Loop {loop_label}")
                    aborted = self._run_item_once(item, default_delay_ms)
                    loop_count += 1
                    if aborted:
                        self._task_abort = True
                        break
                    if step["loop"] == 0 or loop_count < step["loop"]:
                        time.sleep(delay_seconds)

                if not self._task_abort and step_i < len(sequence):
                    time.sleep(delay_seconds)

            task_round += 1
            if self._task_abort:
                break
            if task_loop == 0 or task_round < task_loop:
                time.sleep(TASK_ROUND_DELAY)

        self.root.after(0, self._task_run_done)

    def _task_run_done(self):
        self._current_player = None
        self._set_task_running(False)
        self.root.deiconify()
        self.root.lift()
        self.set_status("Task cancelled (ESC/Stop)." if self._task_abort else "Task finished.")


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
