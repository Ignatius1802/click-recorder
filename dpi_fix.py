import sys


def make_process_dpi_aware():
    """Without this, on screens with Windows display scaling (125%/150%/etc),
    the coordinates captured by the low-level mouse hook (used while
    recording) differ from the coordinates used to move the cursor (used
    during playback), because Windows applies DPI virtualization to
    processes that aren't "DPI-aware". Effect: click positions drift during
    replay, usually more the farther they are from (0,0). Must be called
    before any window/listener is created."""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
