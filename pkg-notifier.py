#!/usr/bin/env python3
# pkgcli tray notifier v2.1.1
# Auto apt update using passwordless sudo + dummy package simulation + tray icon refresh

import gi
import subprocess
import threading
import time
import cairo
import os

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
gi.require_version("Notify", "0.7")

from gi.repository import Gtk, GLib, AyatanaAppIndicator3 as AppIndicator, Notify

APP_ID = "pkgcli-tray"
CHECK_INTERVAL = 1800  # 30 minutes

indicator = None
packages = []
security_packages = []
last_count = -1
SIMULATED_MODE = False

# Paths
DUMMY_REPO = os.path.expanduser("~/pkgcli-testrepo")
DUMMY_INSTALLED = []

# Color scheme
COLORS = {
    "up_to_date": (0.2, 0.7, 0.2),
    "normal": (0.9, 0.2, 0.2),
    "security": (1.0, 0.8, 0.0),
    "checking": (0.5, 0.5, 0.5)
}

CACHE_DIR = os.path.expanduser("~/.cache/pkgcli_tray")
os.makedirs(CACHE_DIR, exist_ok=True)

# -------------------- Core Functions --------------------
def get_updates():
    if SIMULATED_MODE:
        return packages, security_packages
    normal, security = [], []
    try:
        result = subprocess.run(
            ["apt", "list", "--upgradable"],
            capture_output=True, text=True
        )
        for line in result.stdout.splitlines():
            if "/" not in line or "upgradable" not in line:
                continue
            name = line.split("/")[0]
            if "security" in line.lower():
                security.append(name)
            else:
                normal.append(name)
        return normal, security
    except Exception as e:
        print("APT check failed:", e)
        return [], []


def create_icon(count, color_key="normal"):
    size = 32
    filename = os.path.join(CACHE_DIR, f"pkgcli_icon_{color_key}_{count}.png")
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surface)
    ctx.set_source_rgba(0, 0, 0, 0)
    ctx.paint()
    r, g, b = COLORS.get(color_key, (0.3, 0.3, 0.3))
    ctx.set_source_rgb(r, g, b)
    ctx.arc(16, 16, 12, 0, 6.28)
    ctx.fill()

    if count == 0 and color_key == "up_to_date":
        ctx.set_source_rgb(1, 1, 1)
        ctx.set_line_width(3)
        ctx.move_to(10, 16)
        ctx.line_to(14, 20)
        ctx.line_to(22, 12)
        ctx.stroke()
    elif count > 0:
        ctx.set_source_rgb(1, 1, 1)
        ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(10)
        xb, yb, w, h, xa, ya = ctx.text_extents(str(count))
        ctx.move_to(16 - w / 2, 16 + h / 2)
        ctx.show_text(str(count))

    try:
        surface.write_to_png(filename)
    except Exception as e:
        print("Failed to write icon:", e)
        return "system-software-update"
    return filename


def update_indicator():
    total_count = len(packages) + len(security_packages)
    if total_count == 0:
        icon = create_icon(0, "up_to_date")
        indicator.set_title("System up-to-date")
    elif len(security_packages) > 0:
        icon = create_icon(len(security_packages), "security")
        indicator.set_title(f"{len(security_packages)} security updates")
    else:
        icon = create_icon(len(packages), "normal")
        indicator.set_title(f"{len(packages)} updates available")
    indicator.set_icon_full(icon, "pkg updates")
    indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
    rebuild_menu()


def send_notification():
    total_count = len(packages) + len(security_packages)
    if total_count == 0:
        return
    Notify.Notification.new(
        "Package Updates Available",
        f"{total_count} packages can be upgraded",
        "software-update-available"
    ).show()


def rebuild_menu():
    menu = Gtk.Menu()
    header = Gtk.MenuItem(label="Available Updates")
    header.set_sensitive(False)
    menu.append(header)
    displayed = packages + security_packages
    if displayed:
        for pkg in displayed[:12]:
            item = Gtk.MenuItem(label=pkg)
            item.set_sensitive(False)
            menu.append(item)
    else:
        item = Gtk.MenuItem(label="System up-to-date")
        item.set_sensitive(False)
        menu.append(item)

    menu.append(Gtk.SeparatorMenuItem())
    upgrade = Gtk.MenuItem(label="Run Upgrade")
    upgrade.connect("activate", run_upgrade)
    menu.append(upgrade)

    check_now = Gtk.MenuItem(label="Check Now")
    check_now.connect("activate", manual_check)
    menu.append(check_now)

    service = Gtk.MenuItem(label="Install systemd autostart")
    service.connect("activate", install_service)
    menu.append(service)

    # Developer menu
    menu.append(Gtk.SeparatorMenuItem())
    dev_menu = Gtk.Menu()
    sim_normal = Gtk.MenuItem(label="Simulate Normal Updates")
    sim_normal.connect("activate", simulate_normal)
    dev_menu.append(sim_normal)
    sim_security = Gtk.MenuItem(label="Simulate Security Updates")
    sim_security.connect("activate", simulate_security)
    dev_menu.append(sim_security)
    sim_none = Gtk.MenuItem(label="Simulate No Updates")
    sim_none.connect("activate", simulate_none)
    dev_menu.append(sim_none)
    sim_repo = Gtk.MenuItem(label="Simulate Updates (Local Repo)")
    sim_repo.connect("activate", simulate_repo)
    dev_menu.append(sim_repo)
    dev_item = Gtk.MenuItem(label="Developer Tests")
    dev_item.set_submenu(dev_menu)
    menu.append(dev_item)

    menu.append(Gtk.SeparatorMenuItem())
    quit_item = Gtk.MenuItem(label="Quit")
    quit_item.connect("activate", quit_app)
    menu.append(quit_item)

    menu.show_all()
    indicator.set_menu(menu)


# -------------------- Background Update Check --------------------
def check_updates():
    global packages, security_packages, last_count
    while True:
        if not SIMULATED_MODE:
            GLib.idle_add(set_checking_icon)
            # Passwordless sudo usage
            subprocess.run(["sudo", "apt", "update"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            normal, security = get_updates()
            packages = normal
            security_packages = security
            GLib.idle_add(update_indicator)
            total_count = len(normal) + len(security)
            if total_count > 0 and total_count != last_count:
                GLib.idle_add(send_notification)
            last_count = total_count
        time.sleep(CHECK_INTERVAL)


def set_checking_icon():
    icon = create_icon(0, "checking")
    indicator.set_icon_full(icon, "checking")
    indicator.set_title("Checking for updates...")


# -------------------- Manual Check --------------------
def manual_check(_):
    global SIMULATED_MODE
    SIMULATED_MODE = False
    threading.Thread(target=check_once, daemon=True).start()


def check_once():
    GLib.idle_add(set_checking_icon)
    subprocess.run(["sudo", "apt", "update"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    normal, security = get_updates()
    global packages, security_packages
    packages = normal
    security_packages = security
    GLib.idle_add(update_indicator)


# -------------------- Run Upgrade + Dummy Cleanup --------------------

#def run_upgrade(_):
    #global DUMMY_INSTALLED, packages, security_packages, SIMULATED_MODE
    #if DUMMY_INSTALLED:
        #for pkg in DUMMY_INSTALLED:
            #subprocess.run(["sudo", "dpkg", "--remove", pkg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        #DUMMY_INSTALLED = []

    #SIMULATED_MODE = False
    #subprocess.run(["sudo", "apt", "update"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    #packages, security_packages = get_updates()
    #update_indicator()
    #subprocess.Popen(["x-terminal-emulator", "-e", "sudo apt upgrade"])

# -------------------- Run Upgrade + Dummy Cleanup --------------------
def run_upgrade(_):
    global DUMMY_INSTALLED, packages, security_packages, SIMULATED_MODE

    def worker():
        global DUMMY_INSTALLED, SIMULATED_MODE

        # Remove dummy packages
        if DUMMY_INSTALLED:
            for pkg in DUMMY_INSTALLED:
                subprocess.run(
                    ["sudo", "dpkg", "--remove", pkg],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
            DUMMY_INSTALLED = []

        SIMULATED_MODE = False

        # Ensure repo state is current
        subprocess.run(
            ["sudo", "apt", "update"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )

        # Run upgrade in terminal and WAIT until finished
        subprocess.run(
            ["x-terminal-emulator", "-e", "sudo apt upgrade"]
        )

        # After upgrade completes, automatically run Check Now
        check_once()

    threading.Thread(target=worker, daemon=True).start()


# -------------------- Autostart --------------------
def install_service(_):
    service_dir = os.path.expanduser("~/.config/systemd/user")
    os.makedirs(service_dir, exist_ok=True)
    service_file = os.path.join(service_dir, "pkgcli-tray.service")
    script_path = os.path.abspath(__file__)
    content = f"""
[Unit]
Description=pkgcli tray notifier

[Service]
ExecStart={script_path}
Restart=always

[Install]
WantedBy=default.target
"""
    with open(service_file, "w") as f:
        f.write(content)
    subprocess.run(["systemctl", "--user", "daemon-reload"])
    subprocess.run(["systemctl", "--user", "enable", "--now", "pkgcli-tray"])
    Notify.Notification.new(
        "Autostart enabled",
        "pkgcli tray will now start automatically",
        "dialog-information"
    ).show()


def quit_app(_):
    Gtk.main_quit()


# -------------------- Simulation Functions --------------------
def simulate_normal(_):
    global packages, security_packages, SIMULATED_MODE
    SIMULATED_MODE = True
    packages = ["bash", "vim", "curl", "git"]
    security_packages = []
    update_indicator()


def simulate_security(_):
    global packages, security_packages, SIMULATED_MODE
    SIMULATED_MODE = True
    packages = ["nano"]
    security_packages = ["openssl", "linux-kernel"]
    update_indicator()


def simulate_none(_):
    global packages, security_packages, SIMULATED_MODE
    SIMULATED_MODE = True
    packages = []
    security_packages = []
    update_indicator()


def simulate_repo(_):
    global packages, security_packages, SIMULATED_MODE, DUMMY_INSTALLED
    SIMULATED_MODE = True
    packages = [f"pkgcli-dummy{i}" for i in range(1, 51)]
    security_packages = []
    update_indicator()

    def worker():
        global DUMMY_INSTALLED
        try:
            os.makedirs(DUMMY_REPO, exist_ok=True)
            DUMMY_INSTALLED = []
            for i in range(1, 51):
                pkgname = f"pkgcli-dummy{i}"
                pkgdir = os.path.join(DUMMY_REPO, pkgname)
                debian = os.path.join(pkgdir, "DEBIAN")
                os.makedirs(debian, exist_ok=True)
                control = f"""Package: {pkgname}
Version: 2.0
Section: base
Priority: optional
Architecture: all
Maintainer: pkgcli
Description: Dummy package {i}
"""
                with open(os.path.join(debian, "control"), "w") as f:
                    f.write(control)
                subprocess.run(["dpkg-deb", "--build", pkgdir], cwd=DUMMY_REPO,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                DUMMY_INSTALLED.append(pkgname)

            subprocess.run("dpkg-scanpackages . /dev/null > Packages; gzip -k Packages",
                           cwd=DUMMY_REPO, shell=True)

            src = "/etc/apt/sources.list.d/pkgcli-testrepo.list"
            line = f"deb [trusted=yes] file:{DUMMY_REPO} ./\n"
            if not os.path.exists(src):
                subprocess.run(["sudo", "bash", "-c", f'echo "{line}" > {src}'])
            subprocess.run(["sudo", "apt", "update"])
        except Exception as e:
            Notify.Notification.new("Simulation failed", str(e), "dialog-error").show()

    threading.Thread(target=worker, daemon=True).start()


# -------------------- Main --------------------
def main():
    global indicator
    Notify.init(APP_ID)
    indicator = AppIndicator.Indicator.new(
        APP_ID, "system-software-update", AppIndicator.IndicatorCategory.SYSTEM_SERVICES
    )
    indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
    rebuild_menu()
    threading.Thread(target=check_updates, daemon=True).start()
    Gtk.main()


if __name__ == "__main__":
    main()
