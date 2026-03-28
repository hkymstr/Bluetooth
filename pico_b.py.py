"""
pico_b.py - Transmitter (BLE Peripheral)
Raspberry Pi Pico 2 W (RP2350)

Reads switches on SWITCH_PINS (internal pull-up, active-low, debounced).
Mirrors switch state to local LED outputs on LED_PINS.
Transmits full switch bitmask over BLE to the Central (receiver).

GPIO expansion: add entries to SWITCH_PINS and LED_PINS (must stay index-matched).
Bitmask encoding: 4-byte little-endian uint32, bit N = SWITCH_PINS[N] pressed.
Fail-safe: local LEDs retain last state on BLE disconnect.
"""

import aioble
import bluetooth
import asyncio
from machine import Pin

# ---------------------------------------------------------------------------
# BLE parameters
# ---------------------------------------------------------------------------
BLE_NAME                   = "Peripheral"
BLE_SVC_UUID               = bluetooth.UUID(0x181A)
BLE_CHARACTERISTIC_UUID    = bluetooth.UUID(0x2A6E)
BLE_APPEARANCE             = 0x0300
BLE_ADVERTISING_INTERVAL_MS = 2000

# ---------------------------------------------------------------------------
# GPIO config — extend both lists to add channels (must remain index-matched)
# ---------------------------------------------------------------------------
SWITCH_PINS = [0, 1]    # Input switches: pull-up, active-low
LED_PINS    = [16, 17]  # Local LED mirrors: HIGH when switch pressed

# Debounce: two samples this far apart must agree
DEBOUNCE_MS = 50

# ---------------------------------------------------------------------------
# GPIO setup
# ---------------------------------------------------------------------------
switches = [Pin(p, Pin.IN,  Pin.PULL_UP) for p in SWITCH_PINS]
leds     = [Pin(p, Pin.OUT)              for p in LED_PINS]
for led in leds:
    led.value(0)

# ---------------------------------------------------------------------------
# Shared state
# ---------------------------------------------------------------------------
_characteristic = None   # Set while a Central is connected
_force_resend   = False  # Set True on each new connection to push current state


# ---------------------------------------------------------------------------
# Switch monitoring task — runs forever
# ---------------------------------------------------------------------------
async def switch_task():
    """Poll switches, update LEDs, send BLE notification on state change."""
    global _characteristic, _force_resend

    prev_mask = -1   # Ensures send on first successful connection

    while True:
        # First sample
        s1 = [not sw.value() for sw in switches]
        await asyncio.sleep_ms(DEBOUNCE_MS)
        # Confirming sample — both must agree
        s2 = [not sw.value() for sw in switches]

        if s1 == s2:
            # Update local LED mirrors (retained on disconnect — no clear)
            for i, led in enumerate(leds):
                led.value(int(s2[i]))

            # Build bitmask: bit N = 1 if SWITCH_PINS[N] is pressed
            mask = sum(int(s2[i]) << i for i in range(len(s2)))

            if mask != prev_mask or _force_resend:
                prev_mask = mask
                _force_resend = False
                char = _characteristic
                if char is not None:
                    try:
                        char.write(mask.to_bytes(4, "little"), send_update=True)
                        cols = "  ".join(
                            f"GP{SWITCH_PINS[i]}={'1' if s2[i] else '0'}"
                            for i in range(len(s2))
                        )
                        print(f"TX: mask=0x{mask:08X}  {cols}")
                    except Exception as e:
                        print(f"TX error: {e}")

        await asyncio.sleep_ms(10)


# ---------------------------------------------------------------------------
# BLE peripheral task
# ---------------------------------------------------------------------------
async def run_peripheral_mode():
    """Advertise, accept connections, and handle reconnection."""
    global _characteristic

    # Build GATT service once — persists across reconnections
    ble_service = aioble.Service(BLE_SVC_UUID)
    characteristic = aioble.Characteristic(
        ble_service,
        BLE_CHARACTERISTIC_UUID,
        read=True,
        notify=True,
    )
    aioble.register_services(ble_service)

    # Pre-populate characteristic with current switch state so Central reads
    # a valid value immediately after subscribing (before any notify fires)
    def _sample_mask():
        s = [not sw.value() for sw in switches]
        return sum(int(s[i]) << i for i in range(len(s)))
    characteristic.write(_sample_mask().to_bytes(4, "little"))

    # Switch monitor runs independently, never stops
    asyncio.create_task(switch_task())

    print(f"Advertising as '{BLE_NAME}'")

    while True:
        async with await aioble.advertise(
            BLE_ADVERTISING_INTERVAL_MS,
            name=BLE_NAME,
            services=[BLE_SVC_UUID],
            appearance=BLE_APPEARANCE,
        ) as connection:
            print(f"Connected to {connection.device}")
            # Refresh stored value so Central's initial read is always current
            characteristic.write(_sample_mask().to_bytes(4, "little"))
            _characteristic = characteristic
            _force_resend   = True   # Also trigger a notify once Central subscribes

            await connection.disconnected()

            # Fail-safe: clear the characteristic reference but do NOT touch
            # LED outputs — they hold the last switch state until next change.
            _characteristic = None
            print("Disconnected – re-advertising (LEDs hold last state)...")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
async def main():
    await run_peripheral_mode()


asyncio.run(main())
