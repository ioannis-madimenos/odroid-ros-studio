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
  { id: "alarm", cat: "show", title: "Temperature alarm", about: "Shows a graph and warns you when it gets hot.", text: `every 1 seconds
    show temperature as "room"

when temperature goes above 26
    pop up "It is getting hot!"
    beep at 990 Hz for 0.4 seconds` },
  { id: "parking", cat: "show", title: "Parking sensor", about: "Beeps faster the closer something is.", text: `when the program starts
    forever
        if distance is less than 100 then
            beep at 700 Hz for 0.05 seconds
            wait (change distance from range 5 to 100 into range 0.05 to 1) seconds` },
  { id: "logger", cat: "vars", title: "Data logger", about: "Saves a measurement every few seconds to a spreadsheet file.", text: `every 5 seconds
    save temperature to file "temperature"
    change count by 1
    show count as "saved lines"` },
  { id: "servo", cat: "pins", title: "Servo with a slider", about: "Move a servo on pin 33 from the screen.", text: `when the program starts
    forever
        move servo 33 to (change screen slider "angle" from range 0 to 100 into range 0 to 180) degrees
        wait 0.05 seconds` },
];
if (typeof module !== "undefined") module.exports = { BLOCK_EXAMPLES };
