import json


def save_task(path, items, sequence, task_loop=1, name="", default_delay_ms=500):
    data = {
        "type": "task_recording",
        "name": name,
        "task_loop": task_loop,
        "default_delay_ms": default_delay_ms,
        "items": items,
        "sequence": sequence,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_task(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if "items" in data:
        items = data.get("items", [])
        sequence = data.get("sequence", [])
    else:
        # Migrate files saved before groups existed: bare actions + action_id.
        items = [{"kind": "action", **a} for a in data.get("actions", [])]
        sequence = [{"ref_id": s["action_id"], "loop": s["loop"]} for s in data.get("sequence", [])]

    task_loop = data.get("task_loop", 1)
    name = data.get("name", "")
    default_delay_ms = data.get("default_delay_ms", 500)
    return items, sequence, task_loop, name, default_delay_ms
