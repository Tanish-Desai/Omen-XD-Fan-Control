# FanControl (fancontrol_py3.14)

A small Python application that allows manual or custom-curve control of system fans using the Linux kernel hwmon interface (hp-wmi-compatible hardware). It provides both a CLI-style controller (`fanc.py`) and a Qt6 GUI for KDE Plasma integration (`fanc_gui.py`).

This repository was built to work with the hp-wmi/linux hwmon interfaces exposed under `/sys/class/hwmon/` and uses the kernel PWM interface to set fan speeds (0-255).

Files of interest
- `fanc.py` — Simple looped controller intended for headless usage or scripts. Reads a fan curve from `fan_curve.json`, polls the CPU temperature, computes PWM and writes it to the hardware.
- `fanc_gui.py` — Qt6 GUI (PyQt6) providing a tray application, live stats, manual overwrite mode and a curve editor. Stores edited curves into `fan_curve.json`.
- `fan_curve.json` — Stores the current fan curve as a JSON array of [temperature, pwm] points. Example content:
  `[[40.1055, 87.8266], [49.868, 129.62], [59.8944, 175.65], [69.9208, 231.38], [80, 255]]`
- `fan_Control_v7.0-rc5.txt` — Quick notes/commands showing how to enable manual mode and set PWM via sysfs.

Quick overview of behavior
- The app maps CPU temperature (°C) to a PWM value (0–255) using a point list (the fan curve).
- Values between defined points are linearly interpolated.
- The CLI `fanc.py` sets PWM after enabling manual mode and loops forever (sleep between polls).
- The GUI `fanc_gui.py` runs a tray application with a 1-second update loop, offers manual override slider and a curve editor widget.

Dynamic hwmon path detection
- Fan Control Driver: `hp` (resolves `pwm1_enable`, `pwm1`, `fan1_input`, `fan2_input`)
- CPU Temp Sensor: `k10temp` (resolves `temp1_input`)

Linux kernel `hwmon` index numbers (`/sys/class/hwmon/hwmonX`) dynamically shift across reboots based on module loading order. The application automatically locates the correct `hwmon` directories by matching driver names (`hp` and `k10temp`) at runtime, with fallbacks (`hwmon8` and `hwmon5`) if named nodes are unavailable.

Requirements
- Python 3 (project was prepared using Python 3.14; should work on modern 3.x interpreters)
- PyQt6 for the GUI: `pip install PyQt6`
- Access to the hwmon sysfs files; writing PWM values requires elevated privileges.

Security and permissions
- The code currently uses `sudo` to write to the sysfs paths. The GUI attempts to read an optional `.env` file in the same directory for a `SUDO_PASS` entry (plain text) so it can provide the password programmatically to `sudo -S`. **This is insecure** and not recommended for production.

Safer alternatives:
- Run the Python script as root (e.g. with a systemd unit) so it can write files directly without sudo.
- Create a small wrapper script that writes to the specific sysfs paths and allow that script in `/etc/sudoers.d/` with `NOPASSWD` for your user. Example sudoers entry (replace `youruser` and paths as needed):

  youruser ALL=(root) NOPASSWD: /usr/bin/tee /sys/class/hwmon/hwmon*/pwm1, /usr/bin/tee /sys/class/hwmon/hwmon*/pwm1_enable

  Note: The exact sudoers command must match how the program invokes the command. `fanc.py` uses the `echo N | sudo tee PATH` pattern which allows specifying `tee` in sudoers. The GUI uses `sudo -S sh -c "echo ... > PATH"` and that form is harder to whitelist; consider changing the GUI to the `tee` pattern for easier sudoers whitelist.

- Preferred: run the controller as a root-owned systemd service so no password management is required (example below).

Using the fan control commands manually
Since `hwmon` numbers shift on reboot, using a static path like `hwmon6` can cause `Permission denied (os error 13)` if the node doesn't exist.

- Reboot-proof dynamic commands (recommended):
  ```bash
  # Enable manual fan control (1 = manual, 2 = automatic)
  echo 1 | sudo tee $(dirname $(grep -l "^hp$" /sys/class/hwmon/hwmon*/name))/pwm1_enable

  # Set PWM value (0–255)
  echo 230 | sudo tee $(dirname $(grep -l "^hp$" /sys/class/hwmon/hwmon*/name))/pwm1

  # Return to auto control
  echo 2 | sudo tee $(dirname $(grep -l "^hp$" /sys/class/hwmon/hwmon*/name))/pwm1_enable
  ```

- Direct commands for current session (e.g. `hwmon8`):
  ```bash
  echo 1 | sudo tee /sys/class/hwmon/hwmon8/pwm1_enable
  echo 230 | sudo tee /sys/class/hwmon/hwmon8/pwm1
  ```

These are the same commands referenced in `fan_Control_v7.0-rc5.txt` inside this repository.

Configuration
- `fan_curve.json` controls the temperature points. Each element should be a two-element list [temperature_in_C, pwm_value]
  - Temperatures are interpreted as °C and are expected to be sorted ascending by temperature.
  - PWM values are 0–255.
  - The GUI's curve editor will update this file when you move points.
- `.env` (optional; created by you) in the project directory can contain `SUDO_PASS=yourpassword` if you insist on allowing the GUI to call sudo non-interactively. This is insecure — prefer the sudoers approach or running as root.

How the interpolation works
- The code finds the pair of points that bracket the current temperature and linearly interpolates the PWM value between them.
- If below the lowest point it returns the PWM of the lowest point. If above the highest, it returns the highest point.

Running
- CLI (headless):
  1. Dynamic detection handles `hwmon` paths automatically.
  2. Run as root: `sudo python3 fanc.py` (or run `python3 fanc.py` as root/systemd). `fanc.py` itself will attempt to set manual mode on startup and restore auto mode when you Ctrl+C.

- GUI (desktop/tray):
  1. Install PyQt6: `pip install PyQt6`.
  2. Run (as a user, with sudo access for writing sysfs): `python3 fanc_gui.py`.
     - If you want to avoid entering a password each time, either run the app as root or use a sudoers whitelist.

Systemd service example (run headless controller)
Create `/etc/systemd/system/fancontrol.service` (run as root):

[Unit]
Description=FanControl service
After=multi-user.target

[Service]
Type=simple
ExecStart=/usr/bin/python3 /path/to/fancontrol_py3.14/fanc.py
Restart=on-failure

[Install]
WantedBy=multi-user.target

Enable & start:
  sudo systemctl daemon-reload
  sudo systemctl enable --now fancontrol.service

Developer notes and where to look in code
- `fanc.py`:
  - `find_hwmon_dir()` — dynamically matches `hwmon` directories by driver name (`hp`, `k10temp`).
  - `get_fan_curve()` — loads `fan_curve.json` or returns a default curve.
  - `set_manual_mode()` — runs `echo 1 | sudo tee <pwm_enable_path>` to force manual control.
  - `set_fan_speed(speed)` — clamps speed to 0–255 and writes with `sudo tee`.
  - `get_cpu_temp()` — reads `/sys/.../temp1_input` and returns °C.
  - `calculate_fan_speed(temp)` — uses the curve and linear interpolation.
  - `main()` — sets manual mode, loops reading temp and setting PWM, on exit restores auto mode (writes `2` to pwm1_enable).

- `fanc_gui.py`:
  - Dynamically resolves `hwmon` paths using `find_hwmon_dir()`.
  - Has a `FanCurveGraph` QWidget for editing points with mouse drag and save-to-`fan_curve.json` on release.
  - Stores the optional `SUDO_PASS` from `.env` if present and uses `sudo -S sh -c "echo ... > PATH"` to write values.
  - UI features: live stats (CPU temp, fan RPM), mode switch (auto/manual), slider and entry for manual PWM, tray icon with open/exit actions.

Customizing for your machine
1. Driver names default to `hp` (fan control) and `k10temp` (AMD CPU temp). If your motherboard/CPU uses different driver modules (e.g. `coretemp` for Intel CPUs), update the driver name parameters in `find_hwmon_dir()`.
2. Test manual writes carefully from the shell first using the dynamic commands.

Troubleshooting
- Fan doesn't change / Permission denied (os error 13):
  - Check if the hardcoded `hwmon` index changed after a reboot. Use the reboot-proof dynamic commands (`$(dirname $(grep -l "^hp$" /sys/class/hwmon/hwmon*/name))`) or run `python3 fanc.py` / `fanc_gui.py` which auto-detects the active `hwmon` directory.
  - Confirm the sysfs node exists and is writable with `sudo`.
  - Check `dmesg` for kernel messages related to hp-wmi or hwmon.
- GUI fails to start: make sure PyQt6 is installed and you are running an X/Wayland session.

Security reminder
- Storing a sudo password in `.env` is insecure. Prefer running the process as a privileged service or use a carefully-limited sudoers entry for a small, specific helper that writes to the two sysfs files.

Extending / TODO
- Make hwmon paths configurable via CLI args or a config file.
- Avoid storing the sudo password; prefer `tee` + sudoers NOPASSWD or require running as root.
- Add unit tests around interpolation and file-loading logic.

License
- This repository does not include a license file. Add a LICENSE if you want to share or publish this software.

If you'd like, I can:
- Add a `config.yaml` to make paths and poll rates configurable.
- Modify the GUI to use the `echo | sudo tee` pattern (easier to whitelist in sudoers) rather than `sh -c`.
- Create a systemd unit template and a small helper wrapper script for secure sudoers usage.

