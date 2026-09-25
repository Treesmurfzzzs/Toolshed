"""Run a PowerShell snippet from a skill and get JSON back. Windows only; stdlib.

- The script is passed with -EncodedCommand (base64 UTF-16LE), so no cmd.exe or
  argv quoting is involved at all.
- Values from requests must go through quote(): a PowerShell single-quoted
  literal, where the only special character is ' (doubled). Never interpolate
  a raw request value into a script.
- The snippet should write one JSON document (ConvertTo-Json -Compress). A
  PowerShell exception comes back as error = {"id": FullyQualifiedErrorId,
  "message": ...} instead of text on stderr.
"""
import base64
import json
import os
import subprocess

NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
PRELUDE = "$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'; " \
          "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
CATCH = " } catch { [Console]::Out.Write((ConvertTo-Json -Compress -InputObject @{__error = $true; " \
        "id = [string]$_.FullyQualifiedErrorId; message = [string]$_.Exception.Message})) }"


def available():
    return os.name == "nt"


def quote(value):
    """A PowerShell single-quoted string literal for any value."""
    return "'" + str(value).replace("'", "''") + "'"


def run(script, timeout=60):
    """(data, error): data is the parsed JSON the script wrote; error a dict or None."""
    wrapped = PRELUDE + "try { " + script + CATCH
    encoded = base64.b64encode(wrapped.encode("utf-16-le")).decode("ascii")
    try:
        proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                              capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              creationflags=NO_WINDOW if available() else 0)
    except FileNotFoundError:
        return None, {"id": "PowerShellNotFound", "message": "powershell.exe not found"}
    except subprocess.TimeoutExpired:
        return None, {"id": "Timeout", "message": f"PowerShell did not finish within {timeout}s"}
    out = proc.stdout.decode("utf-8", errors="replace").strip()
    if not out:
        if proc.returncode:
            detail = proc.stderr.decode("utf-8", errors="replace").strip()
            return None, {"id": "PowerShellFailed", "message": detail[-2000:] or f"exit {proc.returncode}"}
        return None, None
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return None, {"id": "BadOutput", "message": out[-2000:]}
    if isinstance(data, dict) and data.get("__error"):
        return None, {"id": data.get("id", ""), "message": data.get("message", "")}
    return data, None


def access_denied(error):
    """Does this PowerShell error mean 'you need to be elevated / not allowed'?"""
    text = f"{error.get('id', '')} {error.get('message', '')}".lower()
    return any(s in text for s in ("access is denied", "unauthorized", "cannot open", "0x80070005",
                                   "permissiondenied", "requires elevation"))
