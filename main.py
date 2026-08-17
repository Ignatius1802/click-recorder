import argparse
import json
import os
import sys
import time

from dpi_fix import make_process_dpi_aware

make_process_dpi_aware()

from recorder import Recorder
from player import Player


def cmd_record(args):
    events = Recorder().record()
    with open(args.file, "w", encoding="utf-8") as f:
        json.dump(events, f, indent=2)
    print(f"Saved to {args.file}")


def cmd_play(args):
    with open(args.file, "r", encoding="utf-8") as f:
        events = json.load(f)
    print("Playback starts in 3 seconds... (focus the target application, ESC to cancel)")
    time.sleep(3)
    Player(events).play(repeat=args.repeat, delay_between=args.delay)


def main():
    parser = argparse.ArgumentParser(description="Record and replay mouse clicks & keyboard input")
    sub = parser.add_subparsers(dest="command", required=True)

    p_rec = sub.add_parser("record", help="Record mouse & keyboard actions (ESC to stop, F8 to pause/resume)")
    p_rec.add_argument("file", help="Output script file (JSON)")
    p_rec.set_defaults(func=cmd_record)

    p_play = sub.add_parser("play", help="Replay a recorded script")
    p_play.add_argument("file", help="Script file (JSON)")
    p_play.add_argument("--repeat", type=int, default=1, help="Repeat count (0 = infinite)")
    p_play.add_argument("--delay", type=float, default=1.0, help="Delay between repeats in seconds")
    p_play.set_defaults(func=cmd_play)

    args = parser.parse_args()
    args.func(args)


def _ask(prompt, default=None):
    raw = input(prompt).strip()
    return raw if raw else default


def interactive_mode():
    print("=== Click Recorder ===")
    while True:
        print("\n1. Record a new action")
        print("2. Replay a script")
        print("3. Exit")
        choice = _ask("Choose (1/2/3): ")

        if choice == "1":
            filename = _ask("Output filename [action.json]: ", "action.json")
            events = Recorder().record()
            with open(filename, "w", encoding="utf-8") as f:
                json.dump(events, f, indent=2)
            print(f"Saved to {filename}")

        elif choice == "2":
            filename = _ask("Script filename [action.json]: ", "action.json")
            if not os.path.exists(filename):
                print(f"File '{filename}' not found.")
                continue
            repeat = int(_ask("Repeat count (0 = infinite) [1]: ", "1"))
            delay = float(_ask("Delay between repeats in seconds [1.0]: ", "1.0"))
            with open(filename, "r", encoding="utf-8") as f:
                events = json.load(f)
            print("Playback starts in 3 seconds... (focus the target application, ESC to cancel)")
            time.sleep(3)
            Player(events).play(repeat=repeat, delay_between=delay)

        elif choice == "3":
            break

        else:
            print("Invalid choice.")


if __name__ == "__main__":
    try:
        if len(sys.argv) == 1:
            interactive_mode()
        else:
            main()
    except Exception as exc:
        print(f"Error: {exc}")
    finally:
        if len(sys.argv) == 1:
            input("\nPress Enter to close...")
