"""
monitor.py – Read serial output from two Picos simultaneously for N seconds.
Usage: python monitor.py
"""
import serial, threading, time, sys

DURATION = 25  # seconds to monitor

def read_port(port, label, results):
    try:
        with serial.Serial(port, 115200, timeout=0.1) as s:
            deadline = time.time() + DURATION
            while time.time() < deadline:
                line = s.readline()
                if line:
                    txt = line.decode('utf-8', errors='replace').rstrip()
                    msg = f"[{label}] {txt}"
                    print(msg, flush=True)
                    results.append(msg)
    except Exception as e:
        print(f"[{label}] ERROR: {e}", flush=True)

results_a, results_b = [], []

# Reset both boards via mpremote first, then monitor
import subprocess, time as t

print("Resetting COM3 (transmitter)...")
subprocess.run(["python", "-m", "mpremote", "connect", "COM3", "reset"], capture_output=True)
print("Resetting COM5 (receiver)...")
subprocess.run(["python", "-m", "mpremote", "connect", "COM5", "reset"], capture_output=True)

t.sleep(1.5)  # Give boards time to boot

print(f"\n--- Monitoring for {DURATION}s ---\n")

ta = threading.Thread(target=read_port, args=("COM3", "TX/COM3", results_a))
tb = threading.Thread(target=read_port, args=("COM5", "RX/COM5", results_b))
ta.start()
tb.start()
ta.join()
tb.join()

print("\n--- Done ---")
print(f"COM3 lines: {len(results_a)}, COM5 lines: {len(results_b)}")
