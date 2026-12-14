## Install on Ubuntu (22.04 or newer)

Download **`odroid-ros-studio_@VERSION@_all.deb`** below, then double-click it, or in a terminal:

```bash
wget https://github.com/ioannis-madimenos/odroid-ros-studio/releases/latest/download/odroid-ros-studio_latest_all.deb
sudo apt install ./odroid-ros-studio_latest_all.deb
```

Then start **ODROID ROS Studio** from the application menu. `apt` installs everything it needs
(Python, SSH and the Qt window) from Ubuntu's own repositories.

New to ROS 2? After connecting to your board, click **Start here** for a 10-minute guided tour.

Remove it with `sudo apt remove odroid-ros-studio` (your saved boards stay in `~/.config/odroid-ros-studio`).
