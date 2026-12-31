/* ODROID Studio - example programs, written as pseudocode (the app turns them into blocks). */
"use strict";
const BLOCK_EXAMPLES = [
  { id: "avoid", cat: "smart", title: "Avoid obstacles", about: "Drives around and turns away before it hits something.", text: `when the program starts
    say "Here I go!"
    drive around at 60 % and avoid things closer than 30 cm` },
  { id: "avoid2", cat: "sense", title: "Avoid obstacles, step by step", about: "The same idea made from simple blocks, to see how it works.", text: `when the program starts
    forever
        if distance is less than 30 then
            drive backward at 40 % for 0.5 seconds
            turn right 70 degrees
        else
            drive forward at 50 %` },
  { id: "follow", cat: "camera", title: "Follow a red ball", about: "The camera looks for something red and drives to it.", text: `when the program starts
    follow the red thing at 60 %

when the camera sees red
    say "I found it!"
    beep at 880 Hz for 0.2 seconds` },
  { id: "square", cat: "move", title: "Drive a square", about: "Four sides, four corners.", text: `when the program starts
    repeat 4 times
        drive forward 45 cm at 60 %
        turn left 90 degrees
    say "Done!"` },
  { id: "blink", cat: "pins", title: "Blink an LED", about: "The classic first program. LED and resistor on pin 11.", text: `when the program starts
    forever
        turn pin 11 on
        wait 0.5 seconds
        turn pin 11 off
        wait 0.5 seconds` },
  { id: "remote", cat: "remote", title: "Remote control", about: "Drive with the on-screen joystick or a game controller.", text: `when the program starts
    drive with the controller at up to 70 %

when screen button "Horn" is pressed
    beep at 440 Hz for 0.3 seconds` },
  { id: "alarm", cat: "show", still: 1, title: "Temperature alarm", about: "Shows a graph and warns you when it gets hot.", text: `every 1 seconds
    show temperature as "room"

when temperature goes above 26
    pop up "It is getting hot!"
    beep at 990 Hz for 0.4 seconds` },
  { id: "parking", cat: "show", title: "Parking sensor", about: "Beeps faster the closer something is.", text: `when the program starts
    forever
        if distance is less than 100 then
            beep at 700 Hz for 0.05 seconds
            wait (change distance from range 5 to 100 into range 0.05 to 1) seconds` },
  { id: "logger", cat: "vars", still: 1, title: "Data logger", about: "Saves a measurement every few seconds to a spreadsheet file.", text: `every 5 seconds
    save temperature to file "temperature"
    change count by 1
    show count as "saved lines"` },
  { id: "servo", cat: "pins", title: "Servo with a slider", about: "Move a servo on pin 33 from the screen.", text: `when the program starts
    forever
        move servo 33 to (change screen slider "angle" from range 0 to 100 into range 0 to 180) degrees
        wait 0.05 seconds` },
  { id: "plant", cat: "sense", icon: "drop", still: 1, title: "Water the plant", about: "A soil moisture sensor tells when the plant is thirsty, and when it has had enough.", text: `when soil moisture goes below 30
    pop up "I am thirsty!"
    speak "Please water me"

when soil moisture goes above 70
    say "Thank you, that is enough."

every 2 seconds
    show soil moisture as "soil moisture"` },
  { id: "station", cat: "show", icon: "list", still: 1, title: "Weather station", about: "Shows what it measures, saves it in a table, and says when the air is bad.", text: `every 2 seconds
    show temperature as "temperature"
    show humidity as "humidity"

every 60 seconds
    save temperature to file "station"
    save humidity to file "station"

when humidity goes above 65
    pop up "Open a window"` },
  { id: "motion", cat: "detect", icon: "person", still: 1, title: "Light when somebody moves", about: "A motion sensor (PIR) on a pin. The lamp goes off when nobody has moved for a while. Lamp on pin 11.", text: `when the on/off sensor notices something
    turn pin 11 on

when not the on/off sensor notices something for 20 seconds becomes true
    turn pin 11 off` },
  { id: "learn", cat: "smart", icon: "sparkle", still: 1, title: "Learn by showing", about: "Shows it two situations. Then it says which one it sees, with whatever sensors it has.", text: `when the program starts
    pop up "Leave everything as it is"
    wait 2 seconds
    learn this as "normal" for 4 seconds
    pop up "Now change something and keep it like that"
    wait 5 seconds
    learn this as "different" for 4 seconds
    pop up "Ready. Change it, and I tell you what I see"
    forever
        show what it looks like as "I see"
        wait 0.5 seconds` },
  { id: "strange", cat: "smart", icon: "activity", still: 1, title: "Something is unusual", about: "Learns by itself what is normal for a sensor, and tells you when it changes.", text: `every 1 seconds
    show temperature as "temperature"

when temperature is unusual becomes true
    pop up "The temperature is unusual"` },
  { id: "guard", cat: "detect", still: 1, title: "Room guard", about: "The laser scanner remembers the room and tells you when something new is in it.", text: `when the program starts
    remember the room with the laser
    say "I am watching"
    forever
        if something new is in the room then
            show distance of the new thing as "distance"
            show direction of the new thing as "direction"
        wait 0.2 seconds

when something new is in the room becomes true
    pop up "Something is new in the room!"
    beep at 880 Hz for 0.5 seconds` },
  { id: "presence", cat: "detect", icon: "person", still: 1, title: "Light when somebody is here", about: "A mmWave radar also notices people who sit still. Lamp on pin 11.", text: `when somebody comes
    turn pin 11 on
    say "Hello!"

when somebody leaves
    turn pin 11 off` },
  { id: "radar", cat: "detect", icon: "person", still: 1, title: "People radar", about: "Shows where somebody is and how fast they come closer.", text: `when the program starts
    forever
        show number of people as "people"
        show (distance of person 1) as "distance"
        show (direction of person 1) as "direction"
        show (speed of person 1) as "comes closer"
        wait 0.2 seconds` },
  { id: "zone", cat: "detect", icon: "alert", still: 1, title: "Do not come too close", about: "The laser watches one part of the room, for example in front of a machine.", text: `when the program starts
    forever
        if laser sees something between -40 and 40 degrees closer than 80 cm then
            beep at 990 Hz for 0.1 seconds
            show "stop" as "zone"
        else
            show "free" as "zone"
        wait 0.1 seconds` },
  { id: "counter", cat: "detect", icon: "activity", still: 1, title: "Count visitors", about: "A distance sensor beside a door counts who walks past.", text: `when the program starts
    forever
        set visitors to (how often something passed closer than 60 cm)
        wait 0.2 seconds

every 60 seconds
    save visitors to file "visitors"` },
  { id: "shake", cat: "detect", icon: "move", still: 1, title: "Do not drop me", about: "A motion sensor notices taps, shaking and falling.", text: `when it gets tapped
    say "Hello!"

when it gets shaken
    say "Stop that, I feel dizzy!"

when it gets dropped
    say "Aaaah!"
    beep at 1200 Hz for 0.4 seconds` },
  { id: "spirit", cat: "detect", icon: "ruler", still: 1, title: "Spirit level", about: "Gravity tells how it stands. Tap the sensor to make its position level.", text: `every 0.2 seconds
    show tilt forward/back as "forward and back"
    show tilt left/right as "left and right"
    show side that is up as "up"

when the sensor is level becomes true
    beep at 660 Hz for 0.1 seconds

when it gets tapped
    this position is level` },
  { id: "compass", cat: "detect", icon: "compass", still: 1, title: "Compass", about: "Calibrates a magnetometer first, then shows where it points.", text: `when the program starts
    say "Turn me slowly in every direction"
    calibrate the compass for 20 seconds
    forever
        show compass direction as "degrees"
        show compass point as "point"
        wait 0.3 seconds` },
  { id: "door", cat: "detect", icon: "magnet", still: 1, title: "Door alarm with a magnet", about: "A magnetometer on the frame, a small magnet on the door. Start it with the door open.", text: `when a magnet comes near
    say "The door is closed"

when a magnet goes away
    pop up "The door is open!"
    save "open" to file "door"` },
  { id: "air", cat: "detect", icon: "cloud", still: 1, title: "Fresh air reminder", about: "A CO2 sensor tells when it is time to open a window.", text: `every 10 seconds
    show CO2 as "CO2"
    save CO2 to file "co2"

when CO2 goes above 1200
    pop up "Please open a window"

when CO2 goes below 800
    say "The air is fresh again"` },
  { id: "voicelamp", cat: "talk", icon: "sound", still: 1, title: "Lamp that listens", about: "The voice sensor SEN0539 hears the command, after its wake word. Lamp on pin 11.", text: `when it hears "turn on the light"
    turn pin 11 on

when it hears "turn off the light"
    turn pin 11 off` },
  { id: "face", cat: "talk", icon: "camera", still: 1, title: "It knows my face", about: "HUSKYLENS learns your face with the button on the camera. Then the robot greets you.", text: `when the program starts
    HUSKYLENS looks for faces

when HUSKYLENS sees number 1 becomes true
    say "Hello, I know you!"

every 0.5 seconds
    show number of things HUSKYLENS sees as "faces"` },
  { id: "wave", cat: "talk", icon: "activity", still: 1, title: "Wave at it", about: "A gesture sensor switches a lamp with your hand. Lamp on pin 11.", text: `when gesture right is made
    turn pin 11 on

when gesture left is made
    turn pin 11 off` },
  { id: "card", cat: "talk", icon: "sparkle", still: 1, title: "Only with my card", about: "Shows the number of a card first. Write the number of yours into the program. Lock or lamp on pin 11.", text: `when a card is shown
    show number of the card as "card"
    if number of the card equals "write it here" then
        say "Welcome!"
        turn pin 11 on
        wait 3 seconds
        turn pin 11 off
    else
        beep at 300 Hz for 0.4 seconds` },
  { id: "kitchen", cat: "talk", icon: "box", still: 1, title: "Kitchen scale", about: "Shows the weight. Press “Empty” when only the bowl is on it.", text: `every 0.5 seconds
    show weight as "weight"

when screen button "Empty" is pressed
    the scale is empty now

when weight goes above 500
    pop up "That is half a kilo"` },
];
if (typeof module !== "undefined") module.exports = { BLOCK_EXAMPLES };
