# ODROID ROS Studio 3

Program a robot on an ODROID N2 (or any Linux board) **with building blocks**. No coding, no build step:
snap blocks together, press **Run**, and watch each block light up while the robot does it.
The app runs on **Linux** and on **Windows** 10 and 11.

* **150 blocks** for driving, sensors, detecting, smart sensors, camera, pins, servos, sound, remote control, memory, maths and ROS.
* **Home** shows your robot and all your programs. One tap runs a program, and the red **Stop** is always in the same place.
* **It knows your robot.** Tell it once how the robot drives (**Robot**, *Set up*). It finds out which wheel is which,
  measures how fast it is, and every program works without any motor settings.
* **It recognizes what is connected.** I2C chips are asked who they are, USB devices are listened to, and pins, cameras,
  laser scanners, controllers and ROS topics are found. Each one brings its own ready-made blocks under **My robot**.
* **Say it in words**: press Ctrl K and type "turn around", "don't hit anything" or "stop when you see red", and it becomes
  blocks. When it is not sure what you mean, it asks instead of guessing. The same search finds programs, robots and
  everything the app can do.
* **It checks your program** and repairs the usual mistakes with one click.
* **Wheels are not needed.** A board with a laser scanner, a radar, a compass or a motion sensor can watch a room, count who
  passes, find people, magnets, shaking and falls, or warn about bad air. The examples start with *Only sensors, no wheels needed*.
* **No robot at hand?** Run the program on the screen: rooms you can change with the mouse, pretend sensors, and eight
  **missions** that check themselves (under **Help**).
* **Nothing gets lost**: undo, earlier versions, a bin, and programs as files to share.
* **Dark or light look**, or like your computer.
* **Tools** has files, code editor, terminals, ROS and micro-ROS.

## Blocks in two minutes

1. Start the app. **Home** looks for your robot by itself: press **Connect**, or **Start without a robot**.
2. Press **New program** and pick an example. Drag blocks from the left, or type what you want in the field above the block
   groups. Right-click a block → **Try only this**.
3. The bar at the top says **Looks good** or shows tips. Click it to see them and let the app fix them.
4. Press **Run**. **Runs on**, beside it, chooses the robot, or **Practice on the screen**. The first time, let
   **Robot** → **Set up** find out about the wheels.
5. Program menu (**…**) → **Start with** your robot runs a program at power-on, without the laptop.

| Screen | What is there |
|---|---|
| **Search** (Ctrl K) | Blocks, programs, robots, and everything the app can do |
| **Home** | Your robot and your programs |
| **Program** | The blocks. Beside them the values, the camera, on-screen controls, and the program in words |
| **Robot** | What the robot has, its wheels, brakes and pins, and what starts by itself |
| **Tools** | Files, packages, terminals, ROS, hardware, and the health of the computer on the robot |
| **Help**, **Settings** | Missions, keys, what is new. Dark or light look, what happens when the app starts |

### Safety

* **Stop**, Shift F5 or the space bar halts the wheels right away, on every screen (the space bar types a space in
  **Tools** and in text fields). Closing the app or losing Wi-Fi halts them within a few seconds. A program that *starts
  with the robot* keeps running without the app. **Stop** ends it too, until the robot is switched on again.
* With a distance sensor in front, simple driving brakes by itself before an obstacle (15 cm, change it on the **Robot**
  page). This helps, but it does not see stairs, thin legs or low things. Programs that read the distance themselves
  decide for themselves.
* For the first run, lift the wheels off the ground.

While a program runs, the panel beside the blocks shows every value it uses, with graphs, the camera picture, and controls
(buttons, sliders, joystick) that appear by themselves when blocks need them. The **Robot** page has what is connected and a
clickable map of the pins. **Try the sensors** there shows what they measure right now.

### Sensors made easy

* **Add a sensor** (Robot page, or search for its name or number, such as `SEN0193`) knows about 200 sensors, most of them from DFRobot.
  It shows which wire goes to which pin, finds the sensor, helps to calibrate it, and offers finished blocks for it.
* **Make a program for all of them** writes a program for what is connected: it shows the values, saves them in one table, and warns
  you when the air is bad or the plant is dry.
* **Show me** (New program): show the robot a situation, such as your hand in front of it. It finds out which sensor notices it, and
  at which value.
* **Learn by showing**: the blocks "learn this as …" and "it looks like …" tell situations apart with all sensors together.
  "… is unusual" learns by itself what is normal.
* Values say what they mean ("CO2 1300 ppm, open a window"), have graphs for ten minutes, and fill the whole screen if you like.
  **save** makes a table with a column for each sensor, which the app shows with graphs.

Recognized by themselves:

* **Motion and gravity**: MPU6050/6500/9250, ICM20948, ICM42688, ICM42670, BMI160, BMI323, BMI088, BMX160, LSM6DS, LSM9DS1, QMI8658, BNO055,
  BNO080/085, ADXL345, LIS3DH, LIS2DW12, LIS331 and H3LIS, BMA220, BMA400, MMA8451/8452.
* **Compass and magnets**: HMC5883L, QMC5883L, QMC5883P, LIS3MDL, MMC5603, BMM150, BMM350, IST8310, MLX90393, and the compass in the
  MPU9250, ICM20948, BMX160, LSM9DS1 and BNO085.
* **Distance by light**: VL53L0X, VL53L1X, VL53L4CD/CX, VL6180X, SEN0628 (8 x 8 matrix), TF-Luna and TFmini (I2C or USB adapter), SEN0492 (RS485 adapter).
* **Distance by sound**: URM09, URM13, SRF02/SRF10 (I2C); A02YYUW, A01NYUB, URM37, URM07, US-100 (USB adapter).
  SRF08, MaxBotix I2C and SEN0590 can't say who they are: add them by name with **Add a sensor**.
* **Laser scanners** (USB): RPLIDAR A1/A2 class, LDROBOT LD06/LD19/STL-19P, LD08/LD14, YDLIDAR X2/X3/X4/G2/Tmini, LDS-01, COIN-D4.
* **mmWave radars that find people** (USB adapter): LD2410, LD2412, LD2420, LD2450/RD-03D (with everybody's place), LD2460, SEN0395,
  C4001 (also on the I2C pins); C1001/MR60BHA1 and MR60BHA2 (also breathing and heart rate), MR24HPC1, and LD2451 for cars.
* **Sensors that think**: HUSKYLENS (SEN0305) and HUSKYLENS 2 (SEN0638) cameras, voice recognition (SEN0539), gestures (PAJ7620/SEN0315,
  APDS9960, SEN0626, which also counts faces), card reader PN532, touch pads MPR121, turning knob SEN0502, scale (HX711, KIT0176), heart rate
  (SEN0344), rain gauge (SEN0575), lightning (AS3935/SEN0290). HUSKYLENS 2 and the PN532 need a USB adapter.
* **Air, weather and heat**: SCD40/41, MH-Z19 and SEN0220 (CO2), SGP30, SGP40/41, CCS811, ENS160, PMSA003I, PMS5003 and SEN0177 (dust), SEN0460,
  BMP280/BME280, BME680/688, BMP388/390, LPS22, SHT2x/3x/4x, HDC1080, AHT20, SEN0500/0501, LM75, DS18B20, MLX90614, AMG8833.
* **Gases** (DFRobot SEN0465 to SEN0476, SEN0321, SEN0322): oxygen, carbon monoxide, ozone, ammonia and eight others. Never use them to protect people.
* **Light, UV and colour**: BH1750, VEML7700, LTR390 (also SEN0540), LTR308, LTR329, VEML6075, TSL2561, TSL2591, MAX44009, TCS34725, BH1745, AS7341.
* **Power**: INA219, INA226, INA228/238, INA260, INA3221 (three channels), MAX17043/17048 battery gauge.
* **On an analog input or a pin, you say what it is**: soil moisture, pH, TDS, turbidity, conductivity, oxygen and redox in water, sound, gas (MQ), wind, UV,
  water pressure, turning knobs; motion (PIR), water, magnet, vibration, flame, touch and other on/off sensors.
* **And**: the multiplexer TCA9548A (eight equal sensors at once), ADS1115 and DFRobot's IO expansion hat (analog inputs), AS5600 (angle), DS3231, PCA9685 servo boards, SSD1306 displays, GPS receivers, USB cameras and game
  controllers, any Arduino that prints `name:value` lines, and ROS topics (also from micro-ROS boards). HC-SR04, buttons, LEDs,
  buzzers, servos and L298N motor drivers connect to pins you choose.

The drivers are written from the makers' documents and tested with recorded and calculated data, not with real devices. DFRobot's names and numbers
only say which sensor is meant; this project does not belong to DFRobot.
If a compass turns the wrong way or a scanner looks backwards, there are blocks to calibrate or turn it.

Wheels: a motor driver on pins, or a ROS robot (`/cmd_vel` or another topic, chosen in the set-up). At power-on a program
waits up to three minutes for the driver of a ROS robot. Camera, voice and display blocks need small helper packages; the app offers to install them.

## Install on Ubuntu (easiest)

Download the `.deb` from the [latest release](https://github.com/ioannis-madimenos/odroid-ros-studio/releases/latest)
and double-click it, or:

```bash
wget https://github.com/ioannis-madimenos/odroid-ros-studio/releases/latest/download/odroid-ros-studio_latest_all.deb
sudo apt install ./odroid-ros-studio_latest_all.deb
```

Works on Ubuntu 22.04 and newer (and Debian 12). Everything it needs comes from Ubuntu's own repositories.
On Ubuntu 22.04 it opens in your browser; run `odroid-ros-studio --install-window` once for the desktop window.

## Install on Windows (10 or 11)

Download [odroid-ros-studio_latest_windows_x64_setup.exe](https://github.com/ioannis-madimenos/odroid-ros-studio/releases/latest/download/odroid-ros-studio_latest_windows_x64_setup.exe)
and open it. It brings everything it needs, wants no administrator rights, and adds **ODROID ROS Studio** to the Start menu.

* The file is not signed, so Windows may say *Windows protected your PC*: choose **More info** → **Run anyway**.
* To update, open the newer setup file. To remove the app: **Settings** → **Apps**. Your programs and saved robots stay in both cases.
* It needs a 64-bit Windows 10 (version 1809) or newer, and about 450 MB on the disk.
* A game controller works when it is plugged into the robot. In practice on Windows, use the one on the app's screen.

## Install from source (any Linux, or Windows)

    ./install.sh

This creates a private Python environment in `.venv`, downloads the desktop window (Qt WebEngine,
about 400 MB) and adds **ODROID ROS Studio** to your application menu plus an `odroid-ros-studio`
command. No PyCharm needed.

* `./install.sh --no-desktop`: skip the desktop window; the app opens in your web browser.
* `./install.sh --uninstall`: remove the menu entry and command.
* Without installing: `./run.sh` (desktop window) or `./run.sh --browser`.
* On Windows, with Python 3.10 or newer from [python.org](https://www.python.org/downloads/): `powershell -ExecutionPolicy Bypass -File install.ps1`
  (also with `-NoDesktop` or `-Uninstall`), or `run.bat` without installing.
* From PyCharm: run `studio.py` (desktop window) or `server.py` (browser).

## Connecting to the robot

1. Power on the robot and connect it to your network (or directly with a cable).
2. Start the app. The first time it looks for robots by itself. Not in the list? Choose **Type its address** and enter the
   IP address or `odroid.local`. For another robot later: **Add a robot** on Home.
3. Press **Connect** and type your user name and password. The first time, confirm the robot's fingerprint.
4. When asked, set up login without a password. From then on the app connects by itself when it starts (you can switch
   that off under **Settings**).

If you install the robot's system again, the app notices that its identity changed and offers to forget the old one.

## Tools: new to ROS? Start here

Connect the robot, then open **Help** → **Learn ROS 2**. It opens
a guided tour that needs no ROS knowledge:

1. checks ROS 2 is on the robot (one-click **Install ROS 2** if not),
2. creates a ready-made `hello_ros` package, builds it,
3. runs a *talker* and a *listener* so you see two programs talking over a topic,
4. shows them in the live ROS panel, lets you change the code, and starts both with a launch file.

Steps tick themselves off as you do them, and every step explains the idea behind it. The same page has
**example projects** (temperature sensor of the robot itself, driving a robot via `/cmd_vel`, an LED
service) with every line of code commented, **ROS in plain words**, and answers to common questions.

When something fails, the **Problems** tab explains the error in plain language with a fix button
(e.g. "Build now", "Install dependencies"). When the robot asks for its `sudo` password, a password box
pops up. If you change code and press ▶, the app rebuilds the package first.

## Hardware: sensors and microcontrollers

Open **Tools** → **Hardware**. Everything here is automatic:

* **Setup check** on every connection: ROS installed, build tools, rosdep, the clock (the N2 has
  no clock battery), swap for building, permission to use USB/I2C/GPIO, I2C driver, and known troublemakers
  (`brltty` grabbing CH340 adapters, ModemManager blocking uploads). One **Fix** button fixes them together.
* **Devices are detected** as you plug them in: ESP32, Raspberry Pi Pico, Teensy, Arduino, cameras, RealSense,
  RPLIDAR, GPS, game controllers, plus I2C sensors on the pin header (MPU6050, BME280 and more).
  Each gets a one-click action: start the camera/LiDAR/GPS driver, drive the robot with the controller,
  or create a ready-made node for an I2C sensor.
* **micro-ROS**: when an ESP32/Pico/Teensy is plugged in, the app checks whether it already runs micro-ROS.
  If yes it starts the agent; if not, **Install micro-ROS** builds and uploads firmware (PlatformIO on the
  robot) and installs the micro-ROS agent. The firmware finds **I2C sensors wired to the microcontroller**
  and reports them (shown in the panel); an MPU6050/MPU9250 is published as `/<node>/imu` automatically.
  Next time the ESP32 is plugged in, its agent starts by itself.
* **Arduino Uno/Nano/Mega** (too small for micro-ROS) get a serial bridge: a sketch plus a ROS node that
  turns lines like `temp:21.5` into topics.

ESP32 boards are the best supported; Pico, Teensy, Due and Portenta are marked experimental.

## Tools: everyday use

| Want to… | Do this |
|---|---|
| Start a package | **New package** (Python or C++) |
| Add a node | **New node** → choose publisher / subscriber / service / blank. The file is created and registered in `setup.py` or `CMakeLists.txt` + `package.xml` |
| Edit code | **Files** panel, or `Ctrl+P` to open any file. `Ctrl+S` saves to the robot |
| Build | **Build** (`Ctrl+B`), or the hammer on a package. `Ctrl+Shift+B` builds the package of the open file. Files are saved first |
| Fix errors | Compiler errors and Python tracebacks appear in **Problems** and as red underlines; click to jump to the line |
| Run | ▶ next to a node or launch file in **Packages**, or **Run** / `F5`. The ⚙ button runs with arguments (remembered). Changed packages are rebuilt first |
| Start several nodes | Package menu (⋯) → **New launch file** |
| Stop | ■ next to the running node, the red **Stop**, or `Shift+F5` (sends Ctrl-C) |
| See what's running | **ROS** panel: nodes, topics, services. Echo, rate, publish (with a message template) and call services |
| Use a shell | **Terminal**: ROS and your workspace are already sourced |
| Check the computer on the robot | Status bar and **Computer** panel: CPU, temperature, memory, disk; rosdep, clean, reboot, shut down |

All commands: `Ctrl+Shift+P`. `Ctrl+K` finds them too.

## ROS settings (per robot)

**Settings → ROS and code editor**, or **Robot → ROS settings**: ROS setup file (detected from `/opt/ros`), workspace folder
(default `~/ros2_ws`), build workers (keep 1–2 on the N2's 4 GB), `ROS_DOMAIN_ID`, extra colcon arguments,
editor font size and auto-save before build. Saved robots: `~/.config/odroid-ros-studio/config.json`
(Windows: `%APPDATA%\odroid-ros-studio\config.json`).

## Security

* The backend listens on 127.0.0.1 only, on a random port, and needs a random token. It rejects foreign
  `Host`/`Origin` headers, so web pages you visit can't use it.
* SSH host keys are checked against `~/.ssh/known_hosts`; new robots need your confirmation.
* Passwords stay in memory only. Passwordless login uses your normal SSH key (`~/.ssh/id_ed25519`,
  created if you don't have one).

## Troubleshooting

* Window stays blank or crashes: `odroid-ros-studio --no-gpu` (or add `--no-gpu` to `Exec=` in
  `~/.local/share/applications/odroid-ros-studio.desktop`). On Windows: **ODROID ROS Studio (safe mode)** in the Start menu.
* The app does not start on Windows: what went wrong is in `%LOCALAPPDATA%\odroid-ros-studio\studio.log`.
* Nodes/topics don't show: check the ROS setup file and `ROS_DOMAIN_ID` under **Settings → ROS and code editor**, or
  press `Ctrl+K` in Tools and type **Check ROS setup**.
* Debug logging: `STUDIO_DEBUG=1 odroid-ros-studio`.

## Files

* `studio.py`: desktop app (starts the backend and the window).
* `computer.py`: what Linux and Windows do differently on your computer.
* `server.py`: backend (SSH, SFTP, jobs, ROS); also runs alone in browser mode.
* `blocks_runtime.py`: runs block programs on the robot (sensor drivers, driving, camera, practice world). `blocks_api.py`: its server side.
* `static/blocks_defs.js`: the table of all blocks. Add a line there to add a block. `blocks_lang.js` understands sentences.
* `tests/run.sh`, `node tests/lang.test.js`: tests, no hardware needed.
* `examples.py`: the example projects and node templates (beginner-commented).
* `packaging/`: .deb build script, the Windows installer (`packaging/windows/build.py`, runs on Linux too) and the end-to-end test.
  Pushing a tag `vX.Y.Z` builds, tests (Ubuntu 22.04 + 24.04, Windows) and publishes a release automatically (`.github/workflows/release.yml`).
  The same without a tag: **Actions** → *Build, test and release* → **Run workflow** with *Publish* on; it takes the version from `VERSION`.
* `static/`: user interface. Bundled: Blockly (Apache-2.0), Monaco Editor and xterm.js (MIT).
* The previous version of the app is the first commit in the git history.
