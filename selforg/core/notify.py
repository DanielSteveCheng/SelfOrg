"""Desktop notifications (Windows toast / macOS Notification Center / Linux notify-send).

No extra installs: Windows uses PowerShell's built-in WinRT toast API, shown under
the "Windows PowerShell" app name (apps need a registered ID to show their own name).
Never raises: returns False if the notification couldn't be shown.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from xml.sax.saxutils import escape

_PS_APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"


def send(title: str, message: str) -> bool:
    try:
        if os.name == "nt":
            return _windows(title, message)
        if sys.platform == "darwin":
            script = f'display notification {_quote(message)} with title {_quote(title)}'
            return subprocess.run(["osascript", "-e", script], capture_output=True, timeout=10).returncode == 0
        if shutil.which("notify-send"):
            return subprocess.run(["notify-send", title, message], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _windows(title: str, message: str) -> bool:
    xml = (f"<toast><visual><binding template='ToastGeneric'><text>{escape(title)}</text>"
           f"<text>{escape(message)}</text></binding></visual></toast>")
    script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml($env:SELFORG_TOAST);"
        "$t = New-Object Windows.UI.Notifications.ToastNotification $x;"
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{_PS_APP_ID}').Show($t)"
    )
    env = dict(os.environ, SELFORG_TOAST=xml)  # passed by env var, so no quoting problems
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                            capture_output=True, timeout=20, env=env,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return result.returncode == 0 and not result.stderr.strip()
