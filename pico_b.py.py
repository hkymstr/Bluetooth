"""
pico_b.py - Transmitter (BLE Peripheral)
Raspberry Pi Pico 2 W (RP2350)

Reads switches on GP0/GP1 (internal pull-up, active-low, debounced).
Mirrors switch state to LED outputs on GP16/GP17.
Transmits switch state over BLE to the Central (receiver).
"""

import aioble
import bluetooth
import asyncio
from machine import Pin

# ---------------------------------------------------------------------------
# BLE parameters
# ---------------------------------------------------------------------------
BLE_NAME = "Peripheral"
BLE_SVC_UUID = bluetooth.UUID(0x181A)
BLE_CHARACTERISTIC_UUID = bluetooth.UUID(0x2A6E)
BLE_APPEARANCE = 0x0300
BLE_ADVERTISING_INTERVAL_MS = 2000

# ---------------------------------------------------------------------------
# GPIO setup
# ---------------------------------------------------------------------------
sw0 = Pin(0, Pin.IN, Pin.PULL_UP)   # Switch 0 – active-low
sw1 = Pin(1, Pin.IN, Pin.PULL_UP)   # Switch 1 – active-low
led0 = Pin(16, Pin.OUT)              # LED mirrors SW0
led1 = Pin(17, Pin.OUT)              # LED mirrors SW1
led0.value(0)
led1.value(0)

# ---------------------------------------------------------------------------
# Debounce config
# ---------------------------------------------------------------------------
DEBOUNCE_MS = 50

# ---------------------------------------------------------------------------
# Shared state (asyncio is single-threaded; no locking needed)
# ---------------------------------------------------------------------------
_characteristic = None   # Set to the aioble Characteristic when connected

# ---------------------------------------------------------------------------
# Switch monitoring task – runs forever
# ---------------------------------------------------------------------------
async def switch_task():
    """Poll switches, update LEDs, and send BLE notification on state change."""
    global _characteristic

    prev_encoded = -1  # Force a send on first loop

    while True:
        # First read
        r0 = not sw0.value()   # True = pressed (active-low)
        r1 = not sw1.value()

        await asyncio.sleep_ms(DEBOUNCE_MS)

        # Second read – must match first to be accepted
        c0 = not sw0.value()
        c1 = not sw1.value()

        if r0 == c0 and r1 == c1:
            # Update LED outputs
            led0.value(int(c0))
            led1.value(int(c1))

            # Encode both switch states into one byte: bit0=SW0, bit1=SW1
            encoded = int(c0) | (int(c1) << 1)

            if encoded != prev_encoded:
                prev_encoded = encoded
                char = _characteristic   # Local ref – safe in single-threaded asyncio
                if char is not None:
                    try:
                        char.write(bytes([encoded]), send_update=True)
                        print(f"TX: SW0={c0}, SW1={c1}  (0x{encoded:02X})")
                    except Exception as e:
                        print(f"TX error: {e}")

        await asyncio.sleep_ms(10)


# ---------------------------------------------------------------------------
# BLE peripheral task
# ---------------------------------------------------------------------------
async def run_peripheral_mode():
    """Advertise, accept connections, and handle reconnection."""
    global _characteristic

    # Build GATT service (done once; persists across connections)
    ble_service = aioble.Service(BLE_SVC_UUID)
    characteristic = aioble.Characteristic(
        ble_service,
        BLE_CHARACTERISTIC_UUID,
        read=True,
        notify=True,
    )
    aioble.register_services(ble_service)

    # Start the switch monitor in the background (never stops)
    asyncio.create_task(switch_task())

    print(f"Advertising as '{BLE_NAME}'")

    while True:
        # Advertise until a Central connects
        async with await aioble.advertise(
            BLE_ADVERTISING_INTERVAL_MS,
            name=BLE_NAME,
            services=[BLE_SVC_UUID],
            appearance=BLE_APPEARANCE,
        ) as connection:
            print(f"Connected to {connection.device}")
            _characteristic = characteristic

            # Wait here until the Central disconnects
            await connection.disconnected()
            _characteristic = None
            print("Disconnected – re-advertising...")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
async def main():
    await run_peripheral_mode()


asyncio.run(main())
