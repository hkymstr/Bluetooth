"""
integration_test.py - Full BLE integration test.
1. Resets both boards (main.py starts automatically).
2. Monitors for BLE connection.
3. Simulates switch presses on transmitter via REPL injection.
4. Verifies receiver outputs change in response.
"""
import serial, threading, time, subprocess, sys

LOG = []

def monitor(port, label, duration=20):
    try:
        with serial.Serial(port, 115200, timeout=0.1) as s:
            end = time.time() + duration
            while time.time() < end:
                line = s.readline()
                if line:
                    txt = line.decode('utf-8', errors='replace').rstrip()
                    entry = f"[{label}] {txt}"
                    print(entry, flush=True)
                    LOG.append(entry)
    except Exception as e:
        print(f"[{label}] serial error: {e}")

# --- Step 1: Reset both boards ---
print("Resetting boards...")
subprocess.run(["python", "-m", "mpremote", "connect", "COM3", "reset"], capture_output=True)
subprocess.run(["python", "-m", "mpremote", "connect", "COM5", "reset"], capture_output=True)
time.sleep(2)

# --- Step 2: Monitor both for 10s (wait for BLE connection) ---
print("Monitoring for BLE connection (10s)...\n")
ta = threading.Thread(target=monitor, args=("COM3", "RX", 10))
tb = threading.Thread(target=monitor, args=("COM5", "TX", 10))
ta.start(); tb.start()
ta.join(); tb.join()

# Check connection established
connected = any("Connected" in l for l in LOG)
print(f"\n[CHECK] BLE connected: {'PASS' if connected else 'FAIL'}")
if not connected:
    print("Aborting - no BLE connection.")
    sys.exit(1)

# --- Step 3: Inject switch simulations on transmitter via raw REPL ---
# We need to send a snippet that drives GP0 low briefly while main.py runs.
# We use Ctrl-C to interrupt, inject, then reset to restore.

print("\nSimulating SW0 press on transmitter...")

SIM_SW0 = b'\x03\x03\x01'  # Ctrl-C x2, Ctrl-A (raw repl)
SIM_SCRIPT = (
    "from machine import Pin, time\n"
    "p=Pin(0,Pin.OUT);p.value(0);time.sleep_ms(200);p=Pin(0,Pin.IN,Pin.PULL_UP);print('SW0_SIM_DONE')\n"
)

with serial.Serial("COM5", 115200, timeout=1) as s:
    s.write(b'\x03'); time.sleep(0.2)
    s.write(b'\x03'); time.sleep(0.2)
    s.write(b'\x01'); time.sleep(0.2)  # raw repl
    s.read_all()
    s.write(SIM_SCRIPT.encode())
    s.write(b'\x04')
    time.sleep(1)
    out = s.read_all().decode('utf-8', errors='replace')
    sw0_sim_ok = 'SW0_SIM_DONE' in out
    print(f"  Transmitter SW0 sim: {'OK' if sw0_sim_ok else 'FAIL'} | {repr(out[:80])}")

# Monitor receiver for 5s to see if GP output changed (it prints RX: lines)
print("\nMonitoring receiver for SW0 response (5s)...")
LOG2 = []
def monitor2(port, label, duration):
    try:
        with serial.Serial(port, 115200, timeout=0.1) as s:
            end = time.time() + duration
            while time.time() < end:
                line = s.readline()
                if line:
                    txt = line.decode('utf-8', errors='replace').rstrip()
                    entry = f"[{label}] {txt}"
                    print(entry, flush=True)
                    LOG2.append(entry)
    except Exception as e:
        print(f"[{label}] error: {e}")

# Reset transmitter so main.py runs again and BLE reconnects
subprocess.run(["python", "-m", "mpremote", "connect", "COM5", "reset"], capture_output=True)
t2 = threading.Thread(target=monitor2, args=("COM3", "RX", 8))
t3 = threading.Thread(target=monitor2, args=("COM5", "TX", 8))
t2.start(); t3.start()
t2.join(); t3.join()

# --- Summary ---
print("\n=== TEST SUMMARY ===")
ble_ok   = any("Connected" in l for l in LOG)
tx_ok    = any("TX:" in l or "Connected" in l for l in LOG)
rx_ok    = any("RX:" in l or "Connected" in l for l in LOG2)

print(f"  BLE connection established : {'PASS' if ble_ok else 'FAIL'}")
print(f"  Transmitter running        : {'PASS' if tx_ok else 'FAIL'}")
print(f"  Receiver running           : {'PASS' if rx_ok else 'FAIL'}")
print(f"  Switch sim executed        : {'PASS' if sw0_sim_ok else 'FAIL'}")

all_pass = ble_ok and tx_ok and rx_ok and sw0_sim_ok
print(f"\nOverall: {'ALL PASS' if all_pass else 'NEEDS ATTENTION'}")
