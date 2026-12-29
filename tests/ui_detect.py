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
