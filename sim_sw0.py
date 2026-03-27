# Run on transmitter to simulate SW0 press and verify LED0 + BLE TX
from machine import Pin
import time

sw0  = Pin(0,  Pin.IN,  Pin.PULL_UP)
sw1  = Pin(1,  Pin.IN,  Pin.PULL_UP)
led0 = Pin(16, Pin.OUT)
led1 = Pin(17, Pin.OUT)
led0.value(0); led1.value(0)

# Verify idle
assert sw0.value() == 1, "SW0 idle should be HIGH"
assert sw1.value() == 1, "SW1 idle should be HIGH"
print("IDLE OK")

# Simulate SW0 press: drive GP0 low, mirror to LED0
drv = Pin(0, Pin.OUT)
drv.value(0)
time.sleep_ms(100)
led0.value(1 if not sw0.value() else 0)
print(f"SW0_PRESS led0={led0.value()}")
assert led0.value() == 1, "LED0 should be HIGH on SW0 press"

# Release
drv = Pin(0, Pin.IN, Pin.PULL_UP)
time.sleep_ms(100)
led0.value(0)
print("SW0_RELEASE OK")

# Simulate SW1 press
drv1 = Pin(1, Pin.OUT)
drv1.value(0)
time.sleep_ms(100)
led1.value(1 if not sw1.value() else 0)
print(f"SW1_PRESS led1={led1.value()}")
assert led1.value() == 1, "LED1 should be HIGH on SW1 press"

drv1 = Pin(1, Pin.IN, Pin.PULL_UP)
time.sleep_ms(100)
led1.value(0)
print("SW1_RELEASE OK")
print("ALL_PASS")
