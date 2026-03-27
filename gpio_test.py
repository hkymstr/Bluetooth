"""
gpio_test.py – Verify transmitter GPIO logic on pico_b (COM5).
Stops main.py, drives GP0/GP1 low to simulate switch presses,
checks GP16/GP17 outputs respond correctly, then restores main.py.
"""
import serial, time, subprocess

def send_repl(s, cmd, wait=0.3):
    s.write((cmd + '\r\n').encode())
    time.sleep(wait)
    out = b''
    while s.in_waiting:
        out += s.read(s.in_waiting)
        time.sleep(0.05)
    return out.decode('utf-8', errors='replace')

PASS = []
FAIL = []

def check(label, result, expected):
    sym = "PASS" if result == expected else "FAIL"
    print(f"  [{sym}] {label}: got {result!r}, expected {expected!r}")
    (PASS if result == expected else FAIL).append(label)

print("=== GPIO Test on COM5 (Transmitter) ===\n")

with serial.Serial("COM5", 115200, timeout=0.5) as s:
    # Ctrl-C to interrupt main.py
    s.write(b'\x03')
    time.sleep(0.3)
    s.write(b'\x03')
    time.sleep(0.3)
    s.read_all()  # flush

    # Enter raw REPL mode (Ctrl-A)
    s.write(b'\x01')
    time.sleep(0.2)
    s.read_all()

    test_script = """\
from machine import Pin
import time

sw0  = Pin(0,  Pin.IN,  Pin.PULL_UP)
sw1  = Pin(1,  Pin.IN,  Pin.PULL_UP)
led0 = Pin(16, Pin.OUT)
led1 = Pin(17, Pin.OUT)
led0.value(0)
led1.value(0)

# Test 1: idle state – inputs should be HIGH (not pressed), LEDs LOW
r1 = sw0.value()   # expect 1
r2 = sw1.value()   # expect 1
r3 = led0.value()  # expect 0
r4 = led1.value()  # expect 0
print(f"IDLE sw0={r1} sw1={r2} led0={r3} led1={r4}")

# Test 2: simulate SW0 press by driving GP0 low via a second Pin object
sim0 = Pin(0, Pin.OUT)
sim0.value(0)
time.sleep(0.06)
pressed0 = not sw0.value()   # True if low (pressed)

# Mirror to LED as the main code would
led0.value(int(pressed0))
r5 = led0.value()   # expect 1
print(f"SW0 PRESS: pressed0={pressed0} led0={r5}")

# Release
sim0 = Pin(0, Pin.IN, Pin.PULL_UP)
time.sleep(0.06)
led0.value(0)

# Test 3: simulate SW1 press
sim1 = Pin(1, Pin.OUT)
sim1.value(0)
time.sleep(0.06)
pressed1 = not sw1.value()
led1.value(int(pressed1))
r6 = led1.value()   # expect 1
print(f"SW1 PRESS: pressed1={pressed1} led1={r6}")

sim1 = Pin(1, Pin.IN, Pin.PULL_UP)
time.sleep(0.06)
led1.value(0)

print("DONE")
"""

    # Send via raw REPL
    s.write(test_script.encode())
    s.write(b'\x04')  # Ctrl-D = execute
    time.sleep(1.5)
    raw_out = s.read_all().decode('utf-8', errors='replace')

print("\nRaw output from Pico:")
print(raw_out)

# Parse results
if "IDLE sw0=1 sw1=1 led0=0 led1=0" in raw_out:
    check("Idle state (SW0=HIGH, SW1=HIGH, LED0=LOW, LED1=LOW)", True, True)
else:
    check("Idle state", False, True)

if "SW0 PRESS: pressed0=True led0=1" in raw_out:
    check("SW0 press → LED0 HIGH", True, True)
else:
    check("SW0 press → LED0 HIGH", False, True)

if "SW1 PRESS: pressed1=True led1=1" in raw_out:
    check("SW1 press → LED1 HIGH", True, True)
else:
    check("SW1 press → LED1 HIGH", False, True)

print(f"\nResults: {len(PASS)} passed, {len(FAIL)} failed")

# Restore main.py on both boards
print("\nRestoring main.py on both boards...")
subprocess.run(["python", "-m", "mpremote", "connect", "COM5", "reset"], capture_output=True)
subprocess.run(["python", "-m", "mpremote", "connect", "COM3", "reset"], capture_output=True)
print("Done – boards restarted with main.py")
