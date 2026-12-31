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

## Install on Windows (10 or 11)

Download **`odroid-ros-studio_@VERSION@_windows_x64_setup.exe`** below and open it. It brings everything it needs and wants no
administrator rights. The file is not signed: if Windows says *Windows protected your PC*, choose **More info** → **Run anyway**.

**New in 3.5: 200 sensors, many from DFRobot, and a program that helps you use them.**

* **Add a sensor**: type its name or number (`SEN0193`, "soil"), see which wire goes where, calibrate it, and get finished blocks for it.
* Many new sensors: HUSKYLENS cameras, voice commands, gestures, cards, a scale, touch pads, twelve gases, soil and water sensors, sound, wind,
  rain and lightning, breathing and heart rate by radar, ultrasonic sensors, and many more for climate, light, motion, compass and power.
* **Show me**: show the robot what it should notice. It finds the right sensor and the right limit by itself.
* **Learn by showing**, "something is unusual", and conditions that must last for a while.
* **Make a program for all of them** writes a program for the sensors that are connected.
* Saved values are one table with a column for each sensor, and the app shows it with graphs. Values say what they mean and can fill the screen.
* The typed sentences understand more, such as "when the plant is dry warn me" or "save temperature and CO2 to file station".
* Blocks are sorted by device, the list of examples says what works with your robot, and mistakes are shown in three clear steps.
* Up to eight equal sensors work at the same time with a TCA9548A multiplexer.
* The new drivers follow the makers' documents and are tested with recorded and calculated data, not yet with real sensors.
  Gas, heart rate and lightning sensors are for learning and never to protect people.

**New in 3.4: much more for sensors, also without wheels.**

* A new group of blocks, **Detect**: somebody is there, how many and where (radar), something new in the room, something in one part of
  the room (laser scanner), shaken, tapped, dropped or turned over (motion sensor), a magnet is near, points of the compass, rising or
  falling values, and a counter for everybody who passes.
* The panel beside the blocks draws what a laser scanner and a radar see. Practice has a visitor who walks through the room.
* Ten new examples that need no wheels, such as a room guard, a people radar, a spirit level and an air warning.
* About thirty more sensors are recognized: radars LD2410, LD2412, LD2420, LD2450, SEN0395 and C4001, laser scanners from LDROBOT and
  YDLIDAR, TF-Luna, TFmini, VL53L1X, VL6180X, new motion sensors and compasses, CO2, dust and air sensors, and a small heat camera.
* A distance sensor that sees something very close no longer says "nothing there", and a sensor that stops answering is reported.
* The new drivers follow the makers' documents and are tested with recorded and calculated data, not yet with real sensors. If a
  compass, scanner or radar shows the wrong direction, blocks under **Detect** correct it.

**New in 3.3: the app runs on Windows.**

* An installer for Windows 10 (version 1809 or newer) and 11 brings everything along. The robot itself still runs Linux.
* A block you add from **Search** is saved right away. Before, it could be lost when another program opened at once.
* In practice, one push against a wall counts as one bump, not as several.
* A list of known robots (`known_hosts`) that was saved with Notepad or PowerShell is read correctly.
* On Windows, a game controller plugged into the computer does not work in practice. The one on the app's screen does.

**New in 3.2: one clear place for everything.**

* **Home** shows your robot and all your programs, with pictures of their blocks. Run any of them with one tap.
* **Search** (Ctrl K) finds blocks, programs, robots and everything the app can do. A whole sentence becomes blocks.
* **Run** simply uses your robot. **Runs on**, beside it, also offers *Practice on the screen*. Nothing starts in practice any more
  unless you choose it.
* **Stop** is one red button, in the same place on every screen, also above menus and dialogs. It also ends the ROS programs you
  started in *Tools*, and a program that started with the robot (that one starts again when the robot is switched on).
* **Robot** has everything about your robot on one page: what it has, wheels, brakes, pins, and what starts by itself.
  **Try the sensors** shows what they measure right now.
* **Dark or light look**, or like your computer. When it starts, the app connects to your robot by itself, if that needs no password.
* **Safer Stop.** Stop now also counts while a program is still on its way to the robot. In 3.1 such a program could still begin
  on a slow connection, so please update. Robots whose user has the *fish* shell can now be stopped properly too.
* The block groups have icons, the ones you need less are folded into *More blocks*, and a program you delete comes back with **Undo**.

**Where did it go?**

| Before | Now |
|---|---|
| Try it now, without a robot | **Runs on** → *Practice on the screen*, or **Help** |
| Missions | **Help** → *Missions* |
| Practice / Robot switch, robot chip | **Runs on**, beside Run |
| Your boards, Find on network, Add manually | **Home**; *Add a robot* |
| Board menu: Edit, Remove from list | **Robot** → **…** → *Change address or user*, *Forget this robot* |
| My programs, Deleted programs, Open a file | **Home**, and the **…** beside *New program* |
| Program menu: Rename, Make a copy, Earlier versions, Save as a file | the **…** beside the name; click the name to change it |
| Delete this program | *Move to the bin*, with **Undo** |
| Start by itself with the robot | *Start with* your robot in the menu of the program; **Robot** → *Starts by itself* |
| Sentence box at the bottom | the field above the block groups, and **Search** |
| Bin and zoom buttons on the canvas | drop blocks on the block groups; zoom at the bottom right; right-click → *Blocks I removed* |
| Devices, My robot, Set up my robot | **Robot** |
| Keys and version | **Help** |
| Advanced | **Tools** |
| Board settings | **Settings** → *ROS and code editor* |
| Learn ROS | **Help** → *Learn ROS 2* |

Your programs, robots and settings stay as they are.

**First run on a real robot:** lift the wheels off the ground and keep the power switch in reach. This version is tested
in the practice world, over SSH and with simulated sensors, not yet with every real sensor and motor driver.

Remove it with `sudo apt remove odroid-ros-studio` (your programs and saved robots stay in `~/.config/odroid-ros-studio`).
On Windows: **Settings** → **Apps** (they stay in `%APPDATA%\odroid-ros-studio`).
