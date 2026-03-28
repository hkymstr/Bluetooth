"""
pico_a.py - Receiver (BLE Central)
Raspberry Pi Pico 2 W (RP2350)

Scans for and connects to the Peripheral (transmitter).
Mirrors received switch states to OUTPUT_PINS (symmetric: RX GP N = TX GP N).

Channel mode (per-channel, configured via config_tool.py on the PC):
  momentary  — output follows TX switch state in real time (default)
  latching   — output toggles on each switch press; retains state on release

Onboard LED (WL_GPIO0) status:
  Scanning (no device)  → 1 Hz blink
  Connecting/Connected  → Solid ON

Fail-safe: OUTPUT_PINS retain last driven state on BLE disconnect.
           Outputs are only updated when a new packet arrives.

GPIO expansion: extend OUTPUT_PINS to match transmitter SWITCH_PINS.
                Also update config_tool.py OUTPUT_PINS to match.
"""

import aioble
import bluetooth
import asyncio
import json
import os
from machine import Pin

# ---------------------------------------------------------------------------
# BLE parameters
# ---------------------------------------------------------------------------
PERIPHERAL_NAME         = "Peripheral"
BLE_SVC_UUID            = bluetooth.UUID(0x181A)
BLE_CHARACTERISTIC_UUID = bluetooth.UUID(0x2A6E)

# ---------------------------------------------------------------------------
# GPIO config — OUTPUT_PINS[i] mirrors transmitter SWITCH_PINS[i]
# ---------------------------------------------------------------------------
OUTPUT_PINS = [0, 1]   # GP0 = TX GP0, GP1 = TX GP1

outputs = [Pin(p, Pin.OUT, Pin.PULL_DOWN) for p in OUTPUT_PINS]
led     = Pin("LED", Pin.OUT)

# Initialise outputs LOW on power-up only
for out in outputs:
    out.value(0)
led.value(0)

# ---------------------------------------------------------------------------
# Channel mode config — loaded from config.json written by config_tool.py
# ---------------------------------------------------------------------------
def _load_config():
    """Read config.json; return dict mapping str(pin) → mode string."""
    try:
        with open("config.json") as f:
            return json.load(f)
    except Exception:
        return {}

_config = _load_config()

def _mode(pin_index):
    """Return 'momentary' or 'latching' for OUTPUT_PINS[pin_index]."""
    return _config.get(str(OUTPUT_PINS[pin_index]), "momentary")

# Latching state — one entry per output channel
_latch_state  = [False] * len(OUTPUT_PINS)
_prev_pressed = [False] * len(OUTPUT_PINS)

# ---------------------------------------------------------------------------
# Connection state: "scanning" | "connecting" | "connected"
# LED behaviour: scanning → 1 Hz blink; connecting/connected → solid
# ---------------------------------------------------------------------------
_state = "scanning"


# ---------------------------------------------------------------------------
# LED status task — runs forever
# ---------------------------------------------------------------------------
async def led_task():
    """Solid while connecting or connected; 1 Hz blink while scanning."""
    while True:
        if _state in ("connecting", "connected"):
            led.value(1)
            await asyncio.sleep_ms(100)
        else:
            led.toggle()
            await asyncio.sleep_ms(500)   # 500 ms on / 500 ms off = 1 Hz


# ---------------------------------------------------------------------------
# BLE scan helper
# ---------------------------------------------------------------------------
async def ble_scan():
    """Scan for the Peripheral. Returns ScanResult or None."""
    global _state
    print(f"Scanning for '{PERIPHERAL_NAME}'...")
    async with aioble.scan(5000, interval_us=30000, window_us=30000, active=True) as scanner:
        async for result in scanner:
            if result.name() == PERIPHERAL_NAME and BLE_SVC_UUID in result.services():
                print(f"Found '{result.name()}' — connecting...")
                _state = "connecting"   # LED goes solid immediately
                return result
    return None


# ---------------------------------------------------------------------------
# Output driver
# ---------------------------------------------------------------------------
def _drive_outputs(mask, initial=False):
    """
    Decode 4-byte little-endian bitmask and drive outputs per channel mode.

    initial=True: sync prev_pressed without triggering latch toggles.
                  Used on the first read after connecting so a switch that
                  is already held does not immediately toggle a latched channel.
    """
    global _latch_state, _prev_pressed

    for i, out in enumerate(outputs):
        pressed = bool((mask >> i) & 1)
        if _mode(i) == "latching":
            if not initial and pressed and not _prev_pressed[i]:
                _latch_state[i] = not _latch_state[i]
            out.value(int(_latch_state[i]))
        else:
            out.value(int(pressed))
        _prev_pressed[i] = pressed

    mode_tags = ["L" if _mode(i) == "latching" else "M" for i in range(len(outputs))]
    cols = "  ".join(
        f"GP{OUTPUT_PINS[i]}={'1' if outputs[i].value() else '0'}({mode_tags[i]})"
        for i in range(len(outputs))
    )
    print(f"RX: mask=0x{mask:08X}  {cols}")


def apply_state(data, initial=False):
    """Decode bytes payload and call _drive_outputs."""
    _drive_outputs(int.from_bytes(data, "little"), initial=initial)


# ---------------------------------------------------------------------------
# BLE central task
# ---------------------------------------------------------------------------
async def run_central_mode():
    """Scan → connect → receive notifications → reconnect loop."""
    global _state

    while True:
        device = await ble_scan()
        if device is None:
            print("No device found – retrying...")
            _state = "scanning"
            continue

        try:
            connection = await device.device.connect()
        except asyncio.TimeoutError:
            print("Connection timeout – retrying...")
            _state = "scanning"
            continue

        async with connection:
            # Allow peripheral GATT table to be ready
            await asyncio.sleep_ms(500)

            try:
                service = await connection.service(BLE_SVC_UUID)
                if service is None:
                    print("Service not found – retrying...")
                    _state = "scanning"
                    continue
                characteristic = await service.characteristic(BLE_CHARACTERISTIC_UUID)
                if characteristic is None:
                    print("Characteristic not found – retrying...")
                    _state = "scanning"
                    continue
                await characteristic.subscribe(notify=True)
                # Read current value immediately — catches state before first notify.
                # Pass initial=True so a held switch does not trigger a latch toggle.
                try:
                    initial = await characteristic.read()
                    if initial:
                        apply_state(initial, initial=True)
                except Exception:
                    pass  # Non-fatal; first notify will sync state
            except (asyncio.TimeoutError, AttributeError) as e:
                print(f"Service discovery failed: {e}")
                _state = "scanning"
                continue
            except Exception as e:
                print(f"Unexpected discovery error: {e}")
                _state = "scanning"
                continue

            _state = "connected"
            # Print active config on connection so user can verify modes
            modes = ", ".join(
                f"GP{OUTPUT_PINS[i]}={'latching' if _mode(i)=='latching' else 'momentary'}"
                for i in range(len(OUTPUT_PINS))
            )
            print(f"Connected – receiving switch states  [{modes}]")

            try:
                while connection.is_connected():
                    data = await characteristic.notified()
                    if data:
                        apply_state(data)
            except Exception as e:
                print(f"Receive error: {e}")

            # Fail-safe: do NOT clear outputs — hold last driven state
            _state = "scanning"
            print("Disconnected – outputs held, scanning again...")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
async def main():
    # Print loaded config so it's visible in Thonny/serial on boot
    modes = ", ".join(
        f"GP{OUTPUT_PINS[i]}={'latching' if _mode(i)=='latching' else 'momentary'}"
        for i in range(len(OUTPUT_PINS))
    )
    print(f"Boot config: {modes}")

    await asyncio.gather(
        asyncio.create_task(led_task()),
        asyncio.create_task(run_central_mode()),
    )


asyncio.run(main())
