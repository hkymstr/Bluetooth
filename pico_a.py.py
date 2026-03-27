"""
pico_a.py - Receiver (BLE Central)
Raspberry Pi Pico 2 W (RP2350)

Scans for and connects to the Peripheral (transmitter).
Onboard LED (WL_GPIO0): solid when connected, 1 Hz flash when disconnected.
Mirrors received switch states to GP0/GP1 outputs (internal pull-down, active-high).
"""

import aioble
import bluetooth
import asyncio
from machine import Pin

# ---------------------------------------------------------------------------
# BLE parameters
# ---------------------------------------------------------------------------
PERIPHERAL_NAME = "Peripheral"
BLE_SVC_UUID = bluetooth.UUID(0x181A)
BLE_CHARACTERISTIC_UUID = bluetooth.UUID(0x2A6E)

# ---------------------------------------------------------------------------
# GPIO setup
# ---------------------------------------------------------------------------
out0 = Pin(0, Pin.OUT, Pin.PULL_DOWN)   # Mirrors transmitter SW0
out1 = Pin(1, Pin.OUT, Pin.PULL_DOWN)   # Mirrors transmitter SW1
led  = Pin("LED", Pin.OUT)               # Onboard LED – WL_GPIO0
out0.value(0)
out1.value(0)
led.value(0)

# ---------------------------------------------------------------------------
# Shared connection state
# ---------------------------------------------------------------------------
_connected = False


# ---------------------------------------------------------------------------
# LED status task – runs forever
# ---------------------------------------------------------------------------
async def led_task():
    """Solid when connected; 1 Hz blink when disconnected."""
    while True:
        if _connected:
            led.value(1)
            await asyncio.sleep_ms(100)   # Re-check often so we react quickly
        else:
            led.toggle()
            await asyncio.sleep_ms(500)   # 500 ms on / 500 ms off = 1 Hz


# ---------------------------------------------------------------------------
# BLE scan helper
# ---------------------------------------------------------------------------
async def ble_scan():
    """Scan for the Peripheral and return its ScanResult, or None."""
    print(f"Scanning for '{PERIPHERAL_NAME}'...")
    async with aioble.scan(5000, interval_us=30000, window_us=30000, active=True) as scanner:
        async for result in scanner:
            if result.name() == PERIPHERAL_NAME and BLE_SVC_UUID in result.services():
                print(f"Found '{result.name()}'")
                return result
    return None


# ---------------------------------------------------------------------------
# BLE central task
# ---------------------------------------------------------------------------
async def run_central_mode():
    """Connect to the Peripheral, receive switch-state notifications."""
    global _connected

    while True:
        device = await ble_scan()
        if device is None:
            print("No device found – retrying...")
            continue

        try:
            connection = await device.device.connect()
        except asyncio.TimeoutError:
            print("Connection timeout – retrying...")
            continue

        async with connection:
            # Small delay so the peripheral GATT table is ready
            await asyncio.sleep_ms(500)

            # Discover service and characteristic
            try:
                service = await connection.service(BLE_SVC_UUID)
                if service is None:
                    print("Service not found – retrying...")
                    continue
                characteristic = await service.characteristic(BLE_CHARACTERISTIC_UUID)
                if characteristic is None:
                    print("Characteristic not found – retrying...")
                    continue
                await characteristic.subscribe(notify=True)
            except (asyncio.TimeoutError, AttributeError) as e:
                print(f"Service discovery failed: {e}")
                continue
            except Exception as e:
                print(f"Unexpected error during discovery: {e}")
                continue

            _connected = True
            print("Connected – receiving switch states")

            # Receive notifications until the connection drops
            try:
                while connection.is_connected():
                    data = await characteristic.notified()
                    if data:
                        state = data[0]
                        sw0 = bool(state & 0x01)   # bit 0 = SW0
                        sw1 = bool(state & 0x02)   # bit 1 = SW1
                        out0.value(int(sw0))
                        out1.value(int(sw1))
                        print(f"RX: SW0={sw0}, SW1={sw1}  (0x{state:02X})")
            except Exception as e:
                print(f"Receive error: {e}")

            # Clean up on disconnect
            _connected = False
            out0.value(0)
            out1.value(0)
            print("Disconnected – scanning again...")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
async def main():
    await asyncio.gather(
        asyncio.create_task(led_task()),
        asyncio.create_task(run_central_mode()),
    )


asyncio.run(main())
