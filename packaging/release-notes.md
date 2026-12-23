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

**New in version 3: building blocks.** Robot programs are now made by snapping blocks together, or by typing plain
sentences. The app recognizes connected sensors, pins, cameras and controllers and offers blocks for them. A practice
robot on the screen lets you try everything without hardware. All earlier tools are under **Advanced**.

**First run on a real robot:** lift the wheels off the ground and keep the power switch in reach. The blocks are tested
in the practice world, over SSH and with simulated sensors, not yet with every real sensor and motor driver.

Remove it with `sudo apt remove odroid-ros-studio` (your saved boards stay in `~/.config/odroid-ros-studio`).
