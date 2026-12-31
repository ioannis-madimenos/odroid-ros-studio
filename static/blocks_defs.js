/* ODROID Studio - the building blocks.
   Every block is one line in a table: its sentence (also used as pseudocode), its inputs, and what it does.
   Works in the browser (with Blockly) and in Node (for tests). */
"use strict";

const QUANTITIES = [
  ["distance", "distance", "cm"], ["temperature", "temperature", "°C"], ["humidity", "humidity", "%"], ["light", "light", "lux"],
  ["tilt forward/back", "tilt_fb", "°"], ["tilt left/right", "tilt_lr", "°"], ["turning speed", "turn_rate", "°/s"], ["shaking", "shake", "%"],
  ["g-force", "gforce", "g"], ["gravity on X", "grav_x", "g"], ["gravity on Y", "grav_y", "g"], ["gravity on Z", "grav_z", "g"],
  ["compass direction", "heading", "°"], ["magnetic field", "magnet", "µT"], ["magnetic field on X", "mag_x", "µT"], ["magnetic field on Y", "mag_y", "µT"], ["magnetic field on Z", "mag_z", "µT"],
  ["number of people", "people", ""], ["distance of a person", "person_dist", "cm"], ["direction of a person", "person_dir", "°"], ["speed of a person", "person_speed", "cm/s"], ["breathing rate", "breath", "/min"], ["heart rate", "heart", "bpm"],
  ["CO2", "co2", "ppm"], ["bad air", "tvoc", "ppb"], ["dust", "dust", "µg/m³"], ["bad air index", "voc_index", ""], ["hottest spot", "hottest", "°C"],
  ["oxygen", "o2", "%"], ["carbon monoxide", "co", "ppm"], ["ozone", "o3", "ppb"], ["nitrogen dioxide", "no2", "ppm"], ["ammonia", "nh3", "ppm"], ["hydrogen sulfide", "h2s", "ppm"], ["hydrogen", "h2", "ppm"], ["sulfur dioxide", "so2", "ppm"], ["chlorine", "cl2", "ppm"],
  ["hydrogen chloride", "hcl", "ppm"], ["hydrogen fluoride", "hf", "ppm"], ["phosphine", "ph3", "ppm"],
  ["soil moisture", "moisture", "%"], ["loudness", "sound", "dB"], ["gas level", "gas", "%"], ["UV index", "uv", ""], ["wind speed", "wind", "m/s"], ["sensor level", "level", "%"], ["sensor angle", "angle", "°"],
  ["pH", "ph", ""], ["dissolved solids", "tds", "ppm"], ["cloudiness of water", "turbidity", "NTU"], ["conductivity", "ec", "mS/cm"], ["oxygen in water", "water_o2", "mg/L"], ["redox potential", "orp", "mV"], ["water pressure", "water_press", "kPa"],
  ["air pressure", "pressure", "hPa"], ["voltage", "voltage", "V"], ["current", "current", "mA"], ["battery", "battery", "%"],
  ["voltage of channel 2", "voltage2", "V"], ["current of channel 2", "current2", "mA"], ["voltage of channel 3", "voltage3", "V"], ["current of channel 3", "current3", "mA"],
  ["latitude", "latitude", ""], ["longitude", "longitude", ""], ["GPS speed", "gps_speed", "km/h"], ["satellites", "satellites", ""], ["altitude", "altitude", "m"],
  ["oxygen in blood", "spo2", "%"], ["weight", "weight", "g"], ["rain", "rain", "mm"], ["rain in the last hour", "rain_hour", "mm"],
  ["computer temperature", "cpu_temp", "°C"], ["computer load", "cpu_load", "%"], ["memory used", "memory", "%"], ["Wi-Fi signal", "wifi", "%"]];
const BOARD_Q = ["cpu_temp", "cpu_load", "memory", "wifi"];
const AXIS_Q = ["grav_x", "grav_y", "grav_z", "mag_x", "mag_y", "mag_z"];      // for those who want to know exactly
const GAS_Q = ["o2", "co", "o3", "no2", "nh3", "h2s", "h2", "so2", "cl2", "hcl", "hf", "ph3"];      // what a gas board can measure
/* the order of the measurements in the block list */
const Q_GROUPS = [["Distance", ["distance"]], ["Motion and gravity", ["tilt_fb", "tilt_lr", "turn_rate", "shake", "gforce", "grav_x", "grav_y", "grav_z"]], ["Compass and magnets", ["heading", "magnet", "mag_x", "mag_y", "mag_z"]],
  ["People (radar)", ["people", "person_dist", "person_dir", "person_speed"]], ["Body and weight", ["breath", "heart", "spo2", "weight"]], ["Weather, light and air", ["temperature", "hottest", "humidity", "pressure", "light", "co2", "tvoc", "voc_index", "dust", "gas", "uv", "wind", "rain", "rain_hour", "sound"]], ["Gases", GAS_Q], ["Plants and water", ["moisture", "ph", "tds", "turbidity", "ec", "water_o2", "orp", "water_press"]], ["Sensors you picked", ["level", "angle"]], ["Power", ["voltage", "current", "battery", "voltage2", "current2", "voltage3", "current3"]], ["Place (GPS)", ["latitude", "longitude", "gps_speed", "satellites", "altitude"]]];
const COLORS = ["red", "orange", "yellow", "green", "blue", "purple"].map((c) => [c, c]);
const SIDES = [["left", "left"], ["right", "right"]];
const ONOFF = [["on", "True"], ["off", "False"]];
const PADB = ["A", "B", "X", "Y", "LB", "RB", "back", "start"].map((c) => [c, c]);
const PADA = ["left stick ↕", "left stick ↔", "right stick ↕", "right stick ↔"].map((c) => [c, c]);
const OPS = [["is less than", "<"], ["is greater than", ">"], ["equals", "="], ["is not", "!="], ["is at most", "<="], ["is at least", ">="]];
const WAYS = [["forward", "forward"], ["backward", "backward"], ["forward-left", "forward-left"], ["forward-right", "forward-right"], ["left", "left"], ["right", "right"]];

/* what the voice recognition sensor (SEN0539) understands: VOICE in blocks_runtime.py has the same words with their numbers */
const HEARS = ["hello robot", ...("go forward|retreat|park a car|turn left ninety degrees|turn left forty five degrees|turn left thirty degrees|turn right forty five degrees|turn right thirty degrees|"
  + "shift down a gear|line tracking mode|light tracking mode|bluetooth mode|obstacle avoidance mode|face recognition|object tracking|object recognition|line tracking|"
  + "color recognition|tag recognition|object sorting|qr code recognition|general settings|clear screen|learn once|forget|load model|save model|take photos and save them|"
  + "save and return|display number zero|display number one|display number two|display number three|display number four|display number five|display number six|"
  + "display number seven|display number eight|display number nine|display smiley face|display crying face|display heart|turn off dot matrix|read current posture|"
  + "read ambient light|read compass|read temperature|read acceleration|reading sound intensity|calibrate electronic gyroscope|turn on the camera|turn off the camera|"
  + "turn on the fan|turn off the fan|turn fan speed to gear one|turn fan speed to gear two|turn fan speed to gear three|start oscillating|stop oscillating|reset|"
  + "set servo to ten degrees|set servo to thirty degrees|set servo to forty five degrees|set servo to sixty degrees|set servo to ninety degrees|turn on the buzzer|"
  + "turn off the buzzer|turn on the speaker|turn off the speaker|play music|stop playing|the last track|the next track|repeat this track|volume up|volume down|"
  + "change volume to maximum|change volume to minimum|change volume to medium|play poem|turn on the light|turn off the light|brighten the light|dim the light|"
  + "adjust brightness to maximum|adjust brightness to minimum|increase color temperature|decrease color temperature|adjust color temperature to maximum|"
  + "adjust color temperature to minimum|daylight mode|moonlight mode|color mode|set to red|set to orange|set to yellow|set to green|set to cyan|set to blue|set to purple|"
  + "set to white|turn on ac|turn off ac|increase temperature|decrease temperature|cool mode|heat mode|auto mode|dry mode|fan mode|enable blowing up down|"
  + "disable blowing up down|enable blowing right left|disable blowing right left|open the window|close the window|open curtain|close curtain|open the door|close the door").split("|"),
  ...Array.from({ length: 17 }, (_, i) => `own command ${i + 1}`), "your own wake word"];
const GESTURES = [["left", "left"], ["right", "right"], ["up", "up"], ["down", "down"], ["forward", "forward"], ["backward", "backward"], ["clockwise", "clockwise"], ["anticlockwise", "anticlockwise"], ["wave", "wave"], ["thumbs up", "thumbs up"], ["OK", "OK"], ["stop", "stop"], ["yes", "yes"], ["six", "six"]];

/* argument kinds */
const N = (d) => ({ k: "num", d }), T = (d) => ({ k: "txt", d }), ANY = (d) => ({ k: "any", d }), YN = { k: "bool" }, DO = { k: "do" };
const O = (opts, d) => ({ k: "opt", opts, d: d ?? opts[0][1] }), RAW = (opts, d) => ({ k: "opt", opts, d: d ?? opts[0][1], raw: true });
const NAME = (group, d) => ({ k: "name", group, d });             // variables, messages, screen buttons ... with "new..."
const SMART = (src, d) => ({ k: "smart", src, d: d ?? "auto" });   // filled in from what is really connected
const PIN = (d) => ({ k: "smart", src: "pin", d: String(d), raw: true });

/* id, name, colour, icon. White words on every colour except Start: blocks.css knows its yellow */
const CATS = [
  ["start", "Start", "#e2a63a", "flag"], ["control", "Control", "#bb5718", "loop"], ["move", "Move", "#2f6fdb", "move"], ["sense", "Sensors", "#0f8074", "ruler"], ["detect", "Detect", "#6b6f14", "radar"], ["talk", "Smart sensors", "#7a4a35", "sparkle"], ["camera", "Camera", "#0b7ba3", "camera"],
  ["show", "Show & sound", "#7650d8", "sound"], ["pins", "Pins", "#cc3d44", "pin"], ["smart", "Smart", "#9b45c9", "sparkle"],
  ["remote", "Remote control", "#5463cf", "gamepad"], ["math", "Math & text", "#36803f", "math"], ["vars", "Memory", "#a8483f", "box"], ["mine", "My blocks", "#b93689", "puzzle"], ["ros", "ROS topics", "#5a6b7e", "topic"]];
const MY_ROBOT = ["robot", "My robot", "#0b7f93", "star"], CAT_MORE = ["remote", "math", "vars", "mine", "ros"];      // the last ones are folded into "More blocks"

/* id, category, sentence, inputs, python, extras {out, hat, needs, also: other ways to say it, tip, hide}
   endless: never finishes by itself, keeps: goes on after the block has ended, wheels: sets the wheels */
const DEFS = [
  // ---------- start
  ["when_start", "start", "when the program starts {DO}", { DO }, "@when_started", { hat: 1, also: ["when program starts {DO}", "at the start {DO}", "start {DO}"] }],
  ["when_every", "start", "every {N} seconds {DO}", { N: N(2), DO }, "@every(lambda: {N})", { hat: 1 }],
  ["when_sensor", "start", "when {Q} goes {OP} {N} {DO}", { Q: O(QUANTITIES), OP: O([["below", "<"], ["above", ">"]]), N: N(20), DO }, "@when_true(lambda: compare(sense({Q}), {OP}, {N}))",
    { hat: 1, needs: (f) => ["q:" + f.Q], also: ["when {Q} is {OP} {N} {DO}", "when {Q} gets {OP} {N} {DO}"], tip: "Runs once each time the measurement crosses the value." }],
  ["when_color", "start", "when the camera sees {C} {DO}", { C: O(COLORS), DO }, "@when_true(lambda: see_color({C}, \"seen\"))", { hat: 1, needs: ["camera"], also: ["when i see {C} {DO}", "when you see {C} {DO}"] }],
  ["when_pinbutton", "start", "when the button on pin {P} is pressed {DO}", { P: PIN(16), DO }, "@when_true(lambda: button_pressed({P}))", { hat: 1, needs: ["pins"], tip: "Connect a push button between this pin and a GND pin." }],
  ["when_screen", "start", "when screen button {B} is pressed {DO}", { B: NAME("button", "Go"), DO }, "@when_true(lambda: screen_button({B}))", { hat: 1, tip: "The button appears in the Live panel by itself." }],
  ["when_pad", "start", "when controller button {B} is pressed {DO}", { B: O(PADB), DO }, "@when_true(lambda: pad_button({B}))", { hat: 1, needs: ["pad"] }],
  ["when_true", "start", "when {C} becomes true {DO}", { C: YN, DO }, "@when_true(lambda: {C})", { hat: 1, also: ["whenever {C} {DO}"] }],
  ["when_msg", "start", "when I receive message {M} {DO}", { M: NAME("message", "go"), DO }, "@when_message({M})", { hat: 1, also: ["when message {M} {DO}"] }],
  ["send_msg", "start", "send message {M}", { M: NAME("message", "go") }, "send_message({M})", { also: ["broadcast {M}"], tip: "Starts every “when I receive message” stack with the same name." }],

  // ---------- control
  ["wait", "control", "wait {N} seconds", { N: N(1) }, "wait({N})", { also: ["pause {N} seconds", "sleep {N} seconds", "wait for {N} seconds"] }],
  ["forever", "control", "forever {DO}", { DO }, "while forever():", { endless: 1, also: ["repeat forever {DO}", "always {DO}", "keep doing {DO}"] }],
  ["repeat", "control", "repeat {N} times {DO}", { N: N(5), DO }, "for _i in range(int(num({N}))):", { also: ["do {N} times {DO}"] }],
  ["if", "control", "if {C} then {DO}", { C: YN, DO }, "if {C}:", { also: ["if {C} {DO}"] }],
  ["ifelse", "control", "if {C} then {DO} else {ELSE}", { C: YN, DO, ELSE: DO }, "if {C}:|else:", {}],
  ["wait_until", "control", "wait until {C}", { C: YN }, "wait_until(lambda: {C})"],
  ["while", "control", "repeat while {C} {DO}", { C: YN, DO }, "while forever() and ({C}):", { also: ["while {C} {DO}"] }],
  ["until", "control", "repeat until {C} {DO}", { C: YN, DO }, "while forever() and not ({C}):", { also: ["until {C} {DO}"] }],
  ["for_time", "control", "for {N} seconds keep doing {DO}", { N: N(5), DO }, "for _t in doing_for({N}):", { also: ["for {N} seconds {DO}"], tip: "Repeats the blocks inside for this long. Also limits smart blocks." }],
  ["count", "control", "count {V} from {A} to {B} {DO}", { V: NAME("var", "number"), A: N(1), B: N(10), DO }, "for v[{V}] in count_range({A}, {B}):"],
  ["now_then", "control", "only every {N} seconds {DO}", { N: N(1), DO }, "if now_and_then({KEY}, {N}):", { tip: "Inside a loop that runs fast: do this only now and then." }],
  ["stop_all", "control", "stop the program", {}, "stop_program()", { also: ["end the program", "stop everything", "stop program"] }],

  // ---------- smart
  ["explore", "smart", "drive around at {S} % and avoid things closer than {D} cm", { S: N(50), D: N(30) }, "explore({S}, {D})",
    { endless: 1, wheels: 1, needs: ["wheels", "q:distance"], tip: "Drives forward, backs off and turns to the freest side when something is close. Goes on until Stop, “stop driving”, or the end of “for … seconds keep doing”.",
      also: ["avoid obstacles", "drive around and avoid obstacles", "explore", "drive around and avoid things closer than {D} cm", "avoid things closer than {D} cm"] }],
  ["follow_color", "smart", "follow the {C} thing at {S} %", { C: O(COLORS), S: N(50) }, "follow_color({C}, {S})",
    { endless: 1, wheels: 1, needs: ["wheels", "camera"], also: ["follow {C}", "follow the {C} ball", "follow something {C}", "follow the {C} thing"], tip: "Uses the camera to find the colour, drives to it and stops when it is close." }],
  ["keep_distance", "smart", "keep {D} cm away from what is in front at up to {S} %", { D: N(40), S: N(50) }, "keep_distance({D}, {S})", { endless: 1, wheels: 1, needs: ["wheels", "q:distance"], also: ["keep {D} cm distance", "keep {D} cm away"] }],
  ["follow_wall", "smart", "follow the wall on the {W} at {D} cm and {S} %", { W: O(SIDES), D: N(30), S: N(40) }, "follow_wall({W}, {D}, {S})", { endless: 1, wheels: 1, needs: ["wheels", "lidar"], also: ["follow the {W} wall", "follow the wall on the {W}"] }],
  ["pad_drive", "smart", "drive with the controller at up to {S} %", { S: N(60) }, "drive_with_controller({S})", { endless: 1, wheels: 1, needs: ["wheels", "pad"], also: ["drive with the controller", "remote control", "drive with the joystick"], tip: "Works with a USB game controller, or the joystick in the Live panel." }],
  ["regulate", "smart", "keep {Q} near {N} with pin {P} which {A} it", { Q: O(QUANTITIES, "temperature"), N: N(25), P: PIN(18), A: O([["raises", "raises"], ["lowers", "lowers"]], "lowers") },
    "regulate({Q}, {N}, {P}, {A})", { endless: 1, needs: (f) => ["pins", "q:" + f.Q], tip: "Like a thermostat: a fan lowers temperature, a heater raises it, a lamp raises light." }],
  ["face", "smart", "turn to compass direction {N}", { N: N(90) }, "go_to_light_or_heading({N})", { wheels: 1, needs: ["wheels", "q:heading"] }],
  ["changed", "smart", "{X} changed by more than {N}", { X: ANY(0), N: N(5) }, "changed_by({KEY}, {X}, {N})", { out: "bool", tip: "Yes, once, each time the value has moved this much." }],
  ["smooth", "smart", "smooth {X} over {N} readings", { X: ANY(0), N: N(5) }, "smooth({KEY}, {X}, {N})", { out: "num", tip: "Averages the last readings, so a jumpy sensor becomes calm." }],
  ["lasting", "smart", "{C} for {N} seconds", { C: YN, N: N(10) }, "lasting({KEY}, {C}, {N})", { out: "bool", tip: "Yes, once this has been true all the time for so long. For example: nobody is here for 600 seconds." }],
  ["unusual", "smart", "{X} is unusual", { X: ANY(0) }, "unusual({KEY}, {X})", { out: "bool", tip: "Learns by itself what is normal, within a few seconds. Use it in a loop or in “when … becomes true”." }],
  ["learn_state", "smart", "learn this as {N} for {S} seconds", { N: NAME("state", "normal"), S: N(3) }, "learn_state({N}, {S})", { also: ["learn this as {N}"], tip: "Remembers what all sensors say now. Teach it two or more situations, then ask what it looks like. It is kept on the robot." }],
  ["looks_like", "smart", "it looks like {N}", { N: NAME("state", "normal") }, "looks_like({N})", { out: "bool", tip: "Compares all sensors with what it has learned, and finds out by itself which of them matter." }],
  ["state_now", "smart", "what it looks like", {}, "state_now()", { out: "txt", tip: "The name of the learned situation, or “nothing I know”." }],
  ["forget_states", "smart", "forget everything it has learned", {}, "forget_states()", {}],
  ["freest", "smart", "direction with the most space", {}, "lidar_freest()", { out: "num", needs: ["lidar"], tip: "Degrees: 0 is straight ahead, positive is left." }],

  // ---------- move
  ["drive", "move", "drive {W} at {S} %", { W: O(WAYS), S: N(50) }, "drive({W}, {S})", { keeps: 1, wheels: 1, needs: ["wheels"], also: ["drive {W}"], tip: "Keeps driving until another move block or Stop." }],
  ["drive_for", "move", "drive {W} at {S} % for {N} seconds", { W: O(WAYS), S: N(50), N: N(1) }, "drive_for({W}, {S}, {N})", { wheels: 1, needs: ["wheels"], also: ["drive {W} for {N} seconds"] }],
  ["drive_cm", "move", "drive {W} {D} cm at {S} %", { W: O(WAYS.slice(0, 2)), D: N(30), S: N(50) }, "drive_cm({W}, {D}, {S})", { wheels: 1, needs: ["wheels"], also: ["drive {W} {D} cm", "drive {D} cm {W}"], tip: "A real robot counts the distance from its speed. “Set up” on the Robot page measures that speed for you." }],
  ["turn", "move", "turn {W} {D} degrees", { W: O(SIDES), D: N(90) }, "turn_deg({W}, {D})", { wheels: 1, needs: ["wheels"], also: ["turn {D} degrees {W}", "turn {W}"], tip: "Uses a motion sensor if you have one, so it turns exactly." }],
  ["stop", "move", "stop driving", {}, "stop_driving()", { wheels: 1, needs: ["wheels"], also: ["stop", "stop the robot", "stop moving", "halt"] }],
  ["steer", "move", "steer: forward {F} % and right {R} %", { F: N(50), R: N(0) }, "steer({F}, {R})", { keeps: 1, wheels: 1, needs: ["wheels"], tip: "Negative numbers go backward and left." }],
  ["motor_pins", "move", "my robot's motors: left pins {A} {B} speed {C} , right pins {D} {E} speed {F}", { A: PIN(29), B: PIN(31), C: PIN(32), D: PIN(35), E: PIN(36), F: PIN(26) },
    "motor_pins({A}, {B}, {C}, {D}, {E}, {F})", { needs: ["pins"], tip: "For a motor driver like the L298N (IN1, IN2, EN for each side). Put it at the start. ROS robots don't need it." }],
  ["top_speed", "move", "my robot's top speed is {N} cm per second", { N: N(40) }, "top_speed({N})", { tip: "Makes “drive … cm” accurate. “Set up” on the Robot page measures the speed for you, then you don't need this block." }],

  // ---------- sensors
  ["sense", "sense", "{Q} from {SRC}", { Q: O(QUANTITIES), SRC: SMART("sense") }, "sense({Q}, {SRC})", { out: "num", needs: (f) => ["q:" + f.Q], words: (f) => (f.SRC === "auto" ? "{Q}" : "{Q} from {SRC}"), also: ["{Q}"] }],
  ["sense_is", "sense", "{Q} {OP} {N} ?", { Q: O(QUANTITIES), OP: O(OPS), N: N(20) }, "compare(sense({Q}), {OP}, {N})", { out: "bool", needs: (f) => ["q:" + f.Q], hideWords: 1 }],
  ["ultra", "sense", "ultrasonic distance with trigger pin {T} and echo pin {E}", { T: PIN(13), E: PIN(15) }, "ultrasonic({T}, {E})", { out: "num", needs: ["pins"], tip: "HC-SR04. Its echo wire gives 5 V: use two resistors (1k and 2k) to bring it to 3.3 V before the pin." }],
  ["lidar", "sense", "laser distance on the {D}", { D: O([["front", "front"], ["left", "left"], ["right", "right"], ["back", "back"], ["any side", "any side"]]) }, "lidar({D})", { out: "num", needs: ["lidar"], also: ["laser distance {D}", "distance on the {D}"] }],
  ["color_is", "sense", "colour sensor sees {C}", { C: O([...COLORS, ["black", "black"], ["white", "white"]]) }, "compare(sense(\"color\"), \"=\", {C})", { out: "bool", needs: ["q:color"] }],
  ["analog", "sense", "analog input {A} in %", { A: SMART("analog", "auto") }, "analog({A})", { out: "num", needs: ["analog"], words: (f) => (f.A === "auto" ? "analog input in %" : null), also: ["analog input in %", "analog input"] }],
  ["serial", "sense", "value {V} from USB device {P}", { V: SMART("serialname", "value"), P: SMART("serial") }, "serial_value({P}, {V})", { out: "num", needs: ["serial"], words: (f) => (f.P === "auto" ? "value {V} from the USB device" : null), also: ["value {V} from the USB device"], tip: "Anything an Arduino prints like  name:123" }],
  ["serial_send", "sense", "send {X} to USB device {P}", { X: T("LED:1"), P: SMART("serial") }, "serial_send({P}, {X})", { needs: ["serial"] }],

  // ---------- detect: what happens around a sensor. Nothing here needs wheels
  ["when_motion", "detect", "when it gets {E} {DO}", { E: O([["shaken", "shaken"], ["tapped", "tapped"], ["dropped", "dropped"], ["turned over", "turned over"], ["moved", "moved"]]), DO }, "@when_true(lambda: motion({E}))",
    { hat: 1, needs: ["q:grav_x"], also: ["when it is {E} {DO}", "when the sensor gets {E} {DO}"], tip: "Uses a motion sensor. “Dropped” means it falls freely, before it lands." }],
  ["when_person", "detect", "when somebody {E} {DO}", { E: O([["comes", "comes"], ["leaves", "leaves"]]), DO }, "@when_true(lambda: person_here() == ({E} == \"comes\"), {E} == \"leaves\")", { hat: 1, needs: ["q:people"], also: ["when someone {E} {DO}"], tip: "Uses a mmWave radar: it also notices people who sit still, and it works in the dark." }],
  ["when_magnet", "detect", "when a magnet {E} {DO}", { E: O([["comes near", "near"], ["goes away", "away"]]), DO }, "@when_true(lambda: magnet_near() == ({E} == \"near\"), {E} == \"away\")", { hat: 1, needs: ["q:magnet"], tip: "Put a small magnet on a door or a wheel. It has to be away when the program starts." }],
  ["when_notice", "detect", "when {S} {E} {DO}", { S: SMART("switch"), E: O([["notices something", "yes"], ["is quiet again", "no"]]), DO }, "@when_true(lambda: noticed({S}) == ({E} == \"yes\"), {E} == \"no\")", { hat: 1, needs: ["switch"], words: (f) => (f.S === "auto" ? "when the on/off sensor {E} {DO}" : null), also: ["when the on/off sensor {E} {DO}"], tip: "For sensors that only say yes or no: motion sensor, magnet switch, touch, water ... Add them with “Add a sensor” on the Robot page." }],
  ["notice", "detect", "{S} notices something", { S: SMART("switch") }, "noticed({S})", { out: "bool", needs: ["switch"], words: (f) => (f.S === "auto" ? "the on/off sensor notices something" : null), also: ["the on/off sensor notices something"] }],
  ["motion_is", "detect", "the sensor is {E}", { E: O([["standing still", "still"], ["level", "level"], ["upside down", "upside down"], ["falling", "falling"], ["being shaken", "shaken"]]) }, "motion_state({E})", { out: "bool", needs: ["q:grav_x"] }],
  ["side_up", "detect", "side that is up", {}, "side_up()", { out: "txt", needs: ["q:grav_x"], tip: "top, bottom, front, back, left or right. Gravity tells it." }],
  ["set_level", "detect", "this position is level", {}, "set_level()", { needs: ["q:tilt_fb"], tip: "From now on both tilts are measured from here. For a sensor that is not mounted straight." }],
  ["person_here", "detect", "somebody is here", {}, "person_here()", { out: "bool", needs: ["q:people"], also: ["someone is here"] }],
  ["person", "detect", "{W} of person {N}", { W: O([["distance", "distance"], ["direction", "direction"], ["speed", "speed"]]), N: N(1) }, "person({W}, {N})", { out: "num", needs: ["q:people"], tip: "Person 1 is the nearest. Direction: 0 is straight ahead, positive is left. Speed: positive comes closer. Some radars only know the distance." }],
  ["magnet_near", "detect", "a magnet is near", {}, "magnet_near()", { out: "bool", needs: ["q:magnet"] }],
  ["compass_point", "detect", "compass point", {}, "compass_point()", { out: "txt", needs: ["q:heading"], tip: "north, northeast, east …" }],
  ["compass_cal", "detect", "calibrate the compass for {N} seconds", { N: N(20) }, "calibrate_compass({N})", { needs: ["q:magnet"], tip: "Turn the sensor slowly in every direction meanwhile. The robot remembers it for all programs." }],
  ["lidar_at", "detect", "laser distance at {A} degrees", { A: N(45) }, "lidar_at({A})", { out: "num", needs: ["lidar"], tip: "0 is straight ahead, 90 is left, -90 is right." }],
  ["lidar_near", "detect", "{W} of the nearest thing", { W: O([["distance", "distance"], ["direction", "direction"]]) }, "lidar_nearest({W})", { out: "num", needs: ["lidar"], tip: "All around, seen by the laser scanner. Direction: 0 is straight ahead, positive is left." }],
  ["lidar_things", "detect", "number of things closer than {D} cm", { D: N(100) }, "lidar_things({D})", { out: "num", needs: ["lidar"], tip: "Counts separate things around a laser scanner. A wall counts as one." }],
  ["lidar_zone", "detect", "laser sees something between {A} and {B} degrees closer than {D} cm", { A: N(-30), B: N(30), D: N(80) }, "lidar_zone({A}, {B}, {D})", { out: "bool", needs: ["lidar"], tip: "Watches one part of the room. 0 is straight ahead, 90 is left, -90 is right." }],
  ["room_learn", "detect", "remember the room with the laser", {}, "learn_room()", { needs: ["lidar"], tip: "Takes two seconds. The sensor has to stay where it is afterwards." }],
  ["lidar_new", "detect", "something new is in the room", {}, "room_changed()", { out: "bool", needs: ["lidar"], tip: "Compares with the room it remembers. Without “remember the room” it takes the room as it is at the start." }],
  ["lidar_new_at", "detect", "{W} of the new thing", { W: O([["distance", "distance"], ["direction", "direction"]]) }, "new_thing({W})", { out: "num", needs: ["lidar"] }],
  ["lidar_turn", "detect", "the front of the laser is turned {A} degrees to the left", { A: N(180) }, "turn_lidar({A})", { needs: ["lidar"], tip: "For a scanner that is mounted turned round. Put it at the start. Negative is to the right." }],
  ["radar_swap", "detect", "swap left and right of the radar", {}, "swap_radar()", { needs: ["q:people"], tip: "For a radar that is mounted upside down. Put it at the start." }],
  ["passes", "detect", "how often something passed closer than {D} cm", { D: N(60) }, "passes({KEY}, {D})", { out: "num", needs: ["q:distance"], tip: "Counts by itself from the first time it is asked. A distance sensor beside a door counts people." }],
  ["trend", "detect", "{X} is {W}", { X: ANY(0), W: O([["rising", "rising"], ["falling", "falling"], ["steady", "steady"]]) }, "trend({KEY}, {X}, {W})", { out: "bool", tip: "Looks at the last seconds and ignores small jitter. Use it in a loop." }],
  ["rate", "detect", "change of {X} per second", { X: ANY(0) }, "rate({KEY}, {X})", { out: "num", tip: "How fast it goes up (positive) or down (negative). Use it in a loop." }],
  ["extreme", "detect", "{W} {X} so far", { W: O([["highest", "highest"], ["lowest", "lowest"]]), X: ANY(0) }, "extreme({KEY}, {W}, {X})", { out: "num" }],
  ["climbed", "detect", "height since the start in m", {}, "height_since_start()", { out: "num", needs: ["q:pressure"], tip: "From the air pressure: good for stairs and lifts. The weather changes it slowly." }],

  // ---------- smart sensors: they understand something by themselves
  ["when_gesture", "talk", "when gesture {G} is made {DO}", { G: O(GESTURES), DO }, "@when_true(lambda: gesture_made({G}))", { hat: 1, needs: ["gesture"], also: ["when I make gesture {G} {DO}"], tip: "Move your hand over the gesture sensor. Left to wave: PAJ7620 (the APDS9960 only knows left, right, up and down). Thumbs up to six: SEN0626." }],
  ["last_gesture", "talk", "last gesture", {}, "last_gesture()", { out: "txt", needs: ["gesture"], also: ["the last gesture"], tip: "Stays until another gesture is made." }],
  ["when_heard", "talk", "when it hears {C} {DO}", { C: SMART("heard", "turn on the light"), DO }, "@when_true(lambda: heard({C}))", { hat: 1, needs: ["voice"], also: ["when it hears the command {C} {DO}", "when I say {C} {DO}"], tip: "The voice sensor (SEN0539) knows these English commands. Say “hello robot” first, then the command. You can teach it 17 commands of your own." }],
  ["last_heard", "talk", "last spoken command", {}, "last_heard()", { out: "txt", needs: ["voice"], also: ["the last spoken command"] }],
  ["husky_look", "talk", "HUSKYLENS looks for {W}", { W: O([["faces", "faces"], ["lines", "lines"], ["colours", "colours"], ["objects", "objects"], ["tags", "tags"], ["one object", "one object"]]) }, "husky_look({W})", { needs: ["husky"], tip: "Put it at the start. “One object” follows a thing you have shown it." }],
  ["husky_learn", "talk", "HUSKYLENS learns this as number {N}", { N: N(1) }, "husky_learn({N})", { needs: ["husky"], tip: "Learns what is in the middle of its picture now. The button on the camera does the same. HUSKYLENS 2 chooses the number itself." }],
  ["husky_sees", "talk", "HUSKYLENS sees number {N}", { N: N(1) }, "husky_sees({N})", { out: "bool", needs: ["husky"], tip: "The number that a face, colour, line or tag got when the camera learned it. 0: something it has not learned." }],
  ["husky_count", "talk", "number of things HUSKYLENS sees", {}, "husky_count()", { out: "num", needs: ["husky"] }],
  ["husky_where", "talk", "{W} of what HUSKYLENS sees", { W: O([["left/right position", "x"], ["height", "y"], ["size", "size"], ["direction", "turn"], ["number", "id"]]) }, "husky_where({W})", { out: "num", needs: ["husky"], tip: "Position: -100 is far left, 100 far right. Height: 100 is the top. Size: % of the picture. Direction: only for lines, 0 is straight ahead, positive is left. Learned things come first, then the biggest." }],
  ["when_card", "talk", "when a card is shown {DO}", { DO }, "@when_true(card_shown)", { hat: 1, needs: ["card"], also: ["when somebody shows a card {DO}"], tip: "Cards and key rings with NFC, a few cm away from the reader." }],
  ["card_no", "talk", "number of the card", {}, "card_number()", { out: "txt", needs: ["card"], also: ["the number of the card"], tip: "Of the last card. Say it once to learn your card’s number, then compare. Such numbers can be copied, so this is no real lock." }],
  ["when_touch", "talk", "when touch pad {N} is touched {DO}", { N: N(0), DO }, "@when_true(lambda: pad_touched({N}))", { hat: 1, needs: ["touchpad"], tip: "MPR121: pads 0 to 11. A wire, foil or fruit can be a pad." }],
  ["pad_touched", "talk", "touch pad {N} is touched", { N: N(0) }, "pad_touched({N})", { out: "bool", needs: ["touchpad"] }],
  ["when_knob", "talk", "when the knob is pressed {DO}", { DO }, "@when_true(knob_pressed)", { hat: 1, needs: ["knob"], tip: "The turning knob SEN0502. How far it is turned is “sensor level”." }],
  ["when_lightning", "talk", "when lightning strikes {DO}", { DO }, "@when_true(lightning)", { hat: 1, needs: ["lightning"], tip: "Also in the distance. Keep the sensor away from motors and power supplies. Never use it to protect people." }],
  ["storm_km", "talk", "distance of the storm in km", {}, "storm_distance()", { out: "num", needs: ["lightning"], tip: "Of the last lightning, for 15 minutes. 1 to 40 km." }],
  ["scale_empty", "talk", "the scale is empty now", {}, "empty_scale()", { needs: ["q:weight"], tip: "What lies on it now counts as nothing. The robot remembers it for all programs." }],
  ["scale_cal", "talk", "there are {N} g on the scale now", { N: N(100) }, "calibrate_scale({N})", { needs: ["q:weight"], tip: "Makes the scale exact: first “the scale is empty now”, then put on something whose weight you know. The robot remembers it." }],

  // ---------- camera
  ["cam_sees", "camera", "camera sees {C}", { C: O(COLORS) }, "see_color({C}, \"seen\")", { out: "bool", needs: ["camera"], also: ["the camera sees {C}", "i see {C}"] }],
  ["cam_pos", "camera", "{W} of the {C} thing", { W: O([["position", "position"], ["size", "size"]]), C: O(COLORS) }, "see_color({C}, {W})", { out: "num", needs: ["camera"], tip: "Position: -100 is far left, 100 far right. Size: % of the picture." }],
  ["cam_move", "camera", "camera sees movement", {}, "see_motion()", { out: "bool", needs: ["camera"], also: ["something moves"] }],
  ["cam_faces", "camera", "number of faces", {}, "see_faces()", { out: "num", needs: ["camera"], also: ["faces"] }],
  ["cam_qr", "camera", "text of the QR code", {}, "read_qr()", { out: "txt", needs: ["camera"], also: ["qr code"] }],
  ["cam_light", "camera", "camera brightness", {}, "camera_brightness()", { out: "num", needs: ["camera"] }],
  ["photo", "camera", "take a photo", {}, "take_photo()", { needs: ["camera"], also: ["take photo", "take a picture"], tip: "Saved on the robot in the folder blocks_data." }],

  // ---------- pins
  ["pin_set", "pins", "turn pin {P} {S}", { P: PIN(11), S: RAW(ONOFF) }, "set_pin({P}, {S})", { needs: ["pins"], also: ["turn {S} pin {P}", "switch pin {P} {S}", "set pin {P} {S}", "set pin {P} to {S}"], tip: "LED: pin → resistor (330 Ω) → LED → GND." }],
  ["pin_blink", "pins", "blink pin {P} {N} times, {S} seconds each", { P: PIN(11), N: N(5), S: N(0.5) }, "blink_pin({P}, {N}, {S})", { needs: ["pins"], also: ["blink pin {P} {N} times", "blink pin {P}"] }],
  ["pin_toggle", "pins", "switch pin {P} over", { P: PIN(11) }, "toggle_pin({P})", { needs: ["pins"], also: ["toggle pin {P}"], tip: "On becomes off, off becomes on." }],
  ["pin_dim", "pins", "set pin {P} to {N} %", { P: PIN(11), N: N(50) }, "dim_pin({P}, {N})", { needs: ["pins"], also: ["dim pin {P} to {N} %"], tip: "Dims an LED or sets the speed of a motor driver." }],
  ["servo", "pins", "move servo {P} to {N} degrees", { P: SMART("servo", "33"), N: N(90) }, "servo({P}, {N})", { needs: ["pins"], also: ["turn servo {P} to {N} degrees", "set servo {P} to {N} degrees", "set servo {P} to {N}"] }],
  ["servo_slow", "pins", "move servo {P} slowly to {N} degrees in {S} seconds", { P: SMART("servo", "33"), N: N(180), S: N(2) }, "servo_slowly({P}, {N}, {S})", { needs: ["pins"] }],
  ["pin_button", "pins", "button on pin {P} is pressed", { P: PIN(16) }, "button_pressed({P})", { out: "bool", needs: ["pins"], also: ["the button on pin {P} is pressed"] }],
  ["pin_read", "pins", "pin {P} is on", { P: PIN(16) }, "pin_is_on({P})", { out: "bool", needs: ["pins"] }],
  ["buzzer", "pins", "buzz pin {P} at {F} Hz for {N} seconds", { P: PIN(22), F: N(880), N: N(0.3) }, "buzzer({P}, {F}, {N})", { needs: ["pins"], also: ["buzz pin {P}"] }],

  // ---------- show & sound
  ["say", "show", "say {X}", { X: ANY("Hello!") }, "say({X})", { tip: "Shows a message in the Live panel." }],
  ["show", "show", "show {X} as {L}", { X: ANY(0), L: T("my value") }, "show_value({L}, {X})", { tip: "Shows the value live, with a graph." }],
  ["notify", "show", "pop up {X}", { X: ANY("Look!") }, "notify({X})", { also: ["notify me {X}", "alert {X}", "warn me {X}"] }],
  ["speak", "show", "speak {X}", { X: ANY("Hello") }, "speak({X})", { needs: ["speech"] }],
  ["beep", "show", "beep at {F} Hz for {N} seconds", { F: N(660), N: N(0.2) }, "beep({F}, {N})", { also: ["beep"] }],
  ["display", "show", "write {X} on display line {L}", { X: ANY("Hi"), L: N(1) }, "display_text({L}, {X})", { needs: ["display"] }],
  ["save", "show", "save {X} to file {F}", { X: ANY(0), F: T("measurements") }, "save_data({F}, {X}, {WHAT})", { also: ["record {X} to file {F}"], tip: "Adds the time and the value to blocks_data/<file>.csv, a table for a spreadsheet. Save several things to the same file: each gets its own column." }],

  // ---------- remote
  ["scr_button", "remote", "screen button {B} is held", { B: NAME("button", "Go") }, "screen_button({B})", { out: "bool", also: ["screen button {B} is pressed"] }],
  ["scr_slider", "remote", "screen slider {B}", { B: NAME("slider", "speed") }, "screen_slider({B})", { out: "num", tip: "0 to 100. The slider appears in the Live panel by itself." }],
  ["pad_axis", "remote", "controller {A}", { A: O(PADA) }, "pad_axis({A})", { out: "num", needs: ["pad"], tip: "-100 to 100" }],
  ["pad_button", "remote", "controller button {B} is held", { B: O(PADB) }, "pad_button({B})", { out: "bool", needs: ["pad"], also: ["controller button {B} is pressed"] }],

  // ---------- math & text
  ["num", "math", "{NUM}", { NUM: { k: "field", d: 0 } }, "{NUM}", { out: "num", literal: 1 }],
  ["txt", "math", "“ {TEXT} ”", { TEXT: { k: "field", d: "hello", text: 1 } }, "{TEXT}", { out: "txt", literal: 1 }],
  ["math", "math", "{A} {OP} {B}", { A: ANY(1), OP: O([["+", "+"], ["-", "-"], ["×", "*"], ["÷", "/"], ["remainder of ÷", "%"]]), B: ANY(1) }, "math_op({A}, {OP}, {B})", { out: "num", op: 1 }],
  ["compare", "math", "{A} {OP} {B}", { A: ANY(0), OP: O(OPS), B: ANY(10) }, "compare({A}, {OP}, {B})", { out: "bool", op: 1 }],
  ["logic", "math", "{A} {OP} {B}", { A: YN, OP: O([["and", "and"], ["or", "or"]]), B: YN }, "({A} {OPRAW} {B})", { out: "bool", op: 1 }],
  ["not", "math", "not {A}", { A: YN }, "(not {A})", { out: "bool", op: 1 }],
  ["yesno", "math", "{V}", { V: RAW([["yes", "True"], ["no", "False"]]) }, "{V}", { out: "bool", also: ["true", "false"] }],
  ["random", "math", "random number from {A} to {B}", { A: N(1), B: N(10) }, "pick_random({A}, {B})", { out: "num", also: ["random {A} to {B}"] }],
  ["fn", "math", "{F} of {X}", { F: O([["round", "round"], ["absolute value", "abs"], ["square root", "sqrt"], ["round down", "down"], ["round up", "up"], ["sine", "sin"], ["cosine", "cos"]]), X: N(9.5) }, "math_fn({F}, {X})", { out: "num" }],
  ["scale", "math", "change {X} from range {A} to {B} into range {C} to {D}", { X: ANY(50), A: N(0), B: N(100), C: N(0), D: N(180) }, "scale({X}, {A}, {B}, {C}, {D})", { out: "num", tip: "For example: a slider from 0–100 into a servo angle 0–180." }],
  ["limit", "math", "{X} but between {A} and {B}", { X: ANY(50), A: N(0), B: N(100) }, "limit({X}, {A}, {B})", { out: "num" }],
  ["join", "math", "join {A} with {B}", { A: ANY("It is "), B: ANY("great") }, "join_text({A}, {B})", { out: "txt" }],
  ["timer", "math", "timer", {}, "timer()", { out: "num", tip: "Seconds since the program started (or since “reset the timer”)." }],
  ["timer_reset", "math", "reset the timer", {}, "reset_timer()", { also: ["reset timer"] }],
  ["clock", "math", "current {P}", { P: O(["time", "hour", "minute", "second", "date", "weekday"].map((x) => [x, x])) }, "clock({P})", { out: "num" }],

  // ---------- memory
  ["var_get", "vars", "{V}", { V: NAME("var", "number") }, "v[{V}]", { out: "num" }],
  ["var_set", "vars", "set {V} to {X}", { V: NAME("var", "number"), X: ANY(0) }, "v[{V}] = {X}", { also: ["remember {X} as {V}", "{V} = {X}"] }],
  ["var_change", "vars", "change {V} by {N}", { V: NAME("var", "number"), N: N(1) }, "v.change({V}, {N})", { also: ["add {N} to {V}", "increase {V} by {N}"] }],
  ["list_add", "vars", "add {X} to list {L}", { X: ANY(0), L: NAME("list", "readings") }, "list_add({L}, {X})"],
  ["list_info", "vars", "{W} of list {L}", { W: O(["length", "average", "smallest", "biggest", "last"].map((x) => [x, x])), L: NAME("list", "readings") }, "list_info({L}, {W})", { out: "num" }],
  ["list_item", "vars", "item {N} of list {L}", { N: N(1), L: NAME("list", "readings") }, "list_item({L}, {N})", { out: "num" }],
  ["list_clear", "vars", "empty list {L}", { L: NAME("list", "readings") }, "list_clear({L})", { also: ["clear list {L}"] }],

  // ---------- my blocks
  ["def", "mine", "to {F} do {DO}", { F: NAME("func", "dance"), DO }, "def my_{F}():", { hat: 1, tip: "Make your own block: give it a name and put the steps under it." }],
  ["call", "mine", "do {F}", { F: NAME("func", "dance") }, "my_{F}()"],

  // ---------- ROS
  ["topic_val", "ros", "value {F} of topic {T}", { F: SMART("field", "data"), T: SMART("topic", "/chatter") }, "topic_value({T}, {F})", { out: "num", needs: ["ros"], tip: "The lists show the topics and values that exist right now." }],
  ["topic_send", "ros", "send {X} as {K} to topic {T}", { X: ANY(1), K: O([["number", "number"], ["text", "text"], ["yes/no", "yes/no"]]), T: T("my_topic") }, "topic_send({T}, {K}, {X})", { needs: ["ros"] }],
].map(([id, cat, text, args, py, extra]) => ({ id, cat, text, args, py, ...(extra || {}) }));
const DEF = Object.assign(Object.create(null), Object.fromEntries(DEFS.map((d) => [d.id, d])));   // no prototype: a file may contain a block called "constructor"

/** "drive {W} at {S} %" -> ["drive", {arg:"W"}, "at", {arg:"S"}, "%"] */
function segments(text) { return text.split(/\{(\w+)\}/).map((s, i) => (i % 2 ? { arg: s } : s.trim())).filter((s) => s !== ""); }

/* =====================================================================
   A program as a plain tree (the same shape Blockly saves), turned into text and into Python
   ===================================================================== */
const pyStr = (s) => JSON.stringify(String(s));
const plain = (v) => (v !== null && typeof v === "object" ? undefined : v);      // a file from elsewhere may contain anything
const fits = (a, v) => plain(v) != null && (a.k !== "opt" || a.opts.some((o) => String(o[1]) === String(v))) && (a.src !== "pin" || /^\d{1,2}$/.test(v));
/** The value chosen in a block. What is not in the block's list (or no pin number) counts as its default, so it can never end up in the Python. */
const field = (b, n) => { const a = DEF[b.type].args[n], v = b.fields?.[n]; return String(fits(a, v) ? v : a.d ?? ""); };
/** The name of the column for a saved value: "temperature", or the words of the block. */
const columnOf = (b) => { if (!b || !DEF[b.type] || DEF[b.type].literal) return "value"; if (b.type === "sense") { const o = DEF.sense.args.Q.opts.find((x) => x[1] === field(b, "Q")); return field(b, "SRC") === "auto" ? o[0] : `${o[0]}, ${smartLabel("sense", field(b, "SRC"), b)}`.slice(0, 80); } if (b.type === "var_get") return field(b, "V"); if (b.type === "serial") return field(b, "V"); const w = toWords({ blocks: { blocks: [{ type: "say", inputs: { X: { block: b } } }] } }).trim().slice(4).replace(/^\((.*)\)$/, "$1").replace(/["\n]/g, ""); return w.slice(0, 80) || "value"; };
const isOff = (b) => !!b.disabledReasons?.length || b.enabled === false;
const inner = (b, n) => b.inputs?.[n]?.block || b.inputs?.[n]?.shadow || null;
const ident = (s) => "f_" + [...String(s)].map((c) => (/[a-zA-Z0-9]/.test(c) ? c : "_" + c.codePointAt(0).toString(16))).join("");
const optLabel = (a, v) => (a.opts.find((o) => o[1] === v) || [v])[0];
const smartLabel = (src, v, b) => (typeof blocksSmartLabel === "function" ? blocksSmartLabel(src, v, b) : v === "auto" ? "auto" : v);

/** The stacks that really run: those under a start block. Without any start block, all of them (we do what they mean). */
function runningStacks(program) {
  const tops = program.blocks?.blocks || [], hasHat = tops.some((b) => DEF[b.type]?.hat);
  return tops.filter((b) => { const d = DEF[b.type]; return d && !isOff(b) && (d.hat || (!hasHat && !d.out)); });
}

/** Does the robot have to brake by itself? Only when the program drives and doesn't watch the distance: otherwise its own limit might never be reached. */
const NOT_AHEAD = new Set(["passes", "lidar_things", "room_learn", "lidar_new", "lidar_new_at", "lidar_turn"]);      // they measure, but don't keep the robot from hitting something
/** Does this block say nothing about what is in front? Laser blocks can look to any side. An angle that is calculated may be the front. */
function notAhead(b) {
  if (NOT_AHEAD.has(b.type) || (b.type === "lidar_near" && field(b, "W") === "direction")) return true;
  const n = (k) => { const x = inner(b, k); return x?.type === "num" ? Number(field(x, "NUM")) : NaN; };
  if (b.type === "lidar_at") return Math.abs(((n("A") + 180) % 360 + 360) % 360 - 180) > 25;
  if (b.type === "lidar_zone") { const lo = Math.min(n("A"), n("B")), hi = Math.max(n("A"), n("B")); return Number.isFinite(lo) && ![-360, 0, 360].some((x) => lo <= x && x <= hi); }
  return false;
}
function wantsBrake(program) {
  const p = { blocks: { blocks: runningStacks(program) } }, { needs, types } = programNeeds(p, notAhead);      // a block lying around loose doesn't count
  return needs.has("wheels") && !needs.has("q:distance") && !needs.has("lidar") && !types.has("ultra");
}

/** brake: cm to keep free in front (0 = the robot doesn't brake by itself). */
function toPython(program, { brake = 0 } = {}) {
  const tops = program.blocks?.blocks || [], out = [];
  let n = 0;
  const value = (b, a) => {
    if (!b || !DEF[b.type]) return a?.k === "bool" ? "False" : "None";
    const d = DEF[b.type];
    return fill(b, d.py);
  };
  const fill = (b, py) => py.replace(/\{(\w+)\}/g, (_, k) => {
    const d = DEF[b.type], a = d.args[k];
    if (k === "ID") return ident(b.id || "x");
    if (k === "KEY") return pyStr(b.id || "x");
    if (k === "WHAT") return pyStr(columnOf(inner(b, "X")));
    if (k === "OPRAW") return field(b, "OP");
    if (a.k === "field") { const x = Number(field(b, k)); return a.text ? pyStr(field(b, k)) : String(Number.isFinite(x) ? x : 0); }
    if (a.k === "name" && a.group === "func") return ident(field(b, k));
    if (a.raw) return a.src === "pin" ? String(parseInt(field(b, k), 10) || 0) : field(b, k);
    if (["opt", "name", "smart"].includes(a.k)) return pyStr(field(b, k));
    return value(inner(b, k), a);
  });
  const stack = (b, ind) => {
    const lines = [], p = "    ".repeat(ind);
    for (; b; b = b.next?.block) {
      const d = DEF[b.type]; if (!d) continue;
      if (isOff(b)) continue;
      lines.push(`${p}at(${pyStr(b.id || "")})`);
      const [head, tail] = d.py.split("|");
      fill(b, head).split("\n").forEach((l) => lines.push(p + l));
      if (d.args.DO) lines.push(...(stack(inner(b, "DO"), ind + 1)), ...(inner(b, "DO") ? [] : [`${p}    pass`]));
      if (tail) lines.push(p + tail, ...stack(inner(b, "ELSE"), ind + 1), ...(inner(b, "ELSE") ? [] : [`${p}    pass`]));
    }
    return lines;
  };
  const calls = new Set(), defs = new Set();
  const walk = (b) => { for (; b; b = b.next?.block) { if (b.type === "call") calls.add(field(b, "F")); if (b.type === "def" && !isOff(b)) defs.add(field(b, "F")); Object.values(b.inputs || {}).forEach((i) => walk(i.block)); } };
  tops.forEach(walk);
  for (const f of calls) if (!defs.has(f)) out.push(`def my_${ident(f)}():`, `    raise BlockError(${pyStr(`There is no “to ${f} do” block yet. Get it from My blocks.`)})`, "");
  for (const b of runningStacks(program).sort((x, y) => (y.type === "def") - (x.type === "def"))) {
    const d = DEF[b.type];
    if (d.hat) {
      if (b.type === "def") out.push(fill(b, d.py));
      else out.push(fill(b, d.py), `def stack_${++n}():`);
      out.push(`    at(${pyStr(b.id || "")})`, ...stack(inner(b, "DO"), 1), "");
    } else out.push("@when_started", `def stack_${++n}():`, ...stack(b, 1), "");   // forgot the start block: do what they mean
  }
  const cm = Number(brake);
  if (cm > 0 && Number.isFinite(cm) && wantsBrake(program)) out.push(`brake_before(${cm})`);
  return `#!/usr/bin/env python3\n# Made with blocks in ODROID Studio. Changes here are overwritten by the blocks.\nfrom blocks_runtime import *  # noqa: F403\n\n${out.join("\n")}\nrun()\n`;
}

/** The program in plain words. */
function toWords(program) {
  const out = [], tops = program.blocks?.blocks || [], names = new Set();      // the program's own names: a sensor with the same name is written "temperature from auto"
  const collect = (b) => { for (; b; b = b.next?.block) { const d = DEF[b.type]; if (!d) continue; for (const [k, a] of Object.entries(d.args)) if (a.k === "name" && a.group === "var") names.add(field(b, k).toLowerCase()); Object.values(b.inputs || {}).forEach((i) => { collect(i?.block); collect(i?.shadow); }); } };
  tops.forEach(collect);
  const sensor = (label) => (names.has(label.toLowerCase()) ? `${label} from auto` : label);
  const expr = (b, nested) => {
    if (!b) return "?";
    const d = DEF[b.type]; if (!d) return "?";
    if (b.type === "num") return String(field(b, "NUM"));
    if (b.type === "txt") return `"${field(b, "TEXT").replace(/"/g, "'")}"`;
    if (d.hideWords) return `${nested ? "(" : ""}${sensor(optLabel(d.args.Q, field(b, "Q")))} ${optLabel(d.args.OP, field(b, "OP"))} ${expr(inner(b, "N"), true)}${nested ? ")" : ""}`;
    const s = sentence(b, d);
    return nested && Object.values(d.args).some((a) => ["num", "txt", "any", "bool"].includes(a.k)) ? `(${s})` : s;
  };
  const sentence = (b, d) => {
    const f = Object.fromEntries(Object.keys(d.args).map((k) => [k, field(b, k)]));
    if (b.type === "sense" && f.SRC === "auto") return sensor(optLabel(d.args.Q, f.Q));
    const t = (d.words && d.words(f)) || d.text;
    return segments(t).filter((s) => !s.arg || d.args[s.arg].k !== "do").map((s) => {
      if (!s.arg) return s;
      const a = d.args[s.arg];
      if (a.k === "opt") return optLabel(a, f[s.arg]);
      if (a.k === "smart") return a.src === "pin" ? f[s.arg] : quoteIf(smartLabel(a.src, f[s.arg], b));
      if (a.k === "name") return a.group === "var" ? f[s.arg] : `"${f[s.arg]}"`;
      const x = inner(b, s.arg), t = expr(x, !(a.k === "bool" && !d.op));
      return a.k === "any" && !d.out && !d.op && DEF[x?.type]?.cat === "detect" && DEF[x.type].out === "bool" && t[0] !== "(" ? `(${t})` : t;      // "say somebody is here" would be a text
    }).join(" ").replace(/ ,/g, ",");
  };
  const quoteIf = (s) => (/^[\w./-]+$/.test(s) ? s : `"${s}"`);
  const stack = (b, ind) => {
    for (; b; b = b.next?.block) {
      const d = DEF[b.type]; if (!d) continue;
      const p = "    ".repeat(ind);
      if (b.type === "ifelse") {
        out.push(`${p}if ${expr(inner(b, "C"))} then`); stack(inner(b, "DO"), ind + 1);
        out.push(`${p}else`); stack(inner(b, "ELSE"), ind + 1);
      } else { out.push(p + sentence(b, d)); if (d.args.DO) stack(inner(b, "DO"), ind + 1); }
    }
  };
  for (const b of tops) { const d = DEF[b.type]; if (!d) continue; if (d.out) continue; stack(b, 0); out.push(""); }
  return out.join("\n").trim() + (out.length ? "\n" : "");
}

/** What a program needs: Set of "wheels", "camera", "lidar", "pins", "pad", "q:distance" ... and which blocks it uses (types) */
function programNeeds(program, without = null) {
  const needs = new Set(), names = { button: new Set(), slider: new Set(), pin: new Set() }, types = new Set();
  const walk = (b) => {
    for (; b; b = b.next?.block) {
      const d = DEF[b.type]; if (!d || (isOff(b) && !d.out)) continue;
      types.add(b.type);
      const f = Object.fromEntries(Object.keys(d.args).map((k) => [k, field(b, k)]));
      if (!without?.(b)) (typeof d.needs === "function" ? d.needs(f) : d.needs || []).forEach((x) => needs.add(x));
      for (const [k, a] of Object.entries(d.args)) if (a.k === "name" && names[a.group]) names[a.group].add(f[k]);
      if (["pin_read", "pin_button", "when_pinbutton"].includes(b.type)) names.pin.add(f.P);
      Object.values(b.inputs || {}).forEach((i) => walk(i.block || i.shadow));
    }
  };
  (program.blocks?.blocks || []).forEach(walk);
  return { needs, buttons: [...names.button], sliders: [...names.slider], pins: [...names.pin], types };
}

/** Keeps what this version knows. -> {program, unknown: [types that were left out], reset: [{block, type, field}] choices that were set back}
    An unknown block is taken out of its stack, an unknown value gives way to the number or text behind it. The program that comes in is not changed. */
function splitKnown(program) {
  const unknown = new Set(), reset = [], given = program && typeof program === "object" ? program : {};
  const isObj = (x) => !!x && typeof x === "object" && !Array.isArray(x), known = (b) => isObj(b) && typeof b.type === "string" && !!DEF[b.type];
  const own = (o, k) => (Object.prototype.hasOwnProperty.call(o, k) ? o[k] : undefined);
  const note = (b) => {      // everything unknown inside a block that is left out counts too
    for (; isObj(b); b = b.next?.block) { if (!known(b)) unknown.add(String(plain(b.type) ?? "?")); if (isObj(b.inputs)) Object.values(b.inputs).forEach((i) => { note(i?.block); note(i?.shadow); }); }
  };
  const clean = (b) => {
    const { next, ...c } = b, { args } = DEF[b.type];
    if (c.fields !== undefined) {
      c.fields = {};
      for (const [k, v] of Object.entries(isObj(b.fields) ? b.fields : {})) {
        const a = own(args, k), ok = a && fits(a, v);
        if (ok) c.fields[k] = v; else { reset.push({ block: b.id, type: b.type, field: k }); if (a?.d !== undefined) c.fields[k] = a.d; }
      }
    }
    if (c.inputs !== undefined) {
      c.inputs = {};
      for (const [k, i] of Object.entries(isObj(b.inputs) ? b.inputs : {})) {
        const a = own(args, k); if (!a || !isObj(i)) { reset.push({ block: b.id, type: b.type, field: k }); note(i?.block); note(i?.shadow); continue; }
        const n = {}, value = a.k !== "do";
        for (const w of ["shadow", "block"]) {
          if (!i[w]) continue;
          const x = value ? (known(i[w]) ? clean(i[w]) : (note({ ...i[w], next: undefined }), null)) : chain(i[w]);
          if (x) n[w] = x; else if (w === "shadow" && value && a.k !== "bool") n[w] = typeof a.d === "string" ? { type: "txt", fields: { TEXT: a.d } } : { type: "num", fields: { NUM: a.d ?? 0 } };
        }
        if (n.block || n.shadow || !(i.block || i.shadow)) c.inputs[k] = n;
      }
    }
    return c;
  };
  const chain = (b) => {
    let first = null, last = null;
    for (; b; b = b.next?.block) {
      if (!known(b)) { note(isObj(b) ? { ...b, next: undefined } : { type: "?" }); if (!isObj(b)) break; continue; }
      const c = clean(b); if (last) last.next = { block: c }; else first = c; last = c;
    }
    return first;
  };
  const list = given.blocks?.blocks; if (!Array.isArray(list)) return { program: list === undefined && (given.blocks === undefined || isObj(given.blocks)) ? { ...given } : { ...given, blocks: { languageVersion: 0, blocks: [] } }, unknown: [], reset };
  const tops = list.map((b) => { const c = chain(b); if (c && !known(b)) for (const k of ["x", "y"]) if (typeof b[k] === "number") c[k] = b[k]; return c; }).filter(Boolean);      // the next block takes the place of the first
  return { program: { ...given, blocks: { ...given.blocks, blocks: tops } }, unknown: [...unknown], reset };
}

if (typeof module !== "undefined") module.exports = { DEFS, DEF, CATS, QUANTITIES, HEARS, GESTURES, BOARD_Q, AXIS_Q, GAS_Q, Q_GROUPS, segments, toPython, toWords, programNeeds, splitKnown, runningStacks, wantsBrake, isOff, inner, field, optLabel, notAhead };
