#!/bin/bash

# Get the absolute path of the directory where this script is located
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
PYTHON_BIN="$SCRIPT_DIR/bin/python"
SCRIPT_PATH="$SCRIPT_DIR/fanc_gui.py"

# Ensure the executable exists
if [ ! -f "$PYTHON_BIN" ]; then
    echo "Error: Python executable not found at $PYTHON_BIN"
    echo "Please make sure this script is placed in the root of the fancontrol virtual environment."
    exit 1
fi

if [ ! -f "$SCRIPT_PATH" ]; then
    echo "Error: GUI script not found at $SCRIPT_PATH"
    exit 1
fi

# Create directories if they don't exist
mkdir -p "$HOME/.local/share/applications"
mkdir -p "$HOME/.config/autostart"

# Desktop entry contents
DESKTOP_ENTRY="[Desktop Entry]
Name=Fan Control GUI
Comment=Control system fans using custom curves
Exec=$PYTHON_BIN $SCRIPT_PATH
Icon=preferences-system-performance
Terminal=false
Type=Application
Categories=System;Settings;
Path=$SCRIPT_DIR
StartupNotify=true"

# Write to KDE Application Launcher (K-Menu)
echo "$DESKTOP_ENTRY" > "$HOME/.local/share/applications/fancontrol.desktop"
chmod +x "$HOME/.local/share/applications/fancontrol.desktop"

# Write to KDE Autostart
echo "$DESKTOP_ENTRY" > "$HOME/.config/autostart/fancontrol.desktop"
chmod +x "$HOME/.config/autostart/fancontrol.desktop"

echo "Successfully registered Fan Control GUI!"
echo "1. Autostart registered in: ~/.config/autostart/fancontrol.desktop"
echo "2. Desktop Launcher registered in: ~/.local/share/applications/fancontrol.desktop"
echo "You can now search for 'Fan Control' in your K-Menu to launch/restart it easily!"
