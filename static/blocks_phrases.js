/* ODROID Studio - how people really say it. Data only; blocks_lang.js uses it when a sentence is not written like a block.
   Load this file before blocks_lang.js. Every rule is [pattern, sentence in block language, note]:
   the pattern must cover all of the words, so nothing that was typed can get lost. */
"use strict";

const PHRASES = (() => {
  const COLOR = "red|orange|yellow|green|blue|purple", BALL = "ball|thing|one|object|box|cube|block|toy|bottle|sign|dot|spot|card|cup|balloon";
  const N = "(\\d+(?:\\.\\d+)?)", SIDE = "(?: (?:to the|on the|to your|on your) (left|right))?";
  const THING = "(?:something|anything|somebody|someone|(?:an? |the |any )?(?:wall|obstacle|object|box|chair|thing))", NOTHING = "(?:nothing|nobody|no one|no (?:wall|walls|obstacle|obstacles))";
  const ME = "(?:i|you|we|it|(?:the |my )?robot)", TOO = "(?:too |very |really |so |getting )?";
  const NEAR = `(?:close|near|nearby|in front|ahead|in the way|there)(?: (?:in front )?(?:of|to) (?:you|me|it|us|the robot))?`;
  const re = (s) => new RegExp(s, "gi"), all = (s) => new RegExp(`^(?:${s})$`, "i");
  const near = (side) => (side ? `laser distance on the ${side.toLowerCase()}` : "distance");
  const CLOSE = "I used 30 cm for “close”. You can change it in the block.", FREE = "I used 30 cm for “nothing is close”. You can change it in the block.";
  const corners = (n, cm, side) => `repeat ${n} times\n    drive forward ${cm || 40} cm at 50 %\n    turn ${side || "left"} ${360 / n} degrees`;
  const GO = "(?:drive|go|move|run|walk|make|do|draw)(?: around)?(?: in)?(?: an?)?", SIZE = `(?: (?:of|with|with sides of|with sides|with a side of) ${N}(?: cm)?(?: sides?)?)?`;

  return {
    COLOR,
    /* words around the sentence that change nothing */
    before: /^(?:please|now|then|and|also|just|first|next|finally|ok|okay|hey|robot|hey robot|(?:can|could|would|will) you|i want (?:you|it|the robot) to|(?:you|it|the robot) (?:should|must|has to|have to)|(?:make|let) (?:it|the robot)|let us)(?:,\s*|\s+)/i,
    after: /(?:,\s*|\s+)(?:please|now|right now|right away|immediately|at once|thanks|thank you|(?<!\band )again)$/i,

    numbers: { zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19 },
    tens: { twenty: 20, thirty: 30, forty: 40, fourty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90 },

    /* other spellings, before the numbers and units are read */
    clean: [
      [/[’‘`]/g, "'"], [/\b(do|does|is|are|did|was|has)n'?t\b/gi, "$1 not"], [/\b(?:can't|cannot|cant)\b/gi, "can not"], [/\b(it|there|that|what)'s\b/gi, "$1 is"], [/\bi'm\b/gi, "i am"], [/\b(you|they|we)'re\b/gi, "$1 are"], [/\blet's\b/gi, "let us"],
      [/\bfwd\b/gi, "forward"], [/\b(?:bwd|bkwd)\b/gi, "backward"], [/\bdegs\b/gi, "degrees"], [/\bcolou?red\b/gi, ""],
      [re(`\\b(${COLOR}) one\\b`), "$1 thing"], [/\b(?:a couple of|a pair of)\b/gi, "2"], [/\bevery (?=(?:second|minute|hour|meter|metre)\b)/gi, "every 1 "],
      [/\bhalf an? /gi, "0.5 "], [/\b(?:an?|one) (?=(?:second|sec|minute|min|hour|meter|metre|centimeter|centimetre|degree)s?\b)/gi, "1 "],
      [/\b(?:when|whenever) (?:somebody|someone|a person|anybody|anyone|people) (?:comes?(?: in| into the room| here)?|enters?(?: the room)?|arrives?|appears?|is (?:here|in the room))\b/gi, "when somebody comes"],
      [/\b(?:when|whenever) (?:(?:somebody|someone|a person|everybody|everyone|people) (?:leaves?(?: the room)?|goes? (?:away|out)|is gone)|nobody is (?:here|in the room))\b/gi, "when somebody leaves"],
      [/\bwhen (?:the |a |my )?magnet (?:is (?:near|close)|comes (?:close|here|closer))\b/gi, "when a magnet comes near"], [/\bwhen (?:the |a |my )?magnet (?:is (?:gone|away)|leaves)\b/gi, "when a magnet goes away"],
      [/\bfor (?:at least|more than|longer than|over) (?=[\w.]+ (?:s|sec|min|h|hour)\w*\b)/gi, "for "],
      [/\ba random number\b/gi, "random number"], [/\b(?:pick |choose )?random number between (\S+) and (\S+)/gi, "random number from $1 to $2"]],
    /* ways to say what happens to the sensor. Read before everything else, so that "say ouch" behind them needs no quotes */
    early: [
      [/\bwhen (?:i|you|someone|somebody) (shake|tap|drop|move)s? (?:it|the (?:sensor|robot|box))\b/gi, (m, w) => `when it gets ${{ shake: "shaken", tap: "tapped", drop: "dropped", move: "moved" }[w.toLowerCase()]}`],
      [/\bwhen (?:it|the (?:sensor|robot|box)) (?:falls(?: down)?|is falling|gets? (?:thrown|dropped)|is (?:thrown|dropped))\b/gi, "when it gets dropped"], [/\bwhen (?:it|the (?:sensor|robot|box)) (?:is|gets) (?:turned|flipped) (?:over|upside down)\b/gi, "when it gets turned over"],
      [/\bwhen (?:i|you|someone|somebody) (?:turns?|flips?) (?:it|the (?:sensor|robot|box)) (?:over|upside down|around on its head)\b/gi, "when it gets turned over"],
      [/\b(?:when|if) (?:i|you|someone|somebody) (?:picks?|lifts?|carr(?:y|ies)|takes?) (?:it|the (?:sensor|robot|box))(?: up| away)?\b/gi, "when it gets moved"],
      [/^(?:when|if|when(?:ever)? (?:it|the (?:sensor|robot|box)) (?:is|gets?)|if (?:it|the (?:sensor|robot|box)) (?:is|gets?)) (?:picked up|lifted(?: up)?|carried)\b/gi, "when it gets moved"],
      [/^when(?:ever)? (?:it'?s )?(shaken|tapped|dropped|moved|turned over)\b/gi, "when it gets $1"], [/^if (?:it (?:is|gets) )?(tapped|dropped|turned over)\b/gi, "when it gets $1"],
      [/\bwhen (?:it|the (?:sensor|robot|box)) (?:is|gets) (tapped|dropped|moved)\b/gi, "when it gets $1"],
      [/\bwhen(?:ever)? (?:i|you|someone|somebody) (?:shows?|holds? up|holds?) (?:it )?(?:a|the|my) card\b/gi, "when a card is shown"], [/\bwhen(?:ever)? (?:i|you|someone|somebody) touch(?:es)? (?:touch )?pad (\d+)\b/gi, "when touch pad $1 is touched"],
      [/\bwhen(?:ever)? (?:i|you|someone|somebody) (?:swipes?|waves?(?: (?:my|your|a|the) hand)?)(?: to the)? (left|right|up|down)(?=$|,| )/gi, "when gesture $1 is made"], [/\bwhen(?:ever)? (?:i|you|someone|somebody) waves?(?: (?:my|your|a|the) hand)?\b/gi, "when gesture wave is made"],
      [/\bwhen(?:ever)? it (?:starts to rain|starts raining|rains)\b/gi, "when rain in the last hour goes above 0"]],
    /* after the number words became numbers */
    units: [
      [/(\d+(?:\.\d+)?)\s*(?:ms|milliseconds?)\b/gi, (_, n) => `${+(n / 1000).toFixed(4)} seconds`], [/(\d+(?:\.\d+)?)\s*(?:hours?|hrs?)\b/gi, (_, n) => `${+(n * 3600).toFixed(1)} seconds`],
      [/(\d+(?:\.\d+)?)\s*(?:mm|millimet(?:er|re)s?)\b/gi, (_, n) => `${+(n / 10).toFixed(3)} cm`], [/(\d+(?:\.\d+)?)\s*(?:inch|inches)\b/gi, (_, n) => `${+(n * 2.54).toFixed(2)} cm`], [/(\d+(?:\.\d+)?)\s*(?:feet|foot|ft)\b/gi, (_, n) => `${+(n * 30.48).toFixed(1)} cm`],
      [/(\d)\s*m\b/gi, "$1 meters"]],

    /* ways to say how fast and how far, only used in driving and turning sentences */
    speeds: [[/ (?:very )?(?:slowly|slow|carefully|gently) /, 30], [/ (?:very )?(?:fast|quickly|quick) /, 80], [/ (?:at |with )?(?:full|top|maximum|max) (?:speed|power|throttle) /, 100], [/ (?:at |with )?half (?:the )?(?:speed|power) /, 50],
      [/ (?:at |with )?(?:an? )?(?:speed |power )(?:of )?(\d+(?:\.\d+)?)(?: %)? /, 0], [/ (?:at |with )?(?:only )?(\d+(?:\.\d+)?) %(?: speed| power)? /, 0]],
    bit: / (?:just )?(?:an? (?:little|tiny|small) bit|an? (?:bit|little)|slightly) /,
    ways: [["backward", / (?:straight )?(?:backwards?|back|in reverse) /], ["forward", / (?:straight (?:ahead|forwards?|on)|forwards?|ahead|in a straight line|straight) /], ["forward-left", / forward-left /], ["forward-right", / forward-right /], ["left", / (?:to |on )?(?:the |your )?left /], ["right", / (?:to |on )?(?:the |your )?right /]],
    filler: / (?:the robot|the car|robot|please|by|your way|along|of|then) /,

    /* conditions: may stand anywhere between "if" and "then" */
    conditions: [
      [/\b(?:somebody|someone|anybody|anyone|a person) is (?:here|in the room)\b/gi, "somebody is here"], [/\b(?:nobody|no one) is (?:here|in the room)\b/gi, "not somebody is here"],
      [/\b(?:the|there is a|my) magnet is (?:near|close)\b/gi, "a magnet is near"],
      [/\b(?:it|the (?:sensor|box)) is (upside down|level|falling)\b/gi, "the sensor is $1"], [/\bsomething (?:is new|new appears|has changed) in the room\b|\bthe room (?:has )?changed\b/gi, "something new is in the room"],
      [/\b(?:(?:the|my|a) )?(?:plants?|soil|earth|flowers?|flower pot|pot) (?:(?:is|are|gets?|becomes?) (?:too |very )?dry|(?:is|are) thirsty|needs? (?:some )?water)\b/gi, "soil moisture is less than 30", "I used 30 % for “dry”. You can change it in the block."],
      [/\b(?:(?:the|my|a) )?(?:plants?|soil|earth|flowers?|flower pot|pot) (?:is|are|gets?|becomes?) (?:too |very )?wet\b/gi, "soil moisture is greater than 80", "I used 80 % for “wet”. You can change it in the block."],
      [/\b(?:it|the room|the music) (?:is|gets?|becomes?) (?:too |very )?(?:loud|noisy)\b/gi, "loudness is greater than 70", "I used 70 dB for “loud”. You can change it in the block."],
      [/\bthe air (?:is|gets?|becomes?) (?:too )?(?:bad|stale|old|used up|thick)\b|\bit (?:is|gets?) stuffy\b/gi, "CO2 is greater than 1000", "I used 1000 ppm of CO2 for bad air. You can change it in the block."],
      [/\bit (?:is|gets?|becomes?) (?:too |very )?windy\b/gi, "wind speed is greater than 8", "I used 8 m/s for “windy”. You can change it in the block."],
      [re(`\\b${ME} (?:do|does|can) not (?:see|spot|notice|detect)\\b`), "not i see"], [re(`\\b(?:${ME}|(?:the )?camera) (?:can )?(?:sees?|spots?|notices?|detects?)\\b`), "i see"],
      [/\bi see (?:some |any |a )?(?:movement|motion|something mov(?:e|ing)|someone mov(?:e|ing))\b|\b(?:something|someone|somebody|anything) (?:is moving|moves)\b|\bthere is (?:some |any )?(?:movement|motion)\b/gi, "something moves"],
      [re(`\\bi see (?:something |anything |some |any |an? |the )?(?:big |small |little )?(${COLOR})(?: (?:${BALL}))?\\b`), "i see $1"],
      [/\bnot i see (?:an? |any |the )?(?:face|faces|person|people|human|someone|somebody|anyone|anybody)\b/gi, "number of faces equals 0"], [/\bi see (?:an? |any |the )?(?:face|faces|person|people|human|someone|somebody|anyone|anybody)\b/gi, "number of faces is greater than 0"],

      [re(`\\b(?:not i see ${THING}|i see ${NOTHING}|${NOTHING} (?:is|gets|comes) ${TOO}${NEAR}|there is ${NOTHING}(?: ${NEAR})?|there is not ${THING}(?: ${NEAR})?|${THING} is not ${TOO}${NEAR})${SIDE}(?=$|,| and | or )`), (m, s) => `${near(s)} is at least 30`, FREE],
      [/\b(distance(?: on the (?:left|right|back)| of (?:the (?:nearest|new) thing|a person|person \d+)| at -?\d+(?:\.\d+)? degrees)?) is (?=\d)/gi, "$1 is at most ", "I used “at most”, because a measured distance is never exactly that number."],
      [/\b(?:the |your |my )?(?:way|path|road) is (?:clear|free|open)\b/gi, "distance is at least 30", FREE],
      [re(`\\b(?:${THING}|${ME}) (?:is|are|am|gets?|comes?) (?:closer|nearer|less) than ${N}(?: cm)?(?: away)?(?: (?:to|from) (?:${THING}|${ME}))?${SIDE}(?=$|,| and | or )`), (m, n, s) => `${near(s)} is less than ${n}`],
      [re(`\\b${THING} is (?:within|only|about|at)? ?${N}(?: cm)?(?: away)?(?: from ${ME})?${SIDE}(?=$|,| and | or )`), (m, n, s) => `${near(s)} is at most ${n}`],
      [re(`\\b(?:${THING} (?:is|gets|comes) ${TOO}${NEAR}|there is ${THING}(?: ${NEAR})?|i see (?:an? |the |any )?(?:wall|obstacle)s?(?: ${NEAR})?|${ME} (?:am|are|is|gets?|comes?) ${TOO}(?:close|near) to ${THING}|${ME} (?:reach|reaches|gets? to|comes? to|am at|are at|is at|arrives? at) (?:an?|the) (?:wall|obstacle))${SIDE}(?=$|,| and | or )`), (m, s) => `${near(s)} is less than 30`, CLOSE],

      [re(`\\b(?:it|the room) (?:is|gets|becomes) not ${TOO}dark\\b`), "light is at least 50", "I used light 50 for “dark”. You can change it in the block."],
      [re(`\\b(?:it|the room) (?:is|gets|becomes) ${TOO}dark\\b`), "light is less than 50", "I used light 50 for “dark”. You can change it in the block."],
      [re(`\\b(?:it|the room) (?:is|gets|becomes) ${TOO}(?:bright|light)\\b`), "light is greater than 200", "I used light 200 for “bright”. You can change it in the block."],
      [re(`\\b(?:it|the room) (?:is|gets|becomes) ${TOO}hot\\b`), "temperature is greater than 30", "I used 30 degrees for “hot”. You can change it in the block."],
      [re(`\\b(?:it|the room) (?:is|gets|becomes) ${TOO}cold\\b`), "temperature is less than 15", "I used 15 degrees for “cold”. You can change it in the block."],
      [/\b(?:the )?battery (?:is|gets) (?:too |very )?(?:low|almost empty|nearly empty)\b/gi, "battery is less than 20", "I used 20 % for “low”. You can change it in the block."],

      [/\b(?:i|you|someone|somebody) (?:press|presses|push|pushes|click|clicks) (?:on )?(.+?)(?=$|,| and | or )/gi, "$1 is pressed"], [/\b(?:is|gets) (?:pushed|clicked|pressed down)\b|\bgets pressed\b/gi, "is pressed"],
      [/\b(?:the )?(?:push )?button (?:on |at |of |at the )?pin (\d+) is pressed/gi, "the button on pin $1 is pressed"], [/\bthe pin (\d+) button is pressed/gi, "the button on pin $1 is pressed"],
      [/\b(?:the )?screen button ("[^"]*"|\w+) is pressed/gi, "screen button $1 is pressed"], [/\b(?:the )?("[^"]*"|\w+) button on (?:the )?screen is pressed/gi, "screen button $1 is pressed"],
      [/\b(?:[Tt]he )?(?:controller )?(A|B|X|Y|LB|RB) button(?: on (?:the )?controller)? is pressed/g, "controller button $1 is pressed"], [/\b(?:the )?(?:controller )?button (A|B|X|Y|LB|RB)(?: on (?:the )?controller)? is pressed/g, "controller button $1 is pressed"],
      [/\b(?:goes|gets|drops|falls|rises|climbs|comes|becomes) (?:to )?(?=(?:below|under|above|over|less|more|greater|smaller|bigger|higher|lower) )/gi, "is "]],

    /* whole sentences */
    table: [
      [all(`(?:turn|rotate) around(?: 180(?: degrees)?)?${SIDE}|(?:(?:make|do|take) (?:an? )?)?u[- ]?turn${SIDE}`), (m) => `turn ${m[1] || m[2] || "left"} 180 degrees`],
      [all(`turn (?:all the way|completely) around${SIDE}|(?:make|do) (?:an? )?(?:full|complete) turn${SIDE}`), (m) => `turn ${m[1] || m[2] || "left"} 360 degrees`],
      [all(`${GO} square${SIZE}${SIDE}`), (m) => corners(4, m[1], m[2])], [all(`${GO} ${N} cm square${SIDE}`), (m) => corners(4, m[1], m[2])],
      [all(`${GO} triangle${SIZE}${SIDE}`), (m) => corners(3, m[1], m[2])],
      [all(`${GO} circles?${SIDE}`), (m) => `steer: forward 50 % and right ${(m[1] || "").toLowerCase() === "left" ? -40 : 40} %\nwait 8.7 seconds\nstop driving`],
      [all("(?:do an? |make an? )?(?:little |small )?dance"), "turn left 45 degrees\nturn right 90 degrees\nturn left 45 degrees\nbeep at 880 Hz for 0.2 seconds"],
      [all("patrol|(?:do|go on) (?:an? )?patrol"), "repeat 4 times\n    drive forward 50 cm at 50 %\n    turn left 180 degrees"],
      [all("(?:drive|go|move) (?:back and forth|back and forward|backwards? and forwards?|forwards? and backwards?)(?: (\\d+) times)?"), (m) => `repeat ${m[1] || 3} times\n    drive forward 30 cm at 50 %\n    drive backward 30 cm at 50 %`],
      [all("(?:drive (?:around )?|explore |go (?:around )?|move (?:around )?)?(?:and )?(?:do not|never|without) (?:hit|hitting|bump(?:ing)? into|touch|touching|crash(?:ing)? into|run(?:ning)? into|drive into|driving into) (?:anything|something|things|(?:the |any |an? )?(?:walls?|obstacles?|objects?|boxes|box|furniture))"), "drive around at 50 % and avoid things closer than 30 cm"],
      [all("(?:drive|roam|wander|move) around(?: (?:in )?the (?:room|house))?|explore the (?:room|house)|roam|wander|avoid (?:the |all )?(?:obstacles|walls|things|everything)"), "drive around at 50 % and avoid things closer than 30 cm"],
      [all(`(?:(?:go|drive|run|move) (?:to|towards?)|find|look for|search for|search|chase|follow|catch) (?:the |an? |something |that )?(${COLOR})(?: (?:${BALL}))?(?: (?:at|with) ${N} %)?`), (m) => `follow the ${m[1]} thing at ${m[2] || 50} %`],
      [all(`(?:slowly )?follow (?:the |an? |something )?(${COLOR})(?: (?:${BALL}))? slowly|slowly follow (?:the |an? |something )?(${COLOR})(?: (?:${BALL}))?`), (m) => `follow the ${m[1] || m[2]} thing at 30 %`],
      [all("(?:drive|go|move)(?: forward)? (?:to|up to|towards?) (?:the|an?) (?:wall|obstacle)"), "drive forward at 50 %\nwait until distance is less than 30\nstop driving", CLOSE],
      [all("(?:stop|halt)(?: (?:driving|moving|rolling|turning))?(?: (?:the |your )?(?:robot|car|motors?|wheels|engine))?(?: here| there)?|(?:stand|stay|hold|be) still|brake|freeze|do not move"), "stop driving"],
      [all(`wait(?: for)? ${N}`), "wait $1 seconds"],
      [all("(?:make|play) (?:an? |some )?(?:sound|noise|tone|beep)|honk(?: the horn)?|beep once"), "beep at 660 Hz for 0.2 seconds"], [all(`(?:beep|honk) for ${N} seconds`), "beep at 660 Hz for $1 seconds"],
      [all("(?:take|make|shoot) (?:an?|1|the)?\\s*(?:photo|picture|photograph|snapshot|pic)"), "take a photo"], [all("(?:take|make) (\\d+) (?:photos|pictures|photographs|snapshots|pics)"), "repeat $1 times\n    take a photo"],
      [all("show(?: me)? (?:the )?(.+)"), 'show $1 as "$1"'], [all("(?:tell me|what is|say what) (?:the )?(.+?)(?: is)?\\??"), "say $1"]],

    /* not clear: offer both readings, never choose. The whole sentence is read again with each replacement. */
    ask: [
      [/^(?:repeat )?(?:while|as long as) (.+? for \S+ (?:seconds?|minutes?)\b.*)$/i, ["when $1"]],
      [/^(.*\bdistance is )(?=\d)/i, ["$1at least ", "$1at most "]],
      [/^(?:turn|rotate)( \d+(?:\.\d+)?)?(?: degrees)?$/i, ["turn left$1", "turn right$1"]], [/^spin(?: around)?$/i, ["turn left 360 degrees", "turn left 180 degrees"]],
      [/^((?:turn|rotate|spin) .*)slowly$/i, ["drive $1 at 30 %", "$1"]], [/^turn (left|right) (?:slowly|at (\d+) %)$/i, ["drive $1 at 30 %", "turn $1"]],
      [/^(?:drive|go|move)( forward| backward| back)? (\d+(?:\.\d+)?)$/i, (m) => ["drive$1 $2 cm", "drive$1 at $2 %", ...(+m[2] <= 20 ? ["drive$1 for $2 seconds"] : [])]],
      [/^(?:drive|go|move) (\d+(?:\.\d+)?) cm (?:to the )?(left|right)$|^(?:drive|go|move) (?:to the )?(left|right) (\d+(?:\.\d+)?) cm$/i, ["turn $2$3 then drive forward $1$4 cm"]],
      [/^((?:drive|go|move)(?: forward| backward| back)?) (\d+(?:\.\d+)?) cm for (\d+(?:\.\d+)?) seconds$/i, ["$1 $2 cm", "$1 for $3 seconds"]],
      [/^(?:drive |go |move )?(?:slower|more slowly)$|^slow down$/i, ["drive forward at 30 %"]], [/^(?:drive |go |move )?faster$|^speed up$/i, ["drive forward at 80 %"]],
      [/^wait (?:a (?:moment|bit|little)|a little bit|shortly)$/i, ["wait 1 seconds", "wait 5 seconds"]],
      [/^turn (left|right) (?:and|or) (?:then )?(left|right)$/i, ["turn $1 then turn $2", "turn $1", "turn $2"]],
      [/^(?:do not|never) (?:drive|go|move|turn|run)\b.*$/i, ["stop driving"]],
      [/^(.+?)(?:,? and|,? then|[,.;]) if (.+?),? (?:then )?((?:stop|turn|drive|go|beep|say)\b.*)$/i, ["$1 until $2 then $3", "forever $1 and if $2 then $3"]],
      [/^((?:drive|go|move|back|reverse)\b.*?) until (?:the |a )?(?:wall|distance|obstacle|object|box) is (\d+(?:\.\d+)?)(?: cm)?(?: away)?$/i, ["$1 until distance is at least $2"]],
      [/\bunless\b/i, ["until"]], [/^(.+?) and (stop|stop driving|turn .+?) if (.+)$/i, ["$1 until $3 then $2", "if $3 then $1 and $2"]],
      [/^(.+?) and (.+?) (when|if) (.+)$/i, ["$1 until $4 then $2", "$3 $4 then $1 and $2"]], [/^(.+?) (when|if) (.+?) and (.+)$/i, ["$2 $3 then $1 and $4"]],
      [/^(.+?),? (?:and then|and|then) (.+) (\S+) times$/i, ["repeat $3 times $1 and $2", "$1 then repeat $3 times $2"]], [/^(drive|go|move)( forward| backward| back)? (\S+) times$/i, ["repeat $3 times drive$2 30 cm"]],
      [/\b(?:the |a )?button (?=is pressed)/i, ["the button on pin 16 ", 'screen button "Go" ']], [/\b(?:i|you) (?:press|push|click) (?:the |a )?button\b/i, ["the button on pin 16 is pressed", 'screen button "Go" is pressed']],
      [/^(.+?) until (.+)$/i, ["when $2 then stop driving", "$1"]], [/^((?:go to|follow|find|chase|drive to) .+?) (?:and|then|and then) stop$/i, ["$1"]],
      [/^((?:go|drive|run) to|find|look for|chase|follow) (?:the |a |an )?(?:ball|thing|object)$/i, ["$1 the red ball", "$1 the blue ball"]],
      [/^(?:stop|drive|turn) (?:at|before|in front of|near) (?:the|a) wall$/i, ["when distance is less than 30 then stop driving", "drive forward until distance is less than 30"]],
      [/^(?:turn|switch) (?:on|off) (?:it|that|(?:the |a |my )?[\w -]+)$|^(?:turn|switch) (?:it|that|(?:the |a |my )?[\w -]+) (?:on|off)$/i, (m) => [`turn pin 11 ${/\boff\b/i.test(m[0]) ? "off" : "on"}`]],
      [/^(?:play|sing) .+$/i, ["beep"]]],

    lamps: ["led", "light", "lamp", "bulb"],
    hints: { slow: "drive", slower: "drive", fast: "drive", faster: "drive", speed: "drive top_speed", song: "beep buzzer", play: "beep", melody: "beep buzzer", wall: "sense follow_wall explore", dark: "sense", hot: "sense", picture: "photo", camera: "photo cam_sees", go: "drive" },
    /* words that say nothing about which block is meant */
    small: "the a an to in is it of and then me my you your for with at on be do not i that this some please robot when if there from by nothing".split(" "),
    /* correct words that are not in any block: never "repaired" into something else */
    known: ("zoom about plant soil dry wet pot flower thirsty loud noisy after again ahead anything around away because before between block bottle bring bump card careful carefully chair clean clap close closer come couple crash cube dark detect does done down draw each else empty explore face find finish first flash floor friend front further "
      + "game gently gets give goes good great hand have heat hello here high hold home horn hour hours house into jump keep kick kitchen know last later left lift like line little long look lunch make many more most much near nearby nearer never next nice noise nothing object once only open other otherwise "
      + "over person picture place play player press pull push quick quickly really right ring road room round sandwich search shine sing slow slower slowly smoke some somebody someone something song soon sound start stay step still straight than that them then there these they thing this those throw today together tomorrow "
      + "touch toward towards triangle twice under unless very walk wall walls wander want water welcome well were what where which will with without word work write your dance circle square patrol sees full half little bright cold rain rains kitchen table door please thanks hour minute minutes meter meters metres metre inch inches feet").split(" "),
  };
})();

if (typeof module !== "undefined") module.exports = PHRASES;
