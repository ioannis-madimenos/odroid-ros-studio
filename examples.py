"""Ready-made beginner projects and node templates for ODROID ROS Studio.

Every file here is written for people who are new to ROS 2: the code is short and
explained line by line in comments. All examples are Python (ament_python) packages
that only use packages included in a normal ROS 2 install (ros-<distro>-ros-base).
"""
from __future__ import annotations

# --------------------------------------------------------------------------
# Package skeleton (ament_python)
# --------------------------------------------------------------------------
PACKAGE_XML = """<?xml version="1.0"?>
<?xml-model href="http://download.ros.org/schema/package_format3.xsd" schematypens="http://www.w3.org/2001/XMLSchema"?>
<!-- package.xml describes your package: its name, what it needs (dependencies) and how to build it. -->
<package format="3">
  <name>{pkg}</name>
  <version>0.1.0</version>
  <description>{description}</description>
  <maintainer email="you@example.com">you</maintainer>
  <license>Apache-2.0</license>

  <!-- Other ROS packages this code uses. "rosdep" can install them for you. -->
{depends}
  <exec_depend>launch</exec_depend>
  <exec_depend>launch_ros</exec_depend>

  <export>
    <build_type>ament_python</build_type>
  </export>
</package>
"""

SETUP_PY = """# setup.py tells the build tool (colcon) how to install this Python package.
# The important part for you is "console_scripts" at the bottom: every line there
# makes one node you can start with:   ros2 run {pkg} <name>
from glob import glob

from setuptools import find_packages, setup

package_name = '{pkg}'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        # install the launch files, so "ros2 launch {pkg} <file>" can find them
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='you',
    maintainer_email='you@example.com',
    description='{description}',
    license='Apache-2.0',
    entry_points={{
        'console_scripts': [
{scripts}
        ],
    }},
)
"""

SETUP_CFG = """[develop]
script_dir=$base/lib/{pkg}
[install]
install_scripts=$base/lib/{pkg}
"""


def launch_file(pkg: str, nodes: list[dict], comment: str = "") -> str:
    """A launch file that starts several nodes at once (each dict: executable, name?, parameters?)."""
    lines = []
    for n in nodes:
        params = n.get("parameters")
        p = f"\n            parameters=[{params!r}]," if params else ""
        lines.append(f"""        Node(
            package='{pkg}',
            executable='{n['executable']}',
            name='{n.get('name', n['executable'])}',
            output='screen',  # show this node's messages in the Output panel{p}
        ),""")
    body = "\n".join(lines)
    return f'''"""Launch file: starts several nodes together with one command.

{comment}
Start it with the ▶ button next to it in the Packages panel
(or in a terminal:  ros2 launch {pkg} <this file>).
"""
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    return LaunchDescription([
{body}
    ])
'''


# --------------------------------------------------------------------------
# Example projects
# --------------------------------------------------------------------------
HELLO_TALKER = '''"""talker: sends a text message on the topic /chatter twice per second.

A *node* is one running program. A *topic* is a named channel: any node can
publish (send) messages to it, and any node can subscribe (listen) to it.
"""
import rclpy                       # the ROS 2 library for Python
from rclpy.node import Node        # every ROS program is built from Node objects
from std_msgs.msg import String    # the message type we send: a simple piece of text


class Talker(Node):
    def __init__(self):
        # 'talker' is the name this node gets in the ROS graph (see the ROS panel)
        super().__init__('talker')

        # A publisher sends messages: type String, topic 'chatter', queue of 10 messages
        self.publisher = self.create_publisher(String, 'chatter', 10)

        # A timer calls self.say_hello every 0.5 seconds
        self.timer = self.create_timer(0.5, self.say_hello)
        self.count = 0

    def say_hello(self):
        msg = String()
        msg.data = f'Hello from the ODROID! #{self.count}'   # <- try changing this text
        self.publisher.publish(msg)                          # send it
        self.get_logger().info(f'Sent: "{msg.data}"')        # print it in the Output panel
        self.count += 1


def main():
    rclpy.init()               # start ROS
    node = Talker()
    try:
        rclpy.spin(node)       # keep running and handle the timer until you press Stop
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
'''

HELLO_LISTENER = '''"""listener: prints every message that arrives on the topic /chatter."""
import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class Listener(Node):
    def __init__(self):
        super().__init__('listener')
        # A subscription listens to a topic. Every message that arrives is
        # passed to self.on_message. Type and topic name must match the talker.
        self.subscription = self.create_subscription(String, 'chatter', self.on_message, 10)
        self.get_logger().info('Waiting for messages on /chatter ...')

    def on_message(self, msg: String):
        self.get_logger().info(f'I heard: "{msg.data}"')


def main():
    rclpy.init()
    node = Listener()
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

TEMP_PUBLISHER = '''"""temperature_sensor: reads the ODROID's CPU temperature and publishes it.

This is how a real sensor node works: read a value from the hardware, put it
in a standard message, publish it. Here the "sensor" is the board's own
thermometer, so it works without any extra hardware.

Topic:      /board/temperature   (sensor_msgs/msg/Temperature, in °C)
Parameter:  period_s  - seconds between readings (default 1.0)
"""
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Temperature

SENSOR_FILE = '/sys/class/thermal/thermal_zone0/temp'   # Linux reports milli-degrees here


class TemperatureSensor(Node):
    def __init__(self):
        super().__init__('temperature_sensor')
        # A *parameter* is a setting you can change without editing the code, e.g.
        #   ros2 run board_monitor temperature_sensor --ros-args -p period_s:=0.2
        self.declare_parameter('period_s', 1.0)
        period = self.get_parameter('period_s').value

        self.publisher = self.create_publisher(Temperature, 'board/temperature', 10)
        self.timer = self.create_timer(period, self.read_and_publish)
        self.get_logger().info(f'Publishing the CPU temperature every {period} s')

    def read_and_publish(self):
        try:
            with open(SENSOR_FILE) as f:
                celsius = int(f.read().strip()) / 1000.0
        except OSError as err:
            self.get_logger().error(f'Cannot read {SENSOR_FILE}: {err}')
            return
        msg = Temperature()
        msg.header.stamp = self.get_clock().now().to_msg()   # when it was measured
        msg.header.frame_id = 'odroid_cpu'                    # where it was measured
        msg.temperature = celsius
        self.publisher.publish(msg)
        self.get_logger().info(f'CPU temperature: {celsius:.1f} °C')


def main():
    rclpy.init()
    node = TemperatureSensor()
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

TEMP_ALARM = '''"""temperature_alarm: listens to /board/temperature and warns when it gets too hot.

Parameter:  limit_c - warning limit in °C (default 60.0)
Try it:  run with a low limit so it triggers:  --ros-args -p limit_c:=30.0
"""
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Temperature


class TemperatureAlarm(Node):
    def __init__(self):
        super().__init__('temperature_alarm')
        self.declare_parameter('limit_c', 60.0)
        self.subscription = self.create_subscription(
            Temperature, 'board/temperature', self.check, 10)
        self.hot = False

    def check(self, msg: Temperature):
        limit = self.get_parameter('limit_c').value   # read it each time: can be changed live
        if msg.temperature > limit and not self.hot:
            self.get_logger().warn(f'TOO HOT: {msg.temperature:.1f} °C (limit {limit} °C)')
            self.hot = True
        elif msg.temperature <= limit and self.hot:
            self.get_logger().info(f'Back to normal: {msg.temperature:.1f} °C')
            self.hot = False


def main():
    rclpy.init()
    node = TemperatureAlarm()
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

SQUARE_DRIVER = '''"""square_driver: drives a robot in a square by publishing velocity commands.

Almost every ROS robot base listens to the topic /cmd_vel. It takes a
geometry_msgs/msg/Twist message:
    linear.x   = forward speed in metres per second (negative = backwards)
    angular.z  = turning speed in radians per second (positive = turn left)
Your motor driver node reads these and turns the wheels. Without a robot,
start "cmd_vel_monitor" to see what the robot *would* do.
"""
import math

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node

FORWARD_SPEED = 0.15            # m/s   - keep it slow while testing!
TURN_SPEED = 0.5                # rad/s
SIDE_TIME = 3.0                 # seconds driving straight per side
TURN_TIME = (math.pi / 2) / TURN_SPEED   # seconds needed to turn 90 degrees


class SquareDriver(Node):
    def __init__(self):
        super().__init__('square_driver')
        self.publisher = self.create_publisher(Twist, 'cmd_vel', 10)
        self.state = 'forward'
        self.state_started = self.now()
        self.timer = self.create_timer(0.1, self.step)   # send commands 10 times per second

    def now(self):
        return self.get_clock().now().nanoseconds / 1e9

    def step(self):
        elapsed = self.now() - self.state_started
        cmd = Twist()
        if self.state == 'forward':
            cmd.linear.x = FORWARD_SPEED
            if elapsed > SIDE_TIME:
                self.switch('turn')
        else:
            cmd.angular.z = TURN_SPEED
            if elapsed > TURN_TIME:
                self.switch('forward')
        self.publisher.publish(cmd)

    def switch(self, state):
        self.get_logger().info(f'Now: {state}')
        self.state, self.state_started = state, self.now()

    def stop_robot(self):
        self.publisher.publish(Twist())   # all zeros = stop. Always stop the robot on exit!


def main():
    rclpy.init()
    node = SquareDriver()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.stop_robot()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
'''

CMD_VEL_MONITOR = '''"""cmd_vel_monitor: explains the velocity commands on /cmd_vel in plain words.

Use it to test any node that drives a robot, even without the robot.
"""
import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node


class CmdVelMonitor(Node):
    def __init__(self):
        super().__init__('cmd_vel_monitor')
        self.subscription = self.create_subscription(Twist, 'cmd_vel', self.describe, 10)
        self.last = None

    def describe(self, cmd: Twist):
        if cmd.linear.x > 0.01:
            move = f'forward {cmd.linear.x:.2f} m/s'
        elif cmd.linear.x < -0.01:
            move = f'backward {-cmd.linear.x:.2f} m/s'
        else:
            move = 'not driving'
        if cmd.angular.z > 0.01:
            turn = 'turning left'
        elif cmd.angular.z < -0.01:
            turn = 'turning right'
        else:
            turn = 'straight'
        text = f'Robot would be {move}, {turn}'
        if text != self.last:              # only print when something changes
            self.get_logger().info(text)
            self.last = text


def main():
    rclpy.init()
    node = CmdVelMonitor()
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

LED_SERVER = '''"""led_server: a service that switches a (pretend) LED on or off.

A *service* is like asking a question and waiting for the answer, instead of
broadcasting on a topic. This node offers the service /led/set of type
std_srvs/srv/SetBool:   request: data (true = on)   ->   response: success, message

Try it from the ROS panel: Services -> /led/set -> Call it.
To drive a real LED, put your GPIO code where it says "hardware goes here".
"""
import rclpy
from rclpy.node import Node
from std_srvs.srv import SetBool


class LedServer(Node):
    def __init__(self):
        super().__init__('led_server')
        self.led_on = False
        self.service = self.create_service(SetBool, 'led/set', self.handle_request)
        self.get_logger().info('Service /led/set is ready')

    def handle_request(self, request, response):
        self.led_on = request.data
        # hardware goes here (for example write to a GPIO pin)
        response.success = True
        response.message = 'LED is now ' + ('ON' if self.led_on else 'OFF')
        self.get_logger().info(response.message)
        return response


def main():
    rclpy.init()
    node = LedServer()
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

LED_BLINKER = '''"""led_blinker: calls the /led/set service every second to make the LED blink."""
import rclpy
from rclpy.node import Node
from std_srvs.srv import SetBool


class LedBlinker(Node):
    def __init__(self):
        super().__init__('led_blinker')
        self.client = self.create_client(SetBool, 'led/set')
        self.on = False
        self.timer = self.create_timer(1.0, self.toggle)

    def toggle(self):
        if not self.client.service_is_ready():
            self.get_logger().info('Waiting for the led_server node...')
            return
        self.on = not self.on
        request = SetBool.Request()
        request.data = self.on
        future = self.client.call_async(request)          # ask, don't wait here
        future.add_done_callback(self.on_answer)          # called when the answer arrives

    def on_answer(self, future):
        self.get_logger().info(f'Server answered: {future.result().message}')


def main():
    rclpy.init()
    node = LedBlinker()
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

EXAMPLES = {
    "hello_ros": {
        "title": "Hello ROS",
        "summary": "Two programs talking: a talker sends messages, a listener prints them.",
        "learn": ["nodes", "topics", "publish & subscribe", "launch files"],
        "description": "Hello ROS: a talker and a listener",
        "depends": ["rclpy", "std_msgs"],
        "nodes": {"talker": HELLO_TALKER, "listener": HELLO_LISTENER},
        "launch": {"hello.launch.py": ([{"executable": "talker"}, {"executable": "listener"}],
                                       "Starts the talker and the listener together.")},
        "open": "talker",
    },
    "board_monitor": {
        "title": "Board temperature monitor",
        "summary": "A real sensor node: reads the ODROID's temperature, plus an alarm that warns when it's hot.",
        "learn": ["sensor data", "standard messages", "parameters"],
        "description": "Publishes the board temperature and warns when it is too hot",
        "depends": ["rclpy", "sensor_msgs"],
        "nodes": {"temperature_sensor": TEMP_PUBLISHER, "temperature_alarm": TEMP_ALARM},
        "launch": {"monitor.launch.py": ([{"executable": "temperature_sensor", "parameters": {"period_s": 1.0}},
                                          {"executable": "temperature_alarm", "parameters": {"limit_c": 60.0}}],
                                         "Starts the sensor and the alarm. Change the parameters below and launch again.")},
        "open": "temperature_sensor",
    },
    "robot_mover": {
        "title": "Drive in a square",
        "summary": "Send speed commands on /cmd_vel, the topic robot motor drivers listen to. Includes a monitor so it works without a robot.",
        "learn": ["moving a robot", "/cmd_vel and Twist", "timers"],
        "description": "Drives a robot in a square using /cmd_vel",
        "depends": ["rclpy", "geometry_msgs"],
        "nodes": {"square_driver": SQUARE_DRIVER, "cmd_vel_monitor": CMD_VEL_MONITOR},
        "launch": {"square.launch.py": ([{"executable": "square_driver"}, {"executable": "cmd_vel_monitor"}],
                                        "Starts the driver and the monitor (remove the monitor when you use a real robot).")},
        "open": "square_driver",
    },
    "led_switch": {
        "title": "LED switch service",
        "summary": "Ask a node to do something and get an answer back, using a service.",
        "learn": ["services", "clients", "requests & responses"],
        "description": "A service that switches an LED, and a client that blinks it",
        "depends": ["rclpy", "std_srvs"],
        "nodes": {"led_server": LED_SERVER, "led_blinker": LED_BLINKER},
        "launch": {"blink.launch.py": ([{"executable": "led_server"}, {"executable": "led_blinker"}],
                                       "Starts the LED service and the blinker.")},
        "open": "led_server",
    },
}


def example_files(example_id: str, pkg: str) -> dict:
    """Return {relative path: content} for an example package named `pkg`."""
    ex = EXAMPLES[example_id]
    files = {
        "package.xml": PACKAGE_XML.format(pkg=pkg, description=ex["description"],
                                          depends="\n".join(f"  <depend>{d}</depend>" for d in ex["depends"])),
        "setup.py": SETUP_PY.format(pkg=pkg, description=ex["description"].replace("'", ""),
                                    scripts="\n".join(f"            '{n} = {pkg}.{n}:main'," for n in ex["nodes"])),
        "setup.cfg": SETUP_CFG.format(pkg=pkg),
        f"resource/{pkg}": "",
        f"{pkg}/__init__.py": "",
    }
    for name, code in ex["nodes"].items():
        files[f"{pkg}/{name}.py"] = code
    for fname, (nodes, comment) in ex["launch"].items():
        files[f"launch/{fname}"] = launch_file(pkg, nodes, comment)
    return files


# --------------------------------------------------------------------------
# "New node" templates (beginner-commented)
# --------------------------------------------------------------------------
_MAIN_PY = '''

def main():
    rclpy.init()               # start ROS
    node = {cls}()
    try:
        rclpy.spin(node)       # run until you press Stop
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
'''

PY_TEMPLATES = {
    "publisher": ("std_msgs", '''"""{name}: publishes (sends) a text message on the topic "chatter" twice per second."""
import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class {cls}(Node):
    def __init__(self):
        super().__init__('{name}')                       # the node's name in the ROS graph
        # publisher: message type, topic name, queue size
        self.publisher = self.create_publisher(String, 'chatter', 10)
        self.timer = self.create_timer(0.5, self.on_timer)   # call on_timer every 0.5 s
        self.count = 0

    def on_timer(self):
        msg = String()
        msg.data = f'Hello from the ODROID #{{self.count}}'
        self.publisher.publish(msg)
        self.get_logger().info(f'Publishing: "{{msg.data}}"')
        self.count += 1
''' + _MAIN_PY),
    "subscriber": ("std_msgs", '''"""{name}: subscribes to (listens on) the topic "chatter" and prints each message."""
import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class {cls}(Node):
    def __init__(self):
        super().__init__('{name}')
        # subscription: message type, topic name, function to call, queue size
        self.subscription = self.create_subscription(String, 'chatter', self.on_message, 10)

    def on_message(self, msg: String):
        self.get_logger().info(f'I heard: "{{msg.data}}"')
''' + _MAIN_PY),
    "service": ("std_srvs", '''"""{name}: offers a service other nodes (or you, from the ROS panel) can call."""
import rclpy
from rclpy.node import Node
from std_srvs.srv import Trigger


class {cls}(Node):
    def __init__(self):
        super().__init__('{name}')
        self.service = self.create_service(Trigger, '{name}/trigger', self.on_request)
        self.get_logger().info('Ready: call the service /{name}/trigger')

    def on_request(self, request, response):
        # do the work here, then fill in the answer
        response.success = True
        response.message = 'Done!'
        self.get_logger().info('Service was called')
        return response
''' + _MAIN_PY),
    "blank": (None, '''"""{name}: an empty node that runs a loop at a fixed rate. Put your code in loop()."""
import rclpy
from rclpy.node import Node


class {cls}(Node):
    def __init__(self):
        super().__init__('{name}')
        # a parameter: change it without editing code:  --ros-args -p rate_hz:=10.0
        self.declare_parameter('rate_hz', 1.0)
        rate = self.get_parameter('rate_hz').value
        self.timer = self.create_timer(1.0 / rate, self.loop)

    def loop(self):
        # this runs rate_hz times per second
        self.get_logger().info('tick')
''' + _MAIN_PY),
}
