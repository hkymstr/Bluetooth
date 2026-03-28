# BLE Switch State Relay — System Specification

## Overview

Two Raspberry Pi Pico 2 W (RP2350) units communicate over Bluetooth Low Energy (BLE).
The **Transmitter** (pico_b.py) reads physical switches, drives local LED indicators, and broadcasts switch state.
The **Receiver** (pico_a.py) mirrors the switch state to its own GPIO outputs and indicates link status via the onboard LED.

---

## Hardware

| Item | Value |
|------|-------|
| MCU | RP2350 (Raspberry Pi Pico 2 W) |
| Language | MicroPython |
| IDE | Thonny |
| Radio | CYW43439 (BLE 5.2 via aioble) |
| Transmitter COM port | COM3 |
| Receiver COM port | COM5 |

---

## Transmitter (pico_b.py) — BLE Peripheral

### Switch Inputs

| GPIO | Direction | Pull | Active State |
|------|-----------|------|--------------|
| GP0  | IN        | Pull-up (internal) | LOW (pressed) |
| GP1  | IN        | Pull-up (internal) | LOW (pressed) |

- Switches are normally open, pulled to GND when pressed.
- Software debounce: two samples taken 50 ms apart must agree before state is accepted.

### LED Outputs (local switch mirror)

| GPIO | Mirrors |
|------|---------|
| GP16 | GP0 switch state |
| GP17 | GP1 switch state |

- Output HIGH (3.3 V) when the corresponding switch is pressed.
- Output LOW when switch is released.
- **Fail-safe:** outputs retain their last state when BLE link is lost (no zeroing on disconnect).

### GPIO Expansion

`SWITCH_PINS` and `LED_PINS` are Python lists. To add more channels, append to both lists (they must remain index-matched). The bitmask encoding supports up to 32 channels (4-byte little-endian integer).

```python
SWITCH_PINS = [0, 1]    # extend as needed, e.g. [0, 1, 2, 3]
LED_PINS    = [16, 17]  # must match length of SWITCH_PINS
```

### BLE Role

- Role: **Peripheral** (advertises, accepts connections)
- Device name: `"Peripheral"`
- Advertising interval: 2000 ms
- Service UUID: `0x181A`
- Characteristic UUID: `0x2A6E` (Notify + Read)

### BLE Packet Format

Switch state is encoded as a **4-byte little-endian unsigned integer** bitmask:

| Bit | Meaning |
|-----|---------|
| 0   | GP0 pressed (1 = pressed) |
| 1   | GP1 pressed (1 = pressed) |
| 2–31 | Reserved for future channels |

A notification is sent only when state changes.

---

## Receiver (pico_a.py) — BLE Central

### GPIO Outputs

| GPIO | Mirrors TX |
|------|-----------|
| GP0  | TX GP0 switch state |
| GP1  | TX GP1 switch state |

- Pull-down (internal) — output LOW when switch not pressed.
- Output HIGH (3.3 V) when the corresponding transmitter switch is pressed.
- **Symmetric mapping:** RX GP*n* always mirrors TX GP*n*.
- **Fail-safe:** outputs retain last received state when BLE link is lost. State is NOT cleared on disconnect. Outputs are only updated when a new packet arrives.

### GPIO Expansion

```python
OUTPUT_PINS = [0, 1]    # extend to match transmitter SWITCH_PINS
```

### Status LED (WL_GPIO0 / onboard LED)

| State | LED Behaviour |
|-------|---------------|
| Scanning (no device found) | 1 Hz blink (500 ms on / 500 ms off) |
| Connecting (device found, establishing link) | Solid ON |
| Connected | Solid ON |
| Disconnected (reverts to scanning) | 1 Hz blink |

### BLE Role

- Role: **Central** (scans, initiates connections)
- Scans for a peripheral advertising the name `"Peripheral"` with service UUID `0x181A`
- Scan window: 5000 ms per attempt
- Reconnects automatically and indefinitely after any disconnect

---

## BLE Protocol Summary

```
Transmitter (Peripheral)          Receiver (Central)
     |                                    |
     |<------- BLE scan ------------------|
     |-------- ADV (name, svc UUID) ----->|
     |<------- Connect request -----------|
     |-------- GATT discovery ----------->|
     |<------- Subscribe (notify) --------|
     |                                    |
     |--- Notify: [byte0,1,2,3] --------->|  (on every state change)
     |                                    |
     |-------- Disconnect ----------------|
     |         (re-advertise)             |  (re-scan, outputs held)
```

---

## Fail-Safe Behaviour

| Event | Transmitter | Receiver |
|-------|-------------|----------|
| BLE disconnect | Local LEDs (GP16/GP17) hold last state | GP0/GP1 outputs hold last received state |
| BLE reconnect | Sends current switch state immediately | Outputs update on first new packet |
| No initial connection | Local LEDs follow live switch reads | Outputs stay LOW (initialised) |

---

## File Layout

| File | Purpose |
|------|---------|
| `pico_b.py.py` | Transmitter source (flash to COM3 as `main.py`) |
| `pico_a.py.py` | Receiver source (flash to COM5 as `main.py`) |
| `monitor.py` | PC-side serial monitor for both boards simultaneously |
| `sim_sw0.py` | GPIO self-test for transmitter hardware |
| `spec.md` | This document |
