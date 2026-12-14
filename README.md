# ODROID ROS Studio 2

A desktop app for writing, building and running ROS 2 code on an ODROID N2 (or any Linux board)
from your computer, over SSH. Your code lives on the board; the app gives you an editor, terminals,
one-click build/run and a live view of the ROS graph.

## Install on Ubuntu (easiest)

Download the `.deb` from the [latest release](https://github.com/ioannis-madimenos/odroid-ros-studio/releases/latest)
and double-click it, or:

```bash
wget https://github.com/ioannis-madimenos/odroid-ros-studio/releases/latest/download/odroid-ros-studio_latest_all.deb
sudo apt install ./odroid-ros-studio_latest_all.deb
```

Works on Ubuntu 22.04 and newer (and Debian 12). Everything it needs comes from Ubuntu's own repositories.
On Ubuntu 22.04 it opens in your browser; run `odroid-ros-studio --install-window` once for the desktop window.

## Install from source (any Linux)

    ./install.sh

This creates a private Python environment in `.venv`, downloads the desktop window (Qt WebEngine,
about 400 MB) and adds **ODROID ROS Studio** to your application menu plus an `odroid-ros-studio`
command. No PyCharm needed.

* `./install.sh --no-desktop`: skip the desktop window; the app opens in your web browser.
* `./install.sh --uninstall`: remove the menu entry and command.
* Without installing: `./run.sh` (desktop window) or `./run.sh --browser`.
* From PyCharm: run `studio.py` (desktop window) or `server.py` (browser).

## First connection

1. Power on the board and connect it to your network (or directly with a cable).
2. Start the app. Use **Find on network** to scan for it: boards that look like an ODROID are marked.
   Or use **Add manually** with its IP address or `odroid.local`.
3. Enter your user and password. The first time, confirm the board's fingerprint (**Trust & connect**).
4. When asked, click **Set it up** for passwordless login. From then on, one click on the board connects.

The board is saved on the start screen. If you re-flash it, the app notices that its identity changed
and offers to forget the old one.

## New to ROS? Start here

Click the **graduation-cap button** (top of the left bar) or **"New to ROS 2? Start here"**. It opens
a guided tour that needs no ROS knowledge:

1. checks ROS 2 is on the board (one-click **Install ROS 2** if not),
2. creates a ready-made `hello_ros` package, builds it,
3. runs a *talker* and a *listener* so you see two programs talking over a topic,
4. shows them in the live ROS panel, lets you change the code, and starts both with a launch file.

Steps tick themselves off as you do them, and every step explains the idea behind it. The same page has
**example projects** (temperature sensor from the board itself, driving a robot via `/cmd_vel`, an LED
service) with every line of code commented, **ROS in plain words**, and answers to common questions.

When something fails, the **Problems** tab explains the error in plain language with a fix button
(e.g. "Build now", "Install dependencies"). When the board asks for its `sudo` password, a password box
pops up. If you change code and press ▶, the app rebuilds the package first.

## Hardware: sensors and microcontrollers

Open the **Hardware** panel (USB icon). Everything here is automatic:

* **Board setup check** on every connection: ROS installed, build tools, rosdep, the board clock (the N2 has
  no clock battery), swap for building, permission to use USB/I2C/GPIO, I2C driver, and known troublemakers
  (`brltty` grabbing CH340 adapters, ModemManager blocking uploads). One **Fix** button fixes them together.
* **Devices are detected** as you plug them in: ESP32, Raspberry Pi Pico, Teensy, Arduino, cameras, RealSense,
  RPLIDAR, GPS, game controllers, plus I2C sensors on the pin header (MPU6050, BME280 and more).
  Each gets a one-click action: start the camera/LiDAR/GPS driver, drive the robot with the controller,
  or create a ready-made node for an I2C sensor.
* **micro-ROS**: when an ESP32/Pico/Teensy is plugged in, the app checks whether it already runs micro-ROS.
  If yes it starts the agent; if not, **Install micro-ROS** builds and uploads firmware (PlatformIO on the
  board) and installs the micro-ROS agent. The firmware finds **I2C sensors wired to the microcontroller**
  and reports them (shown in the panel); an MPU6050/MPU9250 is published as `/<node>/imu` automatically.
  Next time the board is plugged in, its agent starts by itself.
* **Arduino Uno/Nano/Mega** (too small for micro-ROS) get a serial bridge: a sketch plus a ROS node that
  turns lines like `temp:21.5` into topics.

ESP32 boards are the best supported; Pico, Teensy, Due and Portenta are marked experimental.

## Everyday use

| Want to… | Do this |
|---|---|
| Start a package | **New package** (Python or C++) |
| Add a node | **New node** → choose publisher / subscriber / service / blank. The file is created and registered in `setup.py` or `CMakeLists.txt` + `package.xml` |
| Edit code | **Files** panel, or `Ctrl+P` to open any file. `Ctrl+S` saves to the board |
| Build | **Build** (`Ctrl+B`), or the hammer on a package. `Ctrl+Shift+B` builds the package of the open file. Files are saved first |
| Fix errors | Compiler errors and Python tracebacks appear in **Problems** and as red underlines; click to jump to the line |
| Run | ▶ next to a node or launch file in **Packages**, or **Run** / `F5`. The ⚙ button runs with arguments (remembered). Changed packages are rebuilt first |
| Start several nodes | Package menu (⋯) → **New launch file** |
| Stop | ■ next to the running node, **Stop** in the toolbar, or `Shift+F5` (sends Ctrl-C) |
| See what's running | **ROS** panel: nodes, topics, services. Echo, rate, publish (with a message template) and call services |
| Use a shell | **Terminal**: ROS and your workspace are already sourced |
| Check the board | Status bar and **Board** panel: CPU, temperature, memory, disk; rosdep, clean, reboot, shut down |

All commands: `Ctrl+Shift+P`.

## Settings (per board)

Gear icon or **Board → Board settings**: ROS setup file (detected from `/opt/ros`), workspace folder
(default `~/ros2_ws`), build workers (keep 1–2 on the N2's 4 GB), `ROS_DOMAIN_ID`, extra colcon arguments,
editor font size and auto-save before build. Saved boards: `~/.config/odroid-ros-studio/config.json`.

## Security

* The backend listens on 127.0.0.1 only, on a random port, and needs a random token. It rejects foreign
  `Host`/`Origin` headers, so web pages you visit can't use it.
* SSH host keys are checked against `~/.ssh/known_hosts`; new boards need your confirmation.
* Passwords stay in memory only. Passwordless login uses your normal SSH key (`~/.ssh/id_ed25519`,
  created if you don't have one).

## Troubleshooting

* Window stays blank or crashes: `odroid-ros-studio --no-gpu` (or add `--no-gpu` to `Exec=` in
  `~/.local/share/applications/odroid-ros-studio.desktop`).
* Nodes/topics don't show: check the ROS setup file and `ROS_DOMAIN_ID` in Settings, or run
  **Board → Check ROS setup**.
* Debug logging: `STUDIO_DEBUG=1 odroid-ros-studio`.

## Files

* `studio.py`: desktop app (starts the backend and the window).
* `server.py`: backend (SSH, SFTP, jobs, ROS); also runs alone in browser mode.
* `examples.py`: the example projects and node templates (beginner-commented).
* `packaging/`: .deb build script and the end-to-end test. Pushing a tag `vX.Y.Z` builds, tests
  (Ubuntu 22.04 + 24.04) and publishes a release automatically (`.github/workflows/release.yml`).
* `static/`: user interface. Bundled: Monaco Editor and xterm.js (MIT).
* The previous version of the app is the first commit in the git history.
