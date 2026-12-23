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

**New in 3.1: it knows your robot, and it helps you.**

* **Set up my robot**: five short steps find out which wheel is which and how fast the robot is. Every program uses it.
* **Program check**: usual mistakes are explained and repaired with one click.
* **Understands normal sentences** such as "turn around" or "stop when you see red", and asks when it is not sure.
* **Missions**: eight small challenges that check themselves. Practice has five rooms you can change with the mouse.
* **Brakes by itself** before obstacles when a front sensor is connected, and always says why a program ended.
* **Nothing gets lost**: undo, earlier versions, a bin, and programs as files you can share.
* Fixed: "Avoid obstacles" could get stuck in the practice room, and some coloured balls could not be reached.

**First run on a real robot:** lift the wheels off the ground and keep the power switch in reach. This version is tested
in the practice world, over SSH and with simulated sensors, not yet with every real sensor and motor driver.

Remove it with `sudo apt remove odroid-ros-studio` (your saved boards stay in `~/.config/odroid-ros-studio`).
