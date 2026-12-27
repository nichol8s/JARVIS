import time
import psutil


def extra(cmd):
    if cmd in ("uptime", "how long has my laptop been on", "system uptime"):
        hours, mins = divmod(int((time.time() - psutil.boot_time()) / 60), 60)
        return f"Up for {hours} hours and {mins} minutes."
    if cmd in ("network status", "am i online", "network"):
        links = [
            key
            for key, val in psutil.net_if_stats().items()
            if val.isup and "loopback" not in key.lower()
        ]
        return (
            "Active network interfaces: "
            + (", ".join(links) or "none")
            + ". Internet reachability untested."
        )
    if cmd in (
        "running apps",
        "running applications",
        "what applications are running",
        "what's using memory",
        "what's using the most memory",
        "what is using memory",
    ):
        apps = sorted(
            (
                (p.info["memory_info"].rss, p.info["name"])
                for p in psutil.process_iter(["memory_info", "name"])
                if p.info["memory_info"] and p.info["name"]
            ),
            reverse=True,
        )
        return "Largest processes · " + ", ".join(
            f"{name} {size // 2**20} MiB" for size, name in apps[:5]
        )
    if cmd in ("power status", "how much battery is left", "is my laptop charging"):
        b = psutil.sensors_battery()
        return (
            (
                "Battery %.0f%% · " % b.percent
                + ("plugged in" if b.power_plugged else "on battery")
            )
            if b
            else "No battery detected."
        )
    if cmd in (
        "volume",
        "system volume",
        "what's my volume",
        "microphone status",
        "is my microphone muted",
    ):
        import pythoncom

        pythoncom.CoInitialize()
        try:
            from pycaw.pycaw import AudioUtilities

            device = (
                AudioUtilities.CreateDevice(AudioUtilities.GetMicrophone())
                if "microphone" in cmd
                else AudioUtilities.GetSpeakers()
            )
            endpoint = device.EndpointVolume
            return (
                f"{device.FriendlyName} · {endpoint.GetMasterVolumeLevelScalar():.0%} · "
                + ("muted" if endpoint.GetMute() else "unmuted")
            )
        except Exception:
            return "Windows couldn't report that audio endpoint."
        finally:
            pythoncom.CoUninitialize()
    if cmd in ("gpu", "gpu info", "gpu information", "what gpu do i have"):
        import win32api

        return win32api.EnumDisplayDevices(None, 0).DeviceString


def set_mute(action):
    import pythoncom
    from pycaw.pycaw import AudioUtilities
    from tools.registry import Refused

    pythoncom.CoInitialize()
    try:
        endpoint = AudioUtilities.GetSpeakers().EndpointVolume
        desired = action == "mute"
        endpoint.SetMute(int(desired), None)
        if bool(endpoint.GetMute()) != desired:
            raise Refused("Could not verify the system mute state.")
        return "Audio muted." if desired else "Audio unmuted."
    finally:
        pythoncom.CoUninitialize()


def adjust_volume(direction):
    import pythoncom
    from pycaw.pycaw import AudioUtilities
    from tools.registry import Refused

    pythoncom.CoInitialize()
    try:
        endpoint = AudioUtilities.GetSpeakers().EndpointVolume
        initial = endpoint.GetMasterVolumeLevelScalar()
        target = min(1.0, max(0.0, initial + (0.05 if direction == "up" else -0.05)))
        endpoint.SetMasterVolumeLevelScalar(target, None)
        actual = endpoint.GetMasterVolumeLevelScalar()
        if abs(actual - target) > 0.015:
            raise Refused("Windows could not verify the new volume.")
        return f"System volume {actual:.0%}."
    finally:
        pythoncom.CoUninitialize()


