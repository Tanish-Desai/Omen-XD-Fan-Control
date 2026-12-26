import subprocess
import time
import os
import json

def find_hwmon_dir(driver_name, fallback_index):
    try:
        for entry in os.listdir("/sys/class/hwmon"):
            name_path = os.path.join("/sys/class/hwmon", entry, "name")
            if os.path.isfile(name_path):
                with open(name_path, "r") as f:
                    if f.read().strip() == driver_name:
                        return os.path.join("/sys/class/hwmon", entry)
    except Exception:
        pass
    return f"/sys/class/hwmon/hwmon{fallback_index}"

HP_HWMON = find_hwmon_dir("hp", 8)
CPU_HWMON = find_hwmon_dir("k10temp", 5)

PWM_ENABLE_PATH = os.path.join(HP_HWMON, "pwm1_enable")
# Older hp-wmi drives both fans through pwm1. Newer drivers split
# their targets but still share the single pwm1_enable mode switch.
PWM_PATHS = [os.path.join(HP_HWMON, "pwm1")]
if os.path.isfile(os.path.join(HP_HWMON, "pwm2")):
    PWM_PATHS.append(os.path.join(HP_HWMON, "pwm2"))
TEMP_PATH = os.path.join(CPU_HWMON, "temp1_input")
POLL_RATE = 3.0  # seconds
CURVE_FILE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fan_curve.json')

def get_fan_curve():
    try:
        if os.path.exists(CURVE_FILE_PATH):
            with open(CURVE_FILE_PATH, 'r') as f:
                points = json.load(f)
                return [tuple(pt) for pt in points]
    except Exception as e:
        print(f"Error loading curve: {e}")
    # Default curve if file missing or corrupt
    return [
        (40, 75),
        (50, 125),
        (60, 175),
        (70, 215),
        (80, 255)
    ]

def set_manual_mode():
    print("Enabling manual fan control...")
    subprocess.run(f"echo 1 | sudo tee {PWM_ENABLE_PATH} > /dev/null", shell=True, check=True)

def set_fan_speed(speed):
    speed = max(0, min(255, int(speed)))
    subprocess.run(["sudo", "tee", *PWM_PATHS], input=f"{speed}\n",
                   text=True, stdout=subprocess.DEVNULL, check=True)

def get_cpu_temp():
    try:
        with open(TEMP_PATH, 'r') as f:
            return int(f.read().strip()) / 1000.0
    except Exception as e:
        print(f"Error reading temp: {e}")
        return 60.0 # safe fallback if reading fails

def calculate_fan_speed(temp):
    # Curve: Temp (°C) -> Speed (0-255)
    points = get_fan_curve()
    
    if not points:
        return 255

    if temp <= points[0][0]:
        return points[0][1]
    if temp >= points[-1][0]:
        return points[-1][1]
        
    for i in range(len(points) - 1):
        t1, s1 = points[i]
        t2, s2 = points[i+1]
        if t1 <= temp <= t2:
            # Linear interpolation
            pct = (temp - t1) / (t2 - t1)
            return s1 + pct * (s2 - s1)
            
    return 255

def main():
    try:
        set_manual_mode()
        print(f"Starting fan control loop. Polling every {POLL_RATE} seconds. Press Ctrl+C to exit.")
        while True:
            temp = get_cpu_temp()
            speed = calculate_fan_speed(temp)
            set_fan_speed(speed)
            print(f"CPU Temp: {temp:.1f}°C -> Fan Speed: {int(speed)}/255")
            time.sleep(POLL_RATE)
    except KeyboardInterrupt:
        print("\nExiting. Returning fan to auto mode...")
        # Return to auto mode (2 is auto based on the text file)
    except Exception as e:
        print(f"An error occurred: {e}")
    finally:
        subprocess.run(f"echo 2 | sudo tee {PWM_ENABLE_PATH} > /dev/null", shell=True, check=True)

if __name__ == "__main__":
    main()
