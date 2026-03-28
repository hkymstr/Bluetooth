"""
pico_a.py - Receiver (BLE Central)
Raspberry Pi Pico 2 W (RP2350)

Scans for and connects to the Peripheral (transmitter).
Mirrors received switch states to OUTPUT_PINS (symmetric: RX GP N = TX GP N).

Onboard LED (WL_GPIO0) status:
  Scanning (no device)  → 1 Hz blink
  Connecting/Connected  → Solid ON

Fail-safe: OUTPUT_PINS retain last received state on BLE disconnect.
           Outputs are only updated when a new packet arrives.

GPIO expansion: extend OUTPUT_PINS to match transmitter SWITCH_PINS.
"""

import aioble
import bluetooth
import asyncio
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
            await asyncio.sleep_ms(100)   # Re-check frequently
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
# Output helper
# ---------------------------------------------------------------------------
def apply_state(data):
    """Decode 4-byte little-endian bitmask and drive outputs."""
    mask = int.from_bytes(data, "little")
    for i, out in enumerate(outputs):
        out.value(1 if (mask >> i) & 1 else 0)
    cols = "  ".join(
        f"GP{OUTPUT_PINS[i]}={'1' if (mask >> i) & 1 else '0'}"
        for i in range(len(outputs))
    )
    print(f"RX: mask=0x{mask:08X}  {cols}")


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
                # Read current value immediately — catches state before first notify
                try:
                    initial = await characteristic.read()
                    if initial:
                        apply_state(initial)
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
            print("Connected – receiving switch states")

            try:
                while connection.is_connected():
                    data = await characteristic.notified()
                    if data:
                        apply_state(data)
            except Exception as e:
                print(f"Receive error: {e}")

            # Fail-safe: do NOT clear outputs — hold last received state
            _state = "scanning"
            print("Disconnected – outputs held, scanning again...")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
async def main():
    await asyncio.gather(
        asyncio.create_task(led_task()),
        asyncio.create_task(run_central_mode()),
    )


asyncio.run(main())
