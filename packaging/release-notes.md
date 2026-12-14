## Install on Ubuntu (22.04 or newer)

Download **`odroid-ros-studio_@VERSION@_all.deb`** below, then double-click it, or in a terminal:

```bash
wget https://github.com/ioannis-madimenos/odroid-ros-studio/releases/latest/download/odroid-ros-studio_latest_all.deb
sudo apt install ./odroid-ros-studio_latest_all.deb
```

Then start **ODROID ROS Studio** from the application menu.

On **Ubuntu 22.04** the built-in window engine is too old for the editor, so the app opens in your web
browser. For the desktop window run once: `odroid-ros-studio --install-window` (about 400 MB). `apt` installs everything it needs
(Python, SSH and the Qt window) from Ubuntu's own repositories.

New to ROS 2? After connecting to your board, click **Start here** for a 10-minute guided tour.

**New in this version:** the Hardware panel checks the board setup on every connection (with one-click
fixes), detects microcontrollers, cameras, LiDARs, GPS, game controllers and I2C sensors as you plug them
in, and installs **micro-ROS** on ESP32 / Raspberry Pi Pico / Teensy boards with one click. The micro-ROS
firmware reports the I2C sensors wired to the microcontroller and publishes an MPU6050 IMU automatically.

Remove it with `sudo apt remove odroid-ros-studio` (your saved boards stay in `~/.config/odroid-ros-studio`).
