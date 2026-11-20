"""Voice message -> text.

There is no built-in recogniser yet: the one built into macOS refuses to run from a
background program. Set "transcribe_cmd" in ~/.sofia/config.json to your own command,
e.g. ["my-tool", "{file}"]; it must print the text. Without it Sofia asks for text.
"""
import subprocess


def transcribe(cfg, audio_path):
    """Returns the recognised text, or None when it could not be recognised."""
    custom = cfg.get("transcribe_cmd")
    if not custom:
        return None
    cmd = [part.replace("{file}", audio_path) for part in custom]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (done.stdout or "").strip()
    return text if done.returncode == 0 and text else None
