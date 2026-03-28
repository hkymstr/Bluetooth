"""
config_tool.py - Receiver Channel Configuration Tool
Run on the PC: python config_tool.py

Connects to the receiver Pico (COM5) via mpremote, reads the current
config.json from the board, lets you toggle each channel between
momentary and latching, then saves the config and resets the board.

  momentary  — output follows the transmitter switch state in real time
  latching   — output toggles on each switch press (retains state on release)

IMPORTANT: OUTPUT_PINS must match pico_a.py OUTPUT_PINS.
"""

import json
import os
import subprocess
import sys
import tempfile

# ---------------------------------------------------------------------------
# Configuration — keep OUTPUT_PINS in sync with pico_a.py
# ---------------------------------------------------------------------------
RECEIVER_PORT = "COM5"
OUTPUT_PINS   = [0, 1]

VALID_MODES   = ("momentary", "latching")

# ---------------------------------------------------------------------------
# Pico I/O helpers (all via mpremote)
# ---------------------------------------------------------------------------

def _run_mpremote(*args, timeout=10):
    """Run an mpremote command and return (returncode, stdout, stderr)."""
    cmd = ["python", "-m", "mpremote", "connect", RECEIVER_PORT] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def read_config():
    """Read config.json from the Pico. Returns dict; defaults to all-momentary."""
    script = (
        "try:\n"
        "    import json\n"
        "    f = open('config.json')\n"
        "    print(f.read())\n"
        "    f.close()\n"
        "except Exception:\n"
        "    print('{}')\n"
    )
    tmp = _write_tempfile(script, suffix=".py")
    try:
        rc, out, err = _run_mpremote("run", tmp)
        if rc == 0 and out.strip():
            try:
                return json.loads(out.strip())
            except json.JSONDecodeError:
                pass
    finally:
        os.unlink(tmp)

    return {str(p): "momentary" for p in OUTPUT_PINS}


def write_config(config):
    """Write config dict to config.json on the Pico. Returns True on success."""
    payload = json.dumps(config, indent=2)
    tmp = _write_tempfile(payload, suffix=".json")
    try:
        rc, out, err = _run_mpremote("fs", "cp", tmp, ":config.json")
        return rc == 0
    finally:
        os.unlink(tmp)


def reset_board():
    """Soft-reset the Pico."""
    _run_mpremote("reset")


def _write_tempfile(content, suffix=""):
    """Write content to a temp file and return its path."""
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "w") as f:
        f.write(content)
    return path


# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------
_MODE_LABEL = {
    "momentary": "momentary  (follows switch in real time)",
    "latching":  "latching   (toggles on each press)",
}

def _print_table(config, dirty_pins):
    """Print the current channel table."""
    print()
    print(f"  {'No.':<5}{'GPIO':<8}{'Mode':<12}{'Description'}")
    print(f"  {'-'*5}{'-'*8}{'-'*12}{'-'*38}")
    for i, pin in enumerate(OUTPUT_PINS):
        mode  = config.get(str(pin), "momentary")
        dirty = " *" if pin in dirty_pins else ""
        label = _MODE_LABEL.get(mode, mode)
        print(f"  [{i}]  GP{pin:<5} {mode:<12}{label}{dirty}")
    if dirty_pins:
        print()
        print("  * unsaved change")


def _print_help():
    print()
    print("  Commands:")
    print("    t <n>   Toggle channel n  (e.g.  t 0  or  t 1)")
    print("    s       Save to board and reset")
    print("    q       Quit without saving")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    print("=" * 55)
    print("  Receiver Channel Config Tool")
    print(f"  Board: {RECEIVER_PORT}   Channels: {len(OUTPUT_PINS)}")
    print("=" * 55)

    print(f"\nReading config from {RECEIVER_PORT}...", end=" ", flush=True)
    try:
        config = read_config()
        print("OK")
    except Exception as e:
        print(f"\nERROR: could not connect to {RECEIVER_PORT}: {e}")
        print("Is the receiver board plugged in and not open in Thonny?")
        sys.exit(1)

    # Ensure every pin has an entry
    for pin in OUTPUT_PINS:
        config.setdefault(str(pin), "momentary")

    dirty_pins = set()

    _print_table(config, dirty_pins)
    _print_help()

    while True:
        try:
            raw = input("\nCommand: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nAborted.")
            sys.exit(0)

        parts = raw.lower().split()
        if not parts:
            continue

        cmd = parts[0]

        # ---- toggle ----
        if cmd == "t":
            if len(parts) != 2:
                print("  Usage: t <channel>  e.g. t 0")
                continue
            try:
                idx = int(parts[1])
            except ValueError:
                print("  Channel must be a number.")
                continue
            if idx < 0 or idx >= len(OUTPUT_PINS):
                print(f"  Channel must be 0–{len(OUTPUT_PINS)-1}.")
                continue

            pin  = OUTPUT_PINS[idx]
            cur  = config.get(str(pin), "momentary")
            nxt  = "latching" if cur == "momentary" else "momentary"
            config[str(pin)] = nxt
            dirty_pins.add(pin)
            print(f"  GP{pin}: {cur} -> {nxt}")
            _print_table(config, dirty_pins)

        # ---- save ----
        elif cmd == "s":
            if not dirty_pins:
                print("  Nothing changed.")
                continue
            print(f"\n  Saving config to {RECEIVER_PORT}...", end=" ", flush=True)
            try:
                ok = write_config(config)
            except Exception as e:
                print(f"\n  ERROR: {e}")
                continue
            if not ok:
                print("FAILED (mpremote error)")
                continue
            print("OK")
            print("  Resetting board...", end=" ", flush=True)
            try:
                reset_board()
                print("OK")
            except Exception as e:
                print(f"WARNING: reset failed ({e}) — power-cycle the board manually.")
            dirty_pins.clear()
            print("\n  Config saved. Board is restarting.")
            print("  New settings take effect immediately on reconnect.\n")
            break

        # ---- quit ----
        elif cmd == "q":
            if dirty_pins:
                confirm = input("  Unsaved changes. Quit anyway? [y/N]: ").strip().lower()
                if confirm != "y":
                    continue
            print("  Quit.")
            break

        else:
            print(f"  Unknown command '{cmd}'.")
            _print_help()


if __name__ == "__main__":
    main()
