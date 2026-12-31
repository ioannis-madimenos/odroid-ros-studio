"""Screen tests of the sensors that need no wheels: the picture of the laser and the radar, pretended gestures, magnets and people."""
CASES = {}


def case(fn):
    CASES[fn.__name__] = fn.__doc__
    return fn


@case
def examples_in_two_groups():
    r"""
    const g = gallery(false); await until(() => $(".bk-gallery")); const box = $(".bk-gallery"), heads = $$("h3", box).map((h) => h.textContent); same(heads.length, 2, "groups"); must(/no wheels/.test(heads[1]), heads[1]);
    for (const id of ["guard", "presence", "radar", "zone", "counter", "shake", "spirit", "compass", "door", "air"]) must($(`[data-ex=${id}]`, box), id); clickText("Cancel"); await g;
    """


@case
def the_laser_draws_the_room_and_finds_a_visitor():
    r"""
    setMode("practice", true); await openText("Guard", BLOCK_EXAMPLES.find((e) => e.id === "guard").text); must($("#bkScan").hidden, "nothing to see before"); await runProgram(); await until(() => BK.scan?.laser && !$("#bkScan").hidden);
    same(BK.scan.laser.length, 120); await until(() => $$("#bkScan .dot").length > 60); must(/nearest thing/i.test($("#bkScan figcaption").textContent), $("#bkScan figcaption").textContent); same(!!$("#bkScan .new"), false, "nobody yet");
    await until(() => BK.scan.new, 9000, "the visitor"); await until(() => $("#bkScan .new") && BK.values.get("something new")?.v === "yes"); must(BK.scan.who, "drawn in the room"); await until(() => /Something is new/.test($("#bkLog").textContent)); await stopProgram(); await until(() => !BK.running);
    await until(() => $("#bkScan").classList.contains("old")); must(!$("#bkScan").hidden, "the last picture stays, in grey");
    """


@case
def the_radar_shows_people():
    r"""
    await openText("Radar", BLOCK_EXAMPLES.find((e) => e.id === "radar").text); await until(() => $("#bkScan").hidden, 2000, "another program, no old picture"); const f = $$("#bkControls [data-fake]").map((x) => x.dataset.fake); must(f.includes("people"), "pretend: " + f);
    await runProgram(); await until(() => BK.running); setFake("people", 2); await until(() => $$("#bkScan .who").length === 2); must(/2 people/.test($("#bkScan figcaption").textContent)); must(!$("#bkScan .dot"), "no laser here"); await until(() => typeof BK.values.get("distance")?.v === "number");
    setFake("people", 0); await until(() => !$("#bkScan .who")); must(/Nobody/.test($("#bkScan figcaption").textContent)); setFake("people", null); await stopProgram(); await until(() => !BK.running);
    """


@case
def pretended_gestures():
    r"""
    await openText("Gestures", BLOCK_EXAMPLES.find((e) => e.id === "shake").text); const b = (t) => $$("#bkControls .btn").find((x) => x.textContent === t); must(b("Shake it").disabled, "only while it runs"); await runProgram(); await until(() => BK.running && !b("Shake it").disabled); await until(() => BK.robot); await new Promise((r) => setTimeout(r, 900));
    const key = (t, k) => b(t).dispatchEvent(new KeyboardEvent(k, { key: "Enter", bubbles: true })), hold = async (t, ms) => { key(t, "keydown"); await new Promise((r) => setTimeout(r, ms)); key(t, "keyup"); await new Promise((r) => setTimeout(r, 1300)); };
    must(!$("#bkLog").textContent.trim(), "calm: " + $("#bkLog").textContent); await hold("Tap it", 200); await until(() => /Hello!/.test($("#bkLog").textContent), 3000, "tapped"); must(!/dizzy|Aaaah/.test($("#bkLog").textContent), "only tapped");
    await hold("Shake it", 1200); await until(() => /dizzy/.test($("#bkLog").textContent), 3000, "shaken"); must(!/Aaaah/.test($("#bkLog").textContent), "not dropped"); await hold("Drop it", 400); await until(() => /Aaaah/.test($("#bkLog").textContent), 3000, "dropped"); await stopProgram(); await until(() => !BK.running);
    """


@case
def pretended_magnet():
    r"""
    await openText("Door", BLOCK_EXAMPLES.find((e) => e.id === "door").text); await runProgram(); await until(() => BK.running); await until(() => BK.values.get("a magnet is near")?.v === "no"); const l = $$("#bkControls .check").find((x) => x.textContent.includes("a magnet is near")); must(l, "check box");
    $("input", l).click(); await until(() => /The door is closed/.test($("#bkLog").textContent)); $("input", l).click(); await until(() => /The door is open/.test($("#bkLog").textContent)); await stopProgram(); await until(() => !BK.running);
    """


@case
def things_of_a_robot_without_wheels():
    r"""
    const src = (id, label) => [{ id, label }], mpu = src("i2c:1:0x68:mpu", "MPU motion sensor"), hlk = src("radar:ld2450:/dev/ttyUSB1", "mmWave radar LD2450"), keep = [S.connected, BK.inv]; S.connected = true;
    BK.inv = { sources: { gforce: mpu, grav_x: mpu, people: hlk, person_dist: hlk, magnet: src("i2c:1:0x1e:hmc5883", "HMC5883L compass") }, lidars: [{ id: "rplidar:115200:/dev/ttyUSB0", label: "laser scanner (USB)" }], cameras: [], pads: [], serial: [], servos: [], displays: [], topics: [], pins: [], analog: [], missing: [], robot: null };
    try { const list = BK.ws.getToolboxCategoryCallback("BK_robot")(), types = list.filter((x) => x.kind === "block").map((x) => x.type); for (const t of ["when_motion", "when_person", "when_magnet", "lidar_new", "room_learn"]) must(types.includes(t), t); must(!JSON.stringify(list).includes("grav_x"), "the axes are not offered first");
      const t = robotThings(), n = t.map((x) => x.name).join(" | "); must(/G-force/.test(n) && !/gravity on X/i.test(n) && /Number of people, distance of a person/.test(n), n); }
    finally { [S.connected, BK.inv] = keep; }
    """


@case
def sensors_that_think():
    r"""
    await setMode("practice", true); await openText("Think", `when gesture left is made
    say "left"

when it hears "turn on the light"
    say last spoken command

when a card is shown
    say number of the card

when touch pad 3 is touched
    say "pad"

when HUSKYLENS sees number 2 becomes true
    say left/right position of what HUSKYLENS sees

when weight goes above 500
    say "heavy"`);
    await until(() => $$("#bkControls .bk-btns button").length === 5); await runProgram(); await until(() => BK.running); const log = (t) => until(() => $("#bkLog").textContent.includes(t), 8000, t), hold = async (t) => { const b = $$("#bkControls .bk-btns button").find((x) => x.textContent === t); must(b && !b.disabled, t); b.dispatchEvent(new PointerEvent("pointerdown", { pointerId: 1, bubbles: true })); b.dispatchEvent(new PointerEvent("pointerup", { pointerId: 1, bubbles: true })); };
    await until(() => BK.values.size > 2); await hold("Gesture: left"); await log("left"); await hold("Say “turn on the light”"); await log("turn on the light"); await hold("Show a card"); await log("04A1B2C3"); await hold("Touch pad 3"); await log("pad");
    const x = $("#bkControls [data-fake='husky x'] input"); x.value = -50; x.oninput(); $$("#bkControls .check").find((l) => l.textContent.includes("HUSKYLENS sees number 2")).querySelector("input").click(); await log("-50"); const w = $("#bkControls [data-fake=weight] input"); w.value = 700; w.oninput(); await log("heavy"); await stopProgram(); await until(() => !BK.running);
    const keep = [S.connected, BK.inv]; S.connected = true; const src = (id, label) => [{ id, label }], apds = src("i2c:1:0x39:apds9960", "APDS9960 colour, near and gesture sensor");
    BK.inv = { sources: { color: apds, level: apds, weight: src("i2c:1:0x64:weight", "weight sensor (HX711 on I2C)") }, extras: { gesture: apds, husky: src("plug:husky:9600:/dev/ttyUSB0", "HUSKYLENS camera") }, lidars: [], cameras: [], pads: [], serial: [{ kind: "smart", model: "husky", baud: 9600, path: "/dev/ttyUSB0", label: "USB adapter" }], servos: [], displays: [], topics: [], pins: [], analog: [], missing: [], i2c: [{ bus: 1, addr: 57, kind: "apds9960", label: "A" }, { bus: 1401, addr: 84, kind: "rotary", label: "B" }], robot: null };
    try {
      const t = robotThings(), husky = t.find((y) => /HUSKYLENS/.test(y.small)); same(t.length, 3, "one entry for each device"); must(husky.uses.some((u) => u[1] === "husky_look") && husky.title && !husky.wire, "what the camera can do"); must(/gestures/.test(t.find((y) => /APDS/.test(y.small)).name), "colours and gestures");
      const list = BK.ws.getToolboxCategoryCallback("BK_robot")().filter((y) => y.kind === "block").map((y) => y.type); for (const y of ["husky_sees", "when_gesture", "scale_empty"]) must(list.includes(y), y); same(BK.ws.getToolboxCategoryCallback("BK_talk")()[0].text, "Gestures", "what is there comes first");
      same(sensorOf("plug:husky:9600:/dev/ttyUSB0").no, "SEN0305 SEN0336"); same(sensorOf("plug:nfc:115200:/dev/x").kind, "nfc"); must(pinFacts(BK.inv)[2].text === "A, B" && pinFacts(BK.inv)[26].text !== "B", "behind a multiplexer it is still the first bus");
      same(lacksFor({ text: "when a card is shown\n    beep" }), "a card reader"); for (const y of SENSORS) must(sensorDoes(y).length > 9 && wiresOf(y).length, y.kind);
    } finally { [S.connected, BK.inv] = keep; }
    """
