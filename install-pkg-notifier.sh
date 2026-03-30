#!/usr/bin/env bash
# pkg-notifier install script

set -e

# --- Variables ---
SCRIPT_NAME="pkg-notifier.py"
TARGET_DIR="$HOME/scripts"
AUTOSTART_DIR="$HOME/.config/autostart"
DESKTOP_FILE="$AUTOSTART_DIR/pkg-notifier.desktop"
USER=$(whoami)
SUDOERS_LINE="$USER ALL=(ALL) NOPASSWD: /usr/bin/apt update, /usr/bin/apt upgrade"

# --- Step 1: Create ~/scripts and copy the main script ---
mkdir -p "$TARGET_DIR"
if [ ! -f "$SCRIPT_NAME" ]; then
    echo "Error: $SCRIPT_NAME not found in current directory."
    exit 1
fi
cp "$SCRIPT_NAME" "$TARGET_DIR/$SCRIPT_NAME"
chmod +x "$TARGET_DIR/$SCRIPT_NAME"

# --- Step 2: Create autostart .desktop file ---
mkdir -p "$AUTOSTART_DIR"
cat > "$DESKTOP_FILE" <<EOL
[Desktop Entry]
Type=Application
Name=pkg-notifier
Exec=$TARGET_DIR/$SCRIPT_NAME
Hidden=false
X-GNOME-Autostart-enabled=true
Comment=Tray notifier for package updates
EOL
chmod +x "$DESKTOP_FILE"

# --- Step 3: Add passwordless sudo entry ---
echo "Adding passwordless sudo for apt update/upgrade..."
# Check if already exists
if sudo grep -Fxq "$SUDOERS_LINE" /etc/sudoers; then
    echo "Sudoers entry already exists. Skipping."
else
    # Use a temporary file for safe visudo edit
    TEMP_FILE=$(mktemp)
    sudo cp /etc/sudoers "$TEMP_FILE"
    echo "$SUDOERS_LINE" | sudo tee -a "$TEMP_FILE" > /dev/null
    sudo visudo -c -f "$TEMP_FILE" || { echo "Error in sudoers syntax"; exit 1; }
    sudo cp "$TEMP_FILE" /etc/sudoers
    rm "$TEMP_FILE"
    echo "Passwordless sudo entry added successfully."
fi

echo "Installation complete!"
echo "You can now run the tray notifier via $TARGET_DIR/$SCRIPT_NAME"
