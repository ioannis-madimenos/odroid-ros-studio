"""Board setup checks, hardware detection and micro-ROS support for ODROID ROS Studio.

Nothing here talks to the board directly: the server runs the shell scripts below over SSH
and passes the output to the parse_* functions. That keeps this module easy to test.
"""
from __future__ import annotations

import re
import shlex

# --------------------------------------------------------------------------
# Board setup check
# --------------------------------------------------------------------------
CHECK_SCRIPT = r"""
echo "ARCH=$(uname -m)"
. /etc/os-release 2>/dev/null
echo "OS_ID=$ID"
echo "OS_CODENAME=${UBUNTU_CODENAME:-$VERSION_CODENAME}"
echo "OS_NAME=$PRETTY_NAME"
echo "ROS_DISTROS=$(ls /opt/ros 2>/dev/null | tr '\n' ' ')"
echo "COLCON=$(command -v colcon >/dev/null && echo 1 || echo 0)"
echo "ROSDEP=$(command -v rosdep >/dev/null && echo 1 || echo 0)"
echo "ROSDEP_INIT=$(ls /etc/ros/rosdep/sources.list.d 2>/dev/null | grep -q . && echo 1 || echo 0)"
echo "ROSDEP_UPDATED=$([ -d "$HOME/.ros/rosdep/sources.cache" ] && echo 1 || echo 0)"
echo "MEM_KB=$(awk '/^MemTotal:/{print $2}' /proc/meminfo)"
echo "SWAP_KB=$(awk '/^SwapTotal:/{print $2}' /proc/meminfo)"
echo "DISK_FREE_KB=$(df -Pk "$HOME" | awk 'NR==2{print $4}')"
echo "USER_GROUPS=$(id -nG)"
echo "HAS_GROUPS=$(for g in dialout i2c gpio video plugdev input; do getent group $g >/dev/null && printf '%s ' $g; done)"
echo "NTP=$(timedatectl show -p NTPSynchronized --value 2>/dev/null)"
echo "EPOCH=$(date +%s)"
echo "SUDO_NOPASS=$(sudo -n true 2>/dev/null && echo 1 || echo 0)"
echo "NET=$(getent hosts packages.ros.org >/dev/null 2>&1 && echo 1 || echo 0)"
echo "APT=$(command -v apt-get >/dev/null && echo 1 || echo 0)"
echo "TOOLS=$(for t in git cmake i2cdetect v4l2-ctl curl; do command -v $t >/dev/null && printf '%s ' $t; done)"
echo "PY_VENV=$(python3 -c 'import ensurepip, venv' 2>/dev/null && echo 1 || echo 0)"
echo "PY_SERIAL=$(python3 -c 'import serial' 2>/dev/null && echo 1 || echo 0)"
echo "PY_SMBUS=$( (python3 -c 'import smbus2' || python3 -c 'import smbus') 2>/dev/null && echo 1 || echo 0)"
echo "I2C_ADAPTERS=$(ls /sys/class/i2c-adapter 2>/dev/null | wc -l)"
echo "I2C_DEVS=$(ls /dev/i2c-* 2>/dev/null | wc -l)"
echo "BRLTTY=$(dpkg -s brltty >/dev/null 2>&1 && echo 1 || echo 0)"
echo "MODEMMANAGER=$(systemctl is-active ModemManager 2>/dev/null)"
echo "PIO=$([ -x "$HOME/.platformio/penv/bin/pio" ] && echo 1 || echo 0)"
echo "AGENT=$( (ros2 pkg prefix micro_ros_agent || (. "$HOME/microros_ws/install/local_setup.bash" && ros2 pkg prefix micro_ros_agent)) >/dev/null 2>&1 && echo 1 || echo 0)"
"""


def parse_kv(text: str) -> dict:
    out = {}
    for line in (text or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def evaluate_checks(kv: dict, laptop_epoch: float, ws_ok: bool) -> list:
    """Turn the raw facts into a friendly checklist. Each item can name a fix (see FIXES)."""
    checks = []

    def add(cid, title, status, detail, why="", fix=None):
        checks.append({"id": cid, "title": title, "status": status, "detail": detail, "why": why, "fix": fix})

    on = lambda k: kv.get(k) == "1"  # noqa: E731
    apt = on("APT")
    distros = kv.get("ROS_DISTROS", "").split()
    add("ros", "ROS 2", "ok" if distros else "warn",
        f"ROS 2 {', '.join(distros)}" if distros else "Not installed. Blocks work without it.",
        "Only needed for ROS robots, micro-ROS boards and the advanced tools. Takes 10-30 minutes.", None if distros else "install_ros")

    if distros:
        tools_ok = on("COLCON") and on("ROSDEP")
        add("tools", "Build tools (colcon, rosdep)", "ok" if tools_ok else "fail",
            "Installed" if tools_ok else "colcon or rosdep is missing.",
            "colcon builds your packages; rosdep installs what they need.",
            None if tools_ok or not apt else "tools")
        rd_ok = on("ROSDEP_INIT") and on("ROSDEP_UPDATED")
        if on("ROSDEP"):
            add("rosdep", "Dependency list ready (rosdep)", "ok" if rd_ok else "warn",
                "Ready" if rd_ok else "rosdep has not been set up yet.",
                "Needed for “Install dependencies” and for micro-ROS.", None if rd_ok else "rosdep")

    add("ws", "Workspace folder", "ok" if ws_ok else "warn",
        "Ready" if ws_ok else "Could not create the workspace folder.", "Where your packages live.")

    try:
        skew = abs(int(kv.get("EPOCH") or 0) - laptop_epoch)
    except ValueError:
        skew = 0
    synced = kv.get("NTP") == "yes"
    if skew > 120:
        add("time", "Clock of the robot", "fail", f"The robot's clock is off by {fmt_seconds(skew)}.",
            "The ODROID N2 has no clock battery. A wrong date breaks installing software "
            "(“Release file is not valid yet”) and confuses ROS timestamps.", "time")
    else:
        add("time", "Clock of the robot", "ok" if synced else "info",
            "Correct" + ("" if synced else " (automatic time sync is off)"),
            "", None if synced else "time")

    try:
        mem, swap = int(kv.get("MEM_KB") or 0), int(kv.get("SWAP_KB") or 0)
    except ValueError:
        mem = swap = 0
    if mem and mem < 6 * 1024 * 1024:
        ok = swap >= 1024 * 1024
        add("swap", "Memory for building", "ok" if ok else "warn",
            f"{mem / 1048576:.1f} GB RAM, {swap / 1048576:.1f} GB swap",
            "Compiling C++ (and micro-ROS) can need more than 4 GB. A swap file lets the build "
            "finish instead of crashing.", None if ok else "swap")

    try:
        free = int(kv.get("DISK_FREE_KB") or 0)
    except ValueError:
        free = 0
    if free:
        add("disk", "Free disk space", "ok" if free > 3 * 1048576 else "warn", f"{free / 1048576:.1f} GB free",
            "Builds, ROS packages and micro-ROS toolchains need a few GB.")

    have = set(kv.get("USER_GROUPS", "").split())
    exist = set(kv.get("HAS_GROUPS", "").split())
    missing = sorted(exist - have)
    add("groups", "Access to USB devices and sensors", "ok" if not missing else "warn",
        "Allowed" if not missing else "Your user is not in: " + ", ".join(missing),
        "Without these groups programs can't open serial ports (microcontrollers, LiDARs), "
        "I2C sensors, GPIO pins or cameras.", None if not missing else "groups")

    if int(kv.get("I2C_ADAPTERS") or 0) and not int(kv.get("I2C_DEVS") or 0):
        add("i2cdev", "I2C sensors", "warn", "The I2C driver (i2c-dev) is not loaded.",
            "Needed to talk to I2C sensors on the pin header.", "i2cdev")

    if on("BRLTTY"):
        add("brltty", "USB-serial adapters", "warn", "“brltty” is installed.",
            "This braille-display service grabs common USB-serial chips (CH340/CH341), so "
            "Arduino and ESP32 boards disappear right after you plug them in.", "brltty" if apt else None)
    if kv.get("MODEMMANAGER") == "active":
        add("modemmanager", "Microcontroller ports", "warn", "ModemManager is running.",
            "It probes newly plugged serial devices and can block uploading to Arduino, "
            "Pico or Teensy boards for ~30 seconds.", "modemmanager")

    tools = set(kv.get("TOOLS", "").split())
    missing_tools = [n for n, ok in (("i2c-tools", "i2cdetect" in tools), ("v4l-utils", "v4l2-ctl" in tools),
                                     ("python3-serial", on("PY_SERIAL")), ("python3-smbus", on("PY_SMBUS")),
                                     ("python3-venv", on("PY_VENV")), ("git", "git" in tools),
                                     ("cmake", "cmake" in tools), ("curl", "curl" in tools)) if not ok]
    add("hwtools", "Hardware tools", "ok" if not missing_tools else "info",
        "Installed" if not missing_tools else "Missing: " + ", ".join(missing_tools),
        "Used to find sensors and to build microcontroller firmware.",
        None if not missing_tools or not apt else "hwtools")

    if not on("NET"):
        add("net", "Internet on the robot", "warn", "The robot can't reach packages.ros.org.",
            "Installing ROS packages and micro-ROS needs internet. Check the cable/Wi-Fi.")
    if not on("SUDO_NOPASS"):
        add("sudo", "Administrator password", "info", "Fixes will ask for the password of your robot once.", "")
    return checks


def fmt_seconds(s: float) -> str:
    s = int(s)
    if s < 3600:
        return f"{s // 60} minutes"
    if s < 172800:
        return f"{s // 3600} hours"
    return f"{s // 86400} days"


FIXES = {
    "tools": ("Install build tools",
              "sudo apt-get install -y ros-dev-tools || sudo apt-get install -y python3-colcon-common-extensions python3-rosdep"),
    "rosdep": ("Set up rosdep",
               "ls /etc/ros/rosdep/sources.list.d 2>/dev/null | grep -q . || sudo rosdep init\nrosdep update"),
    "time": ("Set the clock of the robot",
             "sudo timedatectl set-ntp false 2>/dev/null || true\nsudo date -s @{epoch}\n"
             "sudo timedatectl set-ntp true 2>/dev/null || true"),
    "swap": ("Create a 2 GB swap file",
             "if ! grep -q '^/swapfile' /proc/swaps; then\n"
             "  [ -f /swapfile ] || sudo fallocate -l 2G /swapfile || sudo dd if=/dev/zero of=/swapfile bs=1M count=2048\n"
             "  sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile\n"
             "  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null\n"
             "fi\nfree -h"),
    "groups": ("Allow access to devices",
               "bad=; for g in dialout i2c gpio video plugdev input; do if getent group $g >/dev/null; then "
               "sudo usermod -aG $g \"$USER\" || bad=1; fi; done\n[ -z \"$bad\" ] || exit 1\necho 'Done. Reconnect to the robot so it takes effect.'"),
    "i2cdev": ("Load the I2C driver",
               "sudo modprobe i2c-dev\necho i2c-dev | sudo tee /etc/modules-load.d/i2c-dev.conf >/dev/null"),
    "brltty": ("Remove brltty", "sudo apt-get remove -y brltty"),
    "modemmanager": ("Stop ModemManager", "sudo systemctl disable --now ModemManager"),
    "hwtools": ("Install hardware tools",
                "sudo apt-get install -y i2c-tools v4l-utils python3-serial python3-smbus python3-venv "
                "python3-pip git cmake curl"),
}
NEEDS_APT_UPDATE = {"tools", "hwtools", "brltty"}
NEEDS_RECONNECT = {"groups"}


def fix_script(ids: list, epoch: float) -> str:
    parts = ["say(){ echo; echo -e \"\\e[1;36m▶ $*\\e[0m\"; }", "FAILED=0"]
    if NEEDS_APT_UPDATE & set(ids):
        parts.append("say 'Updating the package list'\nsudo apt-get update || true")
    for fid in ids:
        title, body = FIXES[fid]
        parts.append(f"say {shlex.quote(title)}\n( set -e\n{body.format(epoch=int(epoch))}\n) || "
                     f"{{ echo -e '\\e[31m✗ {title} failed\\e[0m'; FAILED=1; }}")
    parts.append("echo\n[ $FAILED = 0 ] && echo -e '\\e[32m✔ All done.\\e[0m' || { echo 'Some steps failed: see above.'; exit 1; }")
    return "\n".join(parts)


# --------------------------------------------------------------------------
# Hardware scan
# --------------------------------------------------------------------------
SCAN_SCRIPT = r"""
usbinfo() {  # walk up sysfs from a device to its USB parent: vid|pid|manufacturer|product|serial
  p=$(readlink -f "$1" 2>/dev/null)
  while [ -n "$p" ] && [ "$p" != "/" ] && [ ! -f "$p/idVendor" ]; do p=$(dirname "$p"); done
  if [ -f "$p/idVendor" ]; then
    printf '%s|%s|%s|%s|%s' "$(cat $p/idVendor)" "$(cat $p/idProduct)" "$(cat $p/manufacturer 2>/dev/null)" \
      "$(cat $p/product 2>/dev/null)" "$(cat $p/serial 2>/dev/null)"
  else printf '||||'; fi
}
echo "INFO|$(uname -m)|$(tr -d '\0' < /proc/device-tree/model 2>/dev/null)"
for d in /dev/ttyUSB* /dev/ttyACM*; do
  [ -e "$d" ] || continue
  byid=""
  for l in /dev/serial/by-id/*; do [ -e "$l" ] && [ "$(readlink -f "$l")" = "$d" ] && byid="$l"; done
  rw=0; [ -r "$d" ] && [ -w "$d" ] && rw=1
  busy=$(fuser "$d" 2>/dev/null | wc -w)
  echo "SER|$d|$byid|$rw|$busy|$(usbinfo /sys/class/tty/$(basename $d)/device)"
done
for p in /sys/bus/usb/devices/*; do
  [ -f "$p/idVendor" ] || continue
  [ "$(cat $p/bDeviceClass 2>/dev/null)" = "09" ] && continue
  echo "USB|$(basename $p)|$(cat $p/idVendor)|$(cat $p/idProduct)|$(cat $p/manufacturer 2>/dev/null)|$(cat $p/product 2>/dev/null)"
done
for v in /sys/class/video4linux/video*; do
  [ -e "$v" ] || continue
  [ "$(cat $v/index 2>/dev/null)" = "0" ] || continue
  d=/dev/$(basename $v); rw=0; [ -r "$d" ] && [ -w "$d" ] && rw=1
  echo "VID|$d|$(cat $v/name)|$rw|$(usbinfo $v/device)"
done
for j in /sys/class/input/js*; do
  [ -e "$j" ] || continue
  d=/dev/input/$(basename $j); rw=0; [ -r "$d" ] && rw=1
  echo "JS|$d|$(cat $j/device/name 2>/dev/null)|$rw|$(usbinfo $j/device)"
done
SCAN=0; case "$(uname -m)" in aarch64|armv7l|armv6l|riscv64) SCAN=1;; esac
for b in /sys/class/i2c-adapter/i2c-*; do
  [ -e "$b" ] || continue
  n=${b##*-}; name=$(cat $b/name 2>/dev/null); d=/dev/i2c-$n
  rw=0; [ -r "$d" ] && [ -w "$d" ] && rw=1
  addrs=""; scanned=0
  if [ $SCAN = 1 ] && [ $rw = 1 ] && command -v i2cdetect >/dev/null \
     && ! printf '%s' "$name" | grep -qiE 'hdmi|ddc|dp.aux|aux|i915|nvidia|amdgpu|radeon|smbus|edid'; then
    addrs=$(timeout 10 i2cdetect -y -r $n 2>/dev/null | awk 'NR>1{for(i=2;i<=NF;i++) if($i ~ /^[0-9a-f][0-9a-f]$/) printf "%s ", $i}')
    scanned=1
  fi
  echo "I2C|$n|$name|$rw|$scanned|$addrs"
done
for c in /sys/bus/gpio/devices/gpiochip*; do
  [ -e "$c" ] || continue
  echo "GPIO|$(basename $c)|$(cat $c/../label 2>/dev/null || cat $c/label 2>/dev/null)|$(ls -d $c/gpio* 2>/dev/null | wc -l)"
done
"""

# a cheap fingerprint that changes when something is plugged in or out
SIGNATURE_SCRIPT = ("ls -1 /dev/ttyUSB* /dev/ttyACM* /dev/video* /dev/input/js* /dev/i2c-* 2>/dev/null; "
                    "cat /sys/bus/usb/devices/*/idProduct 2>/dev/null | sort")

# Board platforms are pinned to versions that micro_ros_platformio builds with
# (newer ones broke it: espressif32 9 = Arduino-ESP32 3.x, teensy 6 = GCC 15). CI checks these.

# USB IDs -> what it most likely is
USB_IDS = {
    "10c4:ea60": {"chip": "CP210x USB-serial", "guess": "esp32", "maybe": ["esp32", "rplidar", "serial"]},
    "1a86:7523": {"chip": "CH340 USB-serial", "guess": "esp32", "maybe": ["esp32", "arduino_nano_clone", "rplidar", "serial"]},
    "1a86:55d4": {"chip": "CH9102 USB-serial", "guess": "esp32", "maybe": ["esp32", "serial"]},
    "1a86:5523": {"chip": "CH341 USB-serial", "guess": "serial", "maybe": ["esp32", "serial"]},
    "303a:*": {"chip": "Espressif native USB", "guess": "esp32s3_native", "maybe": ["esp32s3_native", "esp32c3_native"]},
    "2341:0043": {"chip": "Arduino Uno", "guess": "arduino_uno"},
    "2341:0001": {"chip": "Arduino Uno", "guess": "arduino_uno"},
    "2341:0243": {"chip": "Arduino Uno", "guess": "arduino_uno"},
    "2a03:0043": {"chip": "Arduino Uno", "guess": "arduino_uno"},
    "2341:0042": {"chip": "Arduino Mega 2560", "guess": "arduino_mega"},
    "2341:0010": {"chip": "Arduino Mega 2560", "guess": "arduino_mega"},
    "2341:003d": {"chip": "Arduino Due (programming port)", "guess": "due"},
    "2341:003e": {"chip": "Arduino Due (native port)", "guess": "due"},
    "2341:005e": {"chip": "Arduino Nano RP2040 Connect", "guess": "nanorp2040connect"},
    "2341:025b": {"chip": "Arduino Portenta H7", "guess": "portenta_h7"},
    "2e8a:0003": {"chip": "Raspberry Pi Pico (BOOTSEL mode)", "guess": "pico"},
    "2e8a:000a": {"chip": "Raspberry Pi Pico", "guess": "pico"},
    "2e8a:000f": {"chip": "Raspberry Pi Pico 2", "guess": "pico"},
    "2e8a:00c0": {"chip": "Raspberry Pi Pico", "guess": "pico"},
    "16c0:0483": {"chip": "Teensy", "guess": "teensy41", "maybe": ["teensy41", "teensy40"]},
    "16c0:0478": {"chip": "Teensy (bootloader)", "guess": "teensy41", "maybe": ["teensy41", "teensy40"]},
    "0483:374b": {"chip": "STM32 Nucleo (ST-Link)", "guess": "stm32"},
    "0483:374e": {"chip": "STM32 Nucleo (ST-Link)", "guess": "stm32"},
    "0483:5740": {"chip": "STM32 virtual COM port", "guess": "stm32"},
    "0403:6001": {"chip": "FTDI USB-serial", "guess": "serial", "maybe": ["serial", "arduino_nano_clone"]},
    "0403:6014": {"chip": "FTDI FT232H (e.g. Dynamixel U2D2)", "guess": "dynamixel"},
    "0403:6015": {"chip": "FTDI USB-serial", "guess": "serial"},
    "067b:2303": {"chip": "Prolific USB-serial", "guess": "serial"},
    "1546:01a7": {"chip": "u-blox GPS", "guess": "gps"},
    "1546:01a8": {"chip": "u-blox GPS", "guess": "gps"},
    "1546:01a9": {"chip": "u-blox GPS", "guess": "gps"},
    "15d1:0000": {"chip": "Hokuyo LiDAR", "guess": "hokuyo"},
}

# Everything the app knows how to handle. "mcu" entries can run micro-ROS (platform/board for PlatformIO).
DEVICE_TYPES = {
    "esp32": {"label": "ESP32 board", "group": "mcu", "mcu": {"platform": "espressif32 @ 6.9.0", "board": "esp32dev", "upload_speed": 921600},
              "level": "automatic", "note": "ESP32 DevKit and most ESP32 boards with a USB-serial chip."},
    "esp32s3": {"label": "ESP32-S3 board (USB-serial chip)", "group": "mcu", "mcu": {"platform": "espressif32 @ 6.9.0", "board": "esp32-s3-devkitc-1", "upload_speed": 921600},
                "level": "automatic"},
    "esp32s3_native": {"label": "ESP32-S3 (native USB port)", "group": "mcu", "level": "automatic",
                       "mcu": {"platform": "espressif32 @ 6.9.0", "board": "esp32-s3-devkitc-1",
                               "build_flags": "-DARDUINO_USB_MODE=1 -DARDUINO_USB_CDC_ON_BOOT=1"}},
    "esp32c3_native": {"label": "ESP32-C3 (native USB port)", "group": "mcu", "level": "automatic",
                       "mcu": {"platform": "espressif32 @ 6.9.0", "board": "esp32-c3-devkitm-1",
                               "build_flags": "-DARDUINO_USB_MODE=1 -DARDUINO_USB_CDC_ON_BOOT=1"}},
    "pico": {"label": "Raspberry Pi Pico", "group": "mcu", "mcu": {"platform": "raspberrypi @ 1.20.0", "board": "pico"},
             "level": "experimental", "note": "If uploading fails, hold BOOTSEL while plugging it in and try again."},
    "teensy41": {"label": "Teensy 4.1", "group": "mcu", "mcu": {"platform": "teensy @ 5.0.0", "board": "teensy41"}, "level": "experimental",
                 "note": "Press the button on the Teensy if the upload waits."},
    "teensy40": {"label": "Teensy 4.0", "group": "mcu", "mcu": {"platform": "teensy @ 5.0.0", "board": "teensy40"}, "level": "experimental"},
    "due": {"label": "Arduino Due", "group": "mcu", "mcu": {"platform": "atmelsam @ 8.3.0", "board": "due"}, "level": "experimental"},
    "nanorp2040connect": {"label": "Arduino Nano RP2040 Connect", "group": "mcu",
                          "mcu": {"platform": "raspberrypi @ 1.20.0", "board": "nanorp2040connect"}, "level": "experimental"},
    "portenta_h7": {"label": "Arduino Portenta H7", "group": "mcu", "mcu": {"platform": "ststm32 @ 17.6.0", "board": "portenta_h7_m7"},
                    "level": "experimental"},
    "arduino_uno": {"label": "Arduino Uno", "group": "arduino", "bridge": {"platform": "atmelavr @ 5.3.0", "board": "uno"},
                    "note": "Too small for micro-ROS: use the serial bridge instead."},
    "arduino_mega": {"label": "Arduino Mega 2560", "group": "arduino", "bridge": {"platform": "atmelavr @ 5.3.0", "board": "megaatmega2560"},
                     "note": "Too small for micro-ROS: use the serial bridge instead."},
    "arduino_nano_clone": {"label": "Arduino Nano (clone)", "group": "arduino", "bridge": {"platform": "atmelavr @ 5.3.0", "board": "nanoatmega328new"},
                           "note": "Too small for micro-ROS: use the serial bridge instead. Very old clones need the “old bootloader” setting."},
    "stm32": {"label": "STM32 board", "group": "other", "note": "micro-ROS on STM32 needs STM32CubeIDE; not automatic yet."},
    "rplidar": {"label": "RPLIDAR laser scanner", "group": "sensor", "sensor": "lidar"},
    "hokuyo": {"label": "Hokuyo laser scanner", "group": "sensor", "sensor": "hokuyo"},
    "gps": {"label": "GPS receiver", "group": "sensor", "sensor": "gps"},
    "dynamixel": {"label": "Dynamixel servo adapter (U2D2)", "group": "other",
                  "note": "Use the dynamixel_sdk / dynamixel_workbench ROS packages."},
    "serial": {"label": "USB-serial device", "group": "serial"},
}

# I2C address -> likely chips (first one has a node template)
I2C_KNOWN = {
    0x68: (["MPU6050 / MPU9250 IMU", "DS3231 clock", "ICM20948 / BMI160 IMU"], "mpu6050"), 0x69: (["MPU6050 / MPU9250 IMU (AD0 high)", "BMI323 / ICM42688 IMU"], "mpu6050"),
    0x76: (["BMP280 / BME280 pressure & temperature"], "bmx280"), 0x77: (["BMP280 / BME280 (SDO high)", "BMP180"], "bmx280"),
    0x3C: (["SSD1306 OLED display"], None), 0x3D: (["SSD1306 OLED display"], None),
    0x29: (["VL53L0X / VL53L1X / VL53L4CD / VL6180X distance", "TCS34725 colour", "TSL2591 / LTR329 light"], None), 0x40: (["PCA9685 servo driver", "INA219 / INA226 / INA3221 current", "HTU21D / Si7021"], None),
    0x48: (["ADS1115 ADC", "PCF8591"], None), 0x49: (["ADS1115 ADC"], None), 0x1E: (["HMC5883L / LIS3MDL compass"], None),
    0x0D: (["QMC5883L compass"], None), 0x53: (["ADXL345 accelerometer", "ENS160 air", "LTR390 light & UV"], None), 0x5A: (["MLX90614 IR thermometer", "CCS811 air"], None),
    0x23: (["BH1750 light"], None), 0x28: (["BNO055 IMU"], None), 0x4A: (["BNO08x IMU", "ADS1115"], None),
    0x44: (["SHT3x temperature & humidity"], None), 0x38: (["AHT10/AHT20 temperature & humidity"], None),
    0x70: (["TCA9548A I2C multiplexer", "SRF02 / MaxBotix ultrasonic distance"], None), 0x74: (["SEN0590 distance"], None), 0x33: (["SEN0628 distance matrix"], None),
    0x11: (["URM09 ultrasonic distance", "BMM150 compass"], None), 0x2A: (["C4001 people radar"], None), 0x2B: (["C4001 people radar"], None), 0x60: (["MCP4725 DAC", "Si5351 clock"], None),
    0x20: (["PCF8574 / MCP23017 I/O expander"], None), 0x27: (["PCF8574 LCD backpack"], None), 0x57: (["EEPROM (on DS3231 module)", "heart rate sensor"], None),
    0x10: (["TF-Luna / TFmini distance", "BMM150 compass", "VEML7700 light", "DFR0566 expansion hat"], None), 0x12: (["PMSA003I dust", "URM13 ultrasonic distance"], None), 0x13: (["BMM150 compass"], None),
    0x18: (["LIS3DH / LIS2DW12 / LIS331 accelerometer", "BMI088 IMU"], None), 0x19: (["LIS3DH / LIS2DW12 / LIS331 accelerometer", "BMI088 IMU"], None), 0x1C: (["MMA8451 accelerometer", "LIS3MDL compass"], None),
    0x1D: (["MMA8451 / ADXL345 accelerometer"], None), 0x2C: (["QMC5883P compass"], None), 0x30: (["MMC5603 compass"], None), 0x52: (["ENS160 air"], None),
    0x58: (["SGP30 air"], None), 0x5B: (["CCS811 air"], None), 0x62: (["SCD40 / SCD41 CO2"], None), 0x6A: (["LSM6DS / LSM9DS1 / QMI8658 IMU"], None), 0x6B: (["LSM6DS / LSM9DS1 / QMI8658 IMU"], None),
    0x0A: (["BMA220 accelerometer"], None), 0x0B: (["BMA220 accelerometer"], None), 0x0C: (["MLX90393 magnet sensor"], None), 0x0E: (["IST8310 compass"], None),
    0x14: (["BMM350 compass", "BMA400 accelerometer"], None), 0x15: (["BMM350 compass", "BMA400 accelerometer"], None), 0x36: (["AS5600 angle", "MAX17043 / MAX17048 battery gauge"], None),
    0x39: (["AS7341 / BH1745 colour", "TSL2561 light", "APDS9960 colour & gesture"], None), 0x4B: (["BNO08x IMU", "ADS1115"], None),
    0x03: (["AS3935 lightning"], None), 0x32: (["HUSKYLENS camera"], None), 0x54: (["Rotary knob SEN0502"], None),
    0x64: (["HX711 scale", "Voice recognition"], None), 0x72: (["Gesture & face sensor SEN0626"], None), 0x73: (["PAJ7620 gesture"], None),
}


def classify_usb(vid: str, pid: str, product: str = "") -> dict:
    key = f"{vid}:{pid}".lower()
    info = USB_IDS.get(key) or USB_IDS.get(f"{vid.lower()}:*")
    if info:
        return dict(info)
    p = (product or "").lower()
    if "realsense" in p:
        return {"chip": product, "guess": "realsense"}
    if "lidar" in p or "slamtec" in p:
        return {"chip": product, "guess": "rplidar"}
    if "arduino" in p:
        return {"chip": product, "guess": "serial", "maybe": ["serial", "arduino_uno"]}
    return {"chip": product or f"USB device {key}", "guess": "serial"}


def parse_scan(text: str, remembered: dict | None = None) -> dict:
    """Parse SCAN_SCRIPT output into devices the UI can show."""
    remembered = remembered or {}
    info = {"arch": "", "model": ""}
    devices, usb_all, i2c, gpio = [], [], [], []
    serial_usb = set()
    for line in (text or "").splitlines():
        f = line.split("|")
        tag = f[0]
        if tag == "INFO" and len(f) >= 3:
            info = {"arch": f[1], "model": f[2]}
        elif tag == "SER" and len(f) >= 10:
            dev, byid, rw, busy, vid, pid, man, prod, serial = f[1], f[2], f[3] == "1", f[4], f[5], f[6], f[7], f[8], f[9]
            key = (byid.rsplit("/", 1)[-1] if byid else "") or f"{vid}:{pid}:{serial or dev}"
            c = classify_usb(vid, pid, prod)
            mem = remembered.get(key, {})
            typ = mem.get("type") or c["guess"]
            serial_usb.add(f"{vid}:{pid}")
            devices.append({
                "key": key, "kind": "serial", "dev": dev, "path": byid or dev, "by_id": byid, "access": rw,
                "busy": busy not in ("", "0"), "vid": vid, "pid": pid, "manufacturer": man, "product": prod,
                "chip": c["chip"], "type": typ, "guessed": not mem.get("type"), "maybe": c.get("maybe") or [c["guess"]],
                "info": DEVICE_TYPES.get(typ, DEVICE_TYPES["serial"]), "remembered": mem,
            })
        elif tag == "USB" and len(f) >= 6:
            usb_all.append({"port": f[1], "vid": f[2], "pid": f[3], "manufacturer": f[4], "product": f[5]})
        elif tag == "VID" and len(f) >= 9:
            dev, name, rw, vid, prod = f[1], f[2], f[3] == "1", f[4], f[7]
            typ = "realsense" if ("realsense" in (name + prod).lower() or vid == "8086") else "camera"
            devices.append({"key": f"video:{name}:{dev}", "kind": "camera", "dev": dev, "path": dev, "access": rw,
                            "name": name.strip(), "type": typ, "vid": vid,
                            "info": {"label": "Intel RealSense depth camera" if typ == "realsense" else "Camera",
                                     "group": "sensor", "sensor": typ}})
        elif tag == "JS" and len(f) >= 5:
            dev, name, rw, vid = f[1], f[2], f[3] == "1", f[4]
            config = "ps3" if vid == "054c" else "xbox"
            devices.append({"key": f"js:{name}", "kind": "joystick", "dev": dev, "path": dev, "access": rw,
                            "name": name, "type": "joystick", "config": config,
                            "info": {"label": "Game controller", "group": "sensor", "sensor": "joystick"}})
        elif tag == "I2C" and len(f) >= 6:
            found = []
            for tok in f[5].split():
                try:
                    addr = int(tok, 16)
                except ValueError:
                    continue
                names, template = I2C_KNOWN.get(addr, (["Unknown device"], None))
                found.append({"addr": addr, "hex": f"0x{addr:02x}", "names": names, "template": template})
            i2c.append({"bus": int(f[1]), "name": f[2], "access": f[3] == "1", "scanned": f[4] == "1", "devices": found})
        elif tag == "GPIO" and len(f) >= 4:
            gpio.append({"chip": f[1], "label": f[2], "lines": f[3]})
    # USB things that are not serial ports or cameras (e.g. a Pico waiting in BOOTSEL mode)
    for u in usb_all:
        k = f"{u['vid']}:{u['pid']}".lower()
        if k == "2e8a:0003" and k not in serial_usb:
            devices.append({"key": "pico-bootsel", "kind": "usb", "dev": "", "path": "", "access": True, "type": "pico",
                            "chip": "Raspberry Pi Pico (BOOTSEL mode)", "info": DEVICE_TYPES["pico"], "bootsel": True})
    others = [u for u in usb_all if u["vid"] != "1d6b"]
    return {"info": info, "devices": devices, "usb": others, "i2c": i2c, "gpio": gpio, "types": DEVICE_TYPES}


# --------------------------------------------------------------------------
# micro-ROS
# --------------------------------------------------------------------------
MICROROS_DISTROS = ("humble", "jazzy", "kilted", "rolling")


def microros_distro(distro: str) -> str:
    return distro if distro in MICROROS_DISTROS else "rolling"


def platformio_ini(typ: str, env: str, distro: str, port: str, microros: bool = True) -> str:
    t = DEVICE_TYPES[typ]
    spec = t.get("mcu") if microros else (t.get("bridge") or t.get("mcu"))
    lines = [f"; Generated by ODROID ROS Studio for: {t['label']}", f"[env:{env}]",
             f"platform = {spec['platform']}", f"board = {spec['board']}", "framework = arduino",
             "monitor_speed = 115200", f"upload_port = {port}"]
    if spec.get("upload_speed"):
        lines.append(f"upload_speed = {spec['upload_speed']}")
    if spec.get("build_flags"):
        lines.append(f"build_flags = {spec['build_flags']}")
    if microros:
        lines += [f"board_microros_distro = {microros_distro(distro)}", "board_microros_transport = serial",
                  "lib_deps = https://github.com/micro-ROS/micro_ros_platformio"]
    return "\n".join(lines) + "\n"


def microros_firmware(node: str, distro: str) -> str:
    """Arduino firmware: a micro-ROS node that reconnects by itself whenever the agent (re)starts."""
    timer = ("rclc_timer_init_default(&timer, &support, RCL_MS_TO_NS(50), on_tick)"
             if microros_distro(distro) == "humble" else
             "rclc_timer_init_default2(&timer, &support, RCL_MS_TO_NS(50), on_tick, true)")
    return MICROROS_MAIN.replace("@NODE@", node).replace("@TIMER_INIT@", timer)


MICROROS_MAIN = r"""// micro-ROS firmware generated by ODROID ROS Studio.
//
// This microcontroller becomes a ROS 2 node called "@NODE@". It talks to the
// ODROID over the USB cable; the "micro-ROS agent" on the ODROID forwards
// everything to the rest of ROS.
//
//   /@NODE@/counter  (std_msgs/msg/Int32)    a number, once per second
//   /@NODE@/sensors  (std_msgs/msg/String)   I2C sensors found on this board, e.g. "0x68,0x76"
//   /@NODE@/imu      (sensor_msgs/msg/Imu)   only if an MPU6050/MPU9250 is connected (20 per second)
//   /@NODE@/led      (std_msgs/msg/Bool)     subscribe: true = LED on, false = off
//
// Sensors: connect I2C sensors to the board's default I2C pins (ESP32: SDA=21, SCL=22;
// Pico: SDA=GP4, SCL=GP5; Teensy: SDA=18, SCL=19). They are found automatically,
// also when plugged in later. ODROID ROS Studio shows what was found.
//
// The node waits for the agent and reconnects by itself if the agent restarts.
// Put your own code in on_tick() and led_callback().

#include <Arduino.h>
#include <Wire.h>
#include <micro_ros_platformio.h>

#include <rcl/rcl.h>
#include <rclc/rclc.h>
#include <rclc/executor.h>
#include <rmw_microros/rmw_microros.h>
#include <uxr/client/util/time.h>
#include <std_msgs/msg/int32.h>
#include <std_msgs/msg/bool.h>
#include <std_msgs/msg/string.h>
#include <sensor_msgs/msg/imu.h>

#ifndef LED_BUILTIN
#define LED_BUILTIN 2   // most ESP32 DevKit boards have their LED on GPIO 2
#endif

rclc_support_t support;
rcl_allocator_t allocator;
rcl_node_t node;
rcl_publisher_t counter_pub, sensors_pub, imu_pub;
rcl_subscription_t led_sub;
rcl_timer_t timer;
rclc_executor_t executor;
std_msgs__msg__Int32 counter_msg;
std_msgs__msg__Bool led_msg;
std_msgs__msg__String sensors_msg;
sensor_msgs__msg__Imu imu_msg;

char sensors_text[128] = "";   // last complete I2C scan
char scan_text[128] = "";      // scan in progress
uint8_t scan_addr = 0x08;
uint8_t mpu_addr = 0, mpu_found = 0;
bool imu_ready = false;
uint32_t ticks = 0;

enum State { WAITING_AGENT, AGENT_AVAILABLE, AGENT_CONNECTED, AGENT_DISCONNECTED } state = WAITING_AGENT;

// run X at most every MS milliseconds
#define EVERY_MS(MS, X) do { static int64_t last = -1; if (last == -1) last = uxr_millis(); \
  if (uxr_millis() - last > (MS)) { X; last = uxr_millis(); } } while (0)

// ---------- I2C sensors ----------
bool i2c_present(uint8_t addr) {
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

int read_reg(uint8_t addr, uint8_t reg) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return -1;
  if (Wire.requestFrom(addr, (uint8_t) 1) != 1) return -1;
  return Wire.read();
}

// scans a few addresses per call so the node stays responsive
void scan_step() {
  for (int i = 0; i < 8 && scan_addr < 0x78; i++, scan_addr++) {
    if (!i2c_present(scan_addr)) continue;
    size_t n = strlen(scan_text);
    if (n < sizeof(scan_text) - 6) snprintf(scan_text + n, sizeof(scan_text) - n, "%s0x%02x", n ? "," : "", scan_addr);
    if ((scan_addr == 0x68 || scan_addr == 0x69) && !mpu_found) {
      int who = read_reg(scan_addr, 0x75);   // WHO_AM_I of MPU6050 / MPU6500 / MPU9250
      if (who == 0x68 || who == 0x70 || who == 0x71 || who == 0x73) mpu_found = scan_addr;
    }
  }
  if (scan_addr >= 0x78) {   // scan finished
    strncpy(sensors_text, scan_text, sizeof(sensors_text));
    scan_text[0] = 0;
    scan_addr = 0x08;
    if (mpu_found != mpu_addr) { mpu_addr = mpu_found; imu_ready = false; }
    mpu_found = 0;
    if (mpu_addr && !imu_ready) {   // wake the MPU up
      Wire.beginTransmission(mpu_addr);
      Wire.write(0x6B);
      Wire.write(0);
      imu_ready = Wire.endTransmission() == 0;
    }
  }
}

void publish_imu() {
  Wire.beginTransmission(mpu_addr);
  Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(mpu_addr, (uint8_t) 14) != 14) { imu_ready = false; return; }
  int16_t v[7];
  for (int i = 0; i < 7; i++) {
    uint8_t hi = Wire.read();
    uint8_t lo = Wire.read();
    v[i] = (int16_t) ((hi << 8) | lo);
  }
  const float G = 9.80665f, DEG = 0.0174532925f;
  imu_msg.linear_acceleration.x = v[0] / 16384.0f * G;   // +-2 g range
  imu_msg.linear_acceleration.y = v[1] / 16384.0f * G;
  imu_msg.linear_acceleration.z = v[2] / 16384.0f * G;
  imu_msg.angular_velocity.x = v[4] / 131.0f * DEG;      // +-250 deg/s range
  imu_msg.angular_velocity.y = v[5] / 131.0f * DEG;
  imu_msg.angular_velocity.z = v[6] / 131.0f * DEG;
  int64_t ns = rmw_uros_epoch_nanos();
  imu_msg.header.stamp.sec = (int32_t) (ns / 1000000000LL);
  imu_msg.header.stamp.nanosec = (uint32_t) (ns % 1000000000LL);
  rcl_publish(&imu_pub, &imu_msg, NULL);
}

// ---------- ROS callbacks ----------
void on_tick(rcl_timer_t * t, int64_t /*last_call_time*/) {   // runs 20 times per second
  if (t == NULL) return;
  ticks++;
  scan_step();
  if (imu_ready) publish_imu();
  if (ticks % 20 == 0) {   // once per second
    rcl_publish(&counter_pub, &counter_msg, NULL);   // <- publish your own values like this
    counter_msg.data++;
  }
  if (ticks % 40 == 0) {   // every 2 seconds: which I2C sensors are connected
    sensors_msg.data.data = sensors_text;
    sensors_msg.data.size = strlen(sensors_text);
    sensors_msg.data.capacity = sizeof(sensors_text);
    rcl_publish(&sensors_pub, &sensors_msg, NULL);
  }
}

void led_callback(const void * msgin) {
  const std_msgs__msg__Bool * msg = (const std_msgs__msg__Bool *) msgin;
  digitalWrite(LED_BUILTIN, msg->data ? HIGH : LOW);   // <- react to commands here
}

bool create_entities() {
  allocator = rcl_get_default_allocator();
  if (rclc_support_init(&support, 0, NULL, &allocator) != RCL_RET_OK) return false;
  if (rclc_node_init_default(&node, "@NODE@", "", &support) != RCL_RET_OK) return false;
  if (rclc_publisher_init_default(&counter_pub, &node, ROSIDL_GET_MSG_TYPE_SUPPORT(std_msgs, msg, Int32), "@NODE@/counter") != RCL_RET_OK) return false;
  if (rclc_publisher_init_default(&sensors_pub, &node, ROSIDL_GET_MSG_TYPE_SUPPORT(std_msgs, msg, String), "@NODE@/sensors") != RCL_RET_OK) return false;
  if (rclc_publisher_init_best_effort(&imu_pub, &node, ROSIDL_GET_MSG_TYPE_SUPPORT(sensor_msgs, msg, Imu), "@NODE@/imu") != RCL_RET_OK) return false;
  if (rclc_subscription_init_default(&led_sub, &node, ROSIDL_GET_MSG_TYPE_SUPPORT(std_msgs, msg, Bool), "@NODE@/led") != RCL_RET_OK) return false;
  if (@TIMER_INIT@ != RCL_RET_OK) return false;
  executor = rclc_executor_get_zero_initialized_executor();
  if (rclc_executor_init(&executor, &support.context, 2, &allocator) != RCL_RET_OK) return false;
  rclc_executor_add_timer(&executor, &timer);
  rclc_executor_add_subscription(&executor, &led_sub, &led_msg, &led_callback, ON_NEW_DATA);
  rmw_uros_sync_session(1000);   // share the clock with the ODROID for message timestamps
  return true;
}

void destroy_entities() {
  rmw_context_t * rmw_context = rcl_context_get_rmw_context(&support.context);
  (void) rmw_uros_set_context_entity_destroy_session_timeout(rmw_context, 0);
  rcl_publisher_fini(&counter_pub, &node);
  rcl_publisher_fini(&sensors_pub, &node);
  rcl_publisher_fini(&imu_pub, &node);
  rcl_subscription_fini(&led_sub, &node);
  rcl_timer_fini(&timer);
  rclc_executor_fini(&executor);
  rcl_node_fini(&node);
  rclc_support_fini(&support);
}

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(115200);
  set_microros_serial_transports(Serial);
  Wire.begin();
  counter_msg.data = 0;
  static char frame[] = "@NODE@_imu";
  imu_msg.header.frame_id.data = frame;
  imu_msg.header.frame_id.size = strlen(frame);
  imu_msg.header.frame_id.capacity = sizeof(frame);
  imu_msg.orientation_covariance[0] = -1;   // -1 = "no orientation estimate"
}

void loop() {
  switch (state) {
    case WAITING_AGENT:   // blink slowly while waiting for the agent on the ODROID
      EVERY_MS(500, state = (rmw_uros_ping_agent(100, 1) == RMW_RET_OK) ? AGENT_AVAILABLE : WAITING_AGENT;
                    digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN)););
      break;
    case AGENT_AVAILABLE:
      state = create_entities() ? AGENT_CONNECTED : WAITING_AGENT;
      if (state == WAITING_AGENT) destroy_entities();
      break;
    case AGENT_CONNECTED:
      EVERY_MS(500, state = (rmw_uros_ping_agent(100, 3) == RMW_RET_OK) ? AGENT_CONNECTED : AGENT_DISCONNECTED;);
      if (state == AGENT_CONNECTED) rclc_executor_spin_some(&executor, RCL_MS_TO_NS(10));
      break;
    case AGENT_DISCONNECTED:
      destroy_entities();
      state = WAITING_AGENT;
      break;
  }
}
"""

BRIDGE_MAIN = r"""// Serial bridge firmware generated by ODROID ROS Studio.
//
// Boards like the Arduino Uno are too small for micro-ROS. Instead they print
// simple text lines, and the "serial_bridge" ROS node on the ODROID turns them
// into ROS topics:
//   every line "name:number" becomes a std_msgs/msg/Float32 on /arduino/<name>
//   text sent to the topic /arduino/tx arrives here as a line
//
// Out of the box: sends the value of analog pin A0 ten times per second, and
// switches the LED with the commands "LED:1" / "LED:0".

#include <Arduino.h>

String line;

void setup() {
  Serial.begin(115200);
  pinMode(LED_BUILTIN, OUTPUT);
}

void loop() {
  static unsigned long last = 0;
  if (millis() - last >= 100) {
    last = millis();
    Serial.print("A0:");
    Serial.println(analogRead(A0));      // <- add more lines like this: Serial.print("dist:"); Serial.println(d);
  }
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      line.trim();
      if (line == "LED:1") digitalWrite(LED_BUILTIN, HIGH);
      else if (line == "LED:0") digitalWrite(LED_BUILTIN, LOW);
      line = "";
    } else if (line.length() < 64) {
      line += c;
    }
  }
}
"""


def pio_bootstrap(need_udev: bool) -> str:
    udev = ""
    if need_udev:
        udev = r"""
if [ ! -f /etc/udev/rules.d/99-platformio-udev.rules ]; then
  say "Allowing uploads to this kind of board (udev rules, once)"
  curl -fsSL https://raw.githubusercontent.com/platformio/platformio-core/develop/platformio/assets/system/99-platformio-udev.rules \
    | sudo tee /etc/udev/rules.d/99-platformio-udev.rules >/dev/null
  sudo udevadm control --reload-rules && sudo udevadm trigger
fi"""
    return r"""set -e
say(){ echo; echo -e "\e[1;36m▶ $*\e[0m"; }
PIO="$HOME/.platformio/penv/bin/pio"
need=""
for t in git cmake curl; do command -v $t >/dev/null || need="$need $t"; done
python3 -c 'import ensurepip, venv' 2>/dev/null || need="$need python3-venv"
if [ -n "$need" ]; then say "Installing build tools:$need"; sudo apt-get update; sudo apt-get install -y $need; fi
if [ ! -x "$PIO" ]; then
  # the official installer: micro-ROS expects PlatformIO in ~/.platformio/penv
  say "Installing PlatformIO, the firmware build tool (once, a few minutes)"
  curl -fsSL -o /tmp/get-platformio.py https://raw.githubusercontent.com/platformio/platformio-core-installer/master/get-platformio.py
  python3 /tmp/get-platformio.py
fi
# micro_ros_platformio does not work with PlatformIO 6.2 yet (build flags became nested lists)
"$HOME/.platformio/penv/bin/python" -c 'import platformio, sys; sys.exit(0 if platformio.__version__ < "6.2" else 1)' 2>/dev/null \
  || "$HOME/.platformio/penv/bin/pip" install -q "platformio>=6.1,<6.2"
"$PIO" --version""" + udev


def flash_script(project_dir: str, port: str, typ: str, microros: bool) -> str:
    need_udev = not typ.startswith("esp32")
    first = ("the first time this downloads the compiler and builds micro-ROS: 10-30 minutes on the N2. "
             "Later builds take seconds." if microros else "the first time this downloads the compiler.")
    hint = DEVICE_TYPES[typ].get("note", "")
    return pio_bootstrap(need_udev) + f"""
cd {shlex.quote(project_dir)}
say "Building the firmware ({first})"
"$PIO" run
say "Uploading to {port}"
{f'echo "Tip: {hint}"' if hint else ''}
"$PIO" run -t upload --upload-port {shlex.quote(port)}
echo
echo -e "\\e[32m✔ Firmware uploaded.\\e[0m"
"""


def agent_install_script(distro: str) -> str:
    d = shlex.quote(distro)
    return f"""set -e
say(){{ echo; echo -e "\\e[1;36m▶ $*\\e[0m"; }}
D={d}
if (ros2 pkg prefix micro_ros_agent || (. "$HOME/microros_ws/install/local_setup.bash" && ros2 pkg prefix micro_ros_agent)) >/dev/null 2>&1; then
  echo "The micro-ROS agent is already installed."; exit 0
fi
if apt-cache show ros-$D-micro-ros-agent >/dev/null 2>&1; then
  say "Installing the micro-ROS agent from the ROS packages"
  sudo apt-get install -y ros-$D-micro-ros-agent && exit 0
fi
say "Building the micro-ROS agent from source (once; 15-40 minutes on the N2)"
for t in git cmake; do command -v $t >/dev/null || sudo apt-get install -y $t; done
ls /etc/ros/rosdep/sources.list.d 2>/dev/null | grep -q . || sudo rosdep init
rosdep update
mkdir -p "$HOME/microros_ws/src" && cd "$HOME/microros_ws"
BR=$D
git ls-remote --exit-code --heads https://github.com/micro-ROS/micro_ros_setup.git $BR >/dev/null 2>&1 || BR=rolling
[ -d src/micro_ros_setup ] || git clone --depth 1 -b $BR https://github.com/micro-ROS/micro_ros_setup.git src/micro_ros_setup
sudo apt-get update
rosdep install --from-paths src --ignore-src -y -r
colcon build --parallel-workers 1
. install/local_setup.bash
ros2 run micro_ros_setup create_agent_ws.sh
MAKEFLAGS=-j2 ros2 run micro_ros_setup build_agent.sh
echo
echo -e "\\e[32m✔ micro-ROS agent installed.\\e[0m"
"""


def probe_command(port: str) -> str:
    """Exit 0 if the device on `port` already runs micro-ROS (it opens a session with an agent)."""
    return (f"[ -f \"$HOME/microros_ws/install/local_setup.bash\" ] && . \"$HOME/microros_ws/install/local_setup.bash\"; "
            f"timeout 12 ros2 run micro_ros_agent micro_ros_agent serial --dev {shlex.quote(port)} -b 115200 -v4 2>&1 "
            f"| grep -m1 -iE 'session established|create_client'")


def i2c_names(text: str) -> list:
    """'0x68,0x76' -> [{addr, hex, names, template}]"""
    out = []
    for tok in re.split(r"[,\s]+", text or ""):
        try:
            addr = int(tok, 16)
        except ValueError:
            continue
        names, template = I2C_KNOWN.get(addr, (["Unknown I2C device"], None))
        out.append({"addr": addr, "hex": f"0x{addr:02x}", "names": names, "template": template})
    return out


def agent_run_command(port: str, baud: int) -> str:
    return (f"[ -f \"$HOME/microros_ws/install/local_setup.bash\" ] && . \"$HOME/microros_ws/install/local_setup.bash\"; "
            f"echo 'micro-ROS agent: waiting for the microcontroller on {port} (reset it if nothing happens)'; "
            f"ros2 run micro_ros_agent micro_ros_agent serial --dev {shlex.quote(port)} -b {int(baud)}")


# --------------------------------------------------------------------------
# Ready-made drivers for detected sensors
# --------------------------------------------------------------------------
def apt_ensure(distro: str, *pkgs: str) -> str:
    names = " ".join(f"ros-{distro}-{p}" for p in pkgs)
    return (f"for p in {names}; do dpkg -s $p >/dev/null 2>&1 || MISSING=\"$MISSING $p\"; done; "
            f"if [ -n \"$MISSING\" ]; then echo \"Installing:$MISSING\"; sudo apt-get update && sudo apt-get install -y $MISSING; fi; ")


LIDAR_MODELS = {"a1": 115200, "a2": 115200, "a2m12": 256000, "a3": 256000, "s1": 256000, "c1": 460800, "s2": 1000000}


def sensor_command(kind: str, spec: dict, distro: str) -> tuple[str, str]:
    dev = spec["dev"]
    q = shlex.quote(dev)
    if kind == "camera":
        return (f"Camera {dev}", apt_ensure(distro, "v4l2-camera") +
                f"ros2 run v4l2_camera v4l2_camera_node --ros-args -p video_device:={q} -p image_size:='[640,480]'")
    if kind == "realsense":
        return ("RealSense camera", apt_ensure(distro, "realsense2-camera") + "ros2 launch realsense2_camera rs_launch.py")
    if kind == "joystick":
        cfg = spec.get("config") if spec.get("config") in ("xbox", "ps3", "atk3") else "xbox"
        return (f"Drive with controller ({cfg})", apt_ensure(distro, "joy", "teleop-twist-joy") +
                f"echo 'Hold the enable button (LB on Xbox, L1 on PlayStation) and move the left stick: commands go to /cmd_vel'; "
                f"ros2 launch teleop_twist_joy teleop-launch.py joy_config:={cfg} joy_dev:={q}")
    if kind == "lidar":
        model = spec.get("model") if spec.get("model") in LIDAR_MODELS else "a1"
        return (f"RPLIDAR {model.upper()}", apt_ensure(distro, "rplidar-ros") +
                f"ros2 run rplidar_ros rplidar_node --ros-args -p serial_port:={q} -p serial_baudrate:={LIDAR_MODELS[model]} "
                f"-p frame_id:=laser -p angle_compensate:=true")
    if kind == "gps":
        return ("GPS", apt_ensure(distro, "nmea-navsat-driver") +
                f"ros2 run nmea_navsat_driver nmea_serial_driver --ros-args -p port:={q} -p baud:={int(spec.get('baud') or 9600)}")
    if kind == "hokuyo":
        return ("Hokuyo LiDAR", apt_ensure(distro, "urg-node") +
                f"ros2 run urg_node urg_node_driver --ros-args -p serial_port:={q}")
    if kind == "serial_monitor":
        baud = int(spec.get("baud") or 115200)
        return (f"Serial monitor {dev}",
                f"echo 'Showing what {dev} sends at {baud} baud. Type here to send. Stop with ■.'; "
                f"if python3 -c 'import serial' 2>/dev/null; then python3 -m serial.tools.miniterm --raw --eol LF {q} {baud}; "
                f"else stty -F {q} {baud} raw -echo && cat {q}; fi")
    raise ValueError(f"Unknown device action: {kind}")


SENSOR_KINDS = ("camera", "realsense", "joystick", "lidar", "gps", "hokuyo", "serial_monitor")

MPU6050_NODE = '''"""{name}: reads an MPU6050 / MPU9250 motion sensor (I2C) and publishes it.

Topic:      /{name}/imu   (sensor_msgs/msg/Imu: acceleration in m/s², rotation in rad/s)
Parameters: bus (I2C bus number, default {bus}), address (default {addr}), rate_hz (default 50)
Wiring (ODROID N2 header): VCC->3.3V, GND->GND, SDA->SDA, SCL->SCL.
"""
import math

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Imu

try:
    from smbus2 import SMBus
except ImportError:          # the Ubuntu package python3-smbus has the same interface
    from smbus import SMBus

PWR_MGMT_1, ACCEL_XOUT_H = 0x6B, 0x3B
G = 9.80665


def to_int16(high, low):
    value = (high << 8) | low
    return value - 65536 if value > 32767 else value


class Mpu6050(Node):
    def __init__(self):
        super().__init__('{name}')
        self.declare_parameter('bus', {bus})
        self.declare_parameter('address', {addr})
        self.declare_parameter('rate_hz', 50.0)
        self.bus = SMBus(self.get_parameter('bus').value)
        self.address = self.get_parameter('address').value
        self.bus.write_byte_data(self.address, PWR_MGMT_1, 0)      # wake the sensor up
        self.publisher = self.create_publisher(Imu, '{name}/imu', 10)
        self.timer = self.create_timer(1.0 / self.get_parameter('rate_hz').value, self.read)
        self.get_logger().info(f'Reading MPU6050 on bus {{self.get_parameter("bus").value}}, address {{hex(self.address)}}')

    def read(self):
        d = self.bus.read_i2c_block_data(self.address, ACCEL_XOUT_H, 14)
        ax, ay, az = (to_int16(d[i], d[i + 1]) / 16384.0 * G for i in (0, 2, 4))      # ±2 g range
        gx, gy, gz = (math.radians(to_int16(d[i], d[i + 1]) / 131.0) for i in (8, 10, 12))  # ±250 °/s
        msg = Imu()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = 'imu'
        msg.linear_acceleration.x, msg.linear_acceleration.y, msg.linear_acceleration.z = ax, ay, az
        msg.angular_velocity.x, msg.angular_velocity.y, msg.angular_velocity.z = gx, gy, gz
        msg.orientation_covariance[0] = -1.0     # -1 = "this sensor gives no orientation"
        self.publisher.publish(msg)


def main():
    rclpy.init()
    node = Mpu6050()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
'''

BMX280_NODE = '''"""{name}: reads a BMP280 / BME280 sensor (I2C) and publishes temperature and air pressure.

Topics:     /{name}/temperature (sensor_msgs/msg/Temperature, °C)
            /{name}/pressure    (sensor_msgs/msg/FluidPressure, Pa)
Parameters: bus (default {bus}), address (default {addr}), rate_hz (default 2)
"""
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import FluidPressure, Temperature

try:
    from smbus2 import SMBus
except ImportError:
    from smbus import SMBus


class Bmx280(Node):
    def __init__(self):
        super().__init__('{name}')
        self.declare_parameter('bus', {bus})
        self.declare_parameter('address', {addr})
        self.declare_parameter('rate_hz', 2.0)
        self.bus = SMBus(self.get_parameter('bus').value)
        self.addr = self.get_parameter('address').value
        self.read_calibration()
        self.bus.write_byte_data(self.addr, 0xF4, 0x27)   # normal mode, 1x oversampling
        self.temp_pub = self.create_publisher(Temperature, '{name}/temperature', 10)
        self.pres_pub = self.create_publisher(FluidPressure, '{name}/pressure', 10)
        self.timer = self.create_timer(1.0 / self.get_parameter('rate_hz').value, self.read)

    def read_calibration(self):
        c = self.bus.read_i2c_block_data(self.addr, 0x88, 24)
        u = lambda i: c[i] | (c[i + 1] << 8)                       # noqa: E731
        s = lambda i: u(i) - 65536 if u(i) > 32767 else u(i)       # noqa: E731
        self.t = [u(0), s(2), s(4)]
        self.p = [u(6)] + [s(i) for i in range(8, 24, 2)]

    def read(self):
        d = self.bus.read_i2c_block_data(self.addr, 0xF7, 6)
        adc_p = (d[0] << 12) | (d[1] << 4) | (d[2] >> 4)
        adc_t = (d[3] << 12) | (d[4] << 4) | (d[5] >> 4)
        # compensation formulas from the Bosch datasheet
        t1, t2, t3 = self.t
        v1 = (adc_t / 16384.0 - t1 / 1024.0) * t2
        v2 = (adc_t / 131072.0 - t1 / 8192.0) ** 2 * t3
        t_fine = v1 + v2
        celsius = t_fine / 5120.0
        p1, p2, p3, p4, p5, p6, p7, p8, p9 = self.p
        v1 = t_fine / 2.0 - 64000.0
        v2 = v1 * v1 * p6 / 32768.0 + v1 * p5 * 2.0
        v2 = v2 / 4.0 + p4 * 65536.0
        v1 = (p3 * v1 * v1 / 524288.0 + p2 * v1) / 524288.0
        v1 = (1.0 + v1 / 32768.0) * p1
        pascal = 0.0
        if v1:
            pascal = 1048576.0 - adc_p
            pascal = (pascal - v2 / 4096.0) * 6250.0 / v1
            pascal += (p9 * pascal * pascal / 2147483648.0 + pascal * p8 / 32768.0 + p7) / 16.0
        now = self.get_clock().now().to_msg()
        t = Temperature(temperature=celsius)
        t.header.stamp = now
        p = FluidPressure(fluid_pressure=pascal)
        p.header.stamp = now
        self.temp_pub.publish(t)
        self.pres_pub.publish(p)
        self.get_logger().info(f'{{celsius:.1f}} °C   {{pascal / 100:.1f}} hPa', throttle_duration_sec=5.0)


def main():
    rclpy.init()
    node = Bmx280()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
'''

I2C_GENERIC_NODE = '''"""{name}: reads bytes from an I2C device and publishes them. Start here for any I2C sensor.

Topic:      /{name}/raw  (std_msgs/msg/UInt8MultiArray)
Parameters: bus ({bus}), address ({addr}), register (0), length (2), rate_hz (5)
Look up your sensor's datasheet: which register holds the value and how to convert it.
"""
import rclpy
from rclpy.node import Node
from std_msgs.msg import UInt8MultiArray

try:
    from smbus2 import SMBus
except ImportError:
    from smbus import SMBus


class I2cReader(Node):
    def __init__(self):
        super().__init__('{name}')
        for name, default in (('bus', {bus}), ('address', {addr}), ('register', 0), ('length', 2), ('rate_hz', 5.0)):
            self.declare_parameter(name, default)
        self.bus = SMBus(self.get_parameter('bus').value)
        self.publisher = self.create_publisher(UInt8MultiArray, '{name}/raw', 10)
        self.timer = self.create_timer(1.0 / self.get_parameter('rate_hz').value, self.read)

    def read(self):
        p = lambda n: self.get_parameter(n).value   # noqa: E731
        data = self.bus.read_i2c_block_data(p('address'), p('register'), p('length'))
        self.publisher.publish(UInt8MultiArray(data=data))
        self.get_logger().info(f'register {{p("register")}}: {{data}}', throttle_duration_sec=2.0)


def main():
    rclpy.init()
    node = I2cReader()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
'''

SERIAL_BRIDGE_NODE = '''"""{name}: connects a serial device (e.g. an Arduino) to ROS.

Every line the device sends like "name:number" is published as std_msgs/msg/Float32
on /{name}/<name>; every other line goes to /{name}/rx as text.
Messages sent to /{name}/tx are written to the device as a line.
Parameters: port ({port}), baud (115200)
"""
import threading

import rclpy
import serial
from rclpy.node import Node
from std_msgs.msg import Float32, String


class SerialBridge(Node):
    def __init__(self):
        super().__init__('{name}')
        self.declare_parameter('port', '{port}')
        self.declare_parameter('baud', 115200)
        port, baud = self.get_parameter('port').value, self.get_parameter('baud').value
        self.serial = serial.Serial(port, baud, timeout=0.5)
        self.rx = self.create_publisher(String, '{name}/rx', 10)
        self.numbers = {{}}
        self.create_subscription(String, '{name}/tx', self.send, 10)
        self.get_logger().info(f'Bridging {{port}} at {{baud}} baud')
        threading.Thread(target=self.read_loop, daemon=True).start()

    def read_loop(self):
        while rclpy.ok():
            line = self.serial.readline().decode(errors='replace').strip()
            if not line:
                continue
            key, _, value = line.partition(':')
            try:
                number = float(value)
            except ValueError:
                self.rx.publish(String(data=line))
                continue
            key = ''.join(ch if ch.isalnum() or ch == '_' else '_' for ch in key) or 'value'
            if key not in self.numbers:
                self.numbers[key] = self.create_publisher(Float32, f'{name}/{{key}}', 10)
                self.get_logger().info(f'New value "{{key}}": publishing on /{name}/{{key}}')
            self.numbers[key].publish(Float32(data=number))

    def send(self, msg):
        self.serial.write((msg.data + '\\n').encode())


def main():
    rclpy.init()
    node = SerialBridge()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
'''

NODE_TEMPLATES = {
    "mpu6050": (MPU6050_NODE, ["sensor_msgs"]),
    "bmx280": (BMX280_NODE, ["sensor_msgs"]),
    "i2c": (I2C_GENERIC_NODE, ["std_msgs"]),
    "serial_bridge": (SERIAL_BRIDGE_NODE, ["std_msgs"]),
}
