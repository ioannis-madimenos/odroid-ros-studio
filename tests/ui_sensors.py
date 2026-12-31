"""Screen tests for finding, adding, calibrating and using sensors, for "Show me", and for programs that only measure."""
CASES = {}


def case(fn):
    CASES[fn.__name__] = fn.__doc__
    return fn


@case
def found_by_its_number():
    r"""
    window.AS = (s) => document.querySelector("#modalRoot .as " + s); window.closeAll = async () => { for (const b of $$("#modalRoot .modal-back").reverse()) document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); await until(() => !$("#modalRoot").firstChild); };
    const inp = $("#bkSay"), type = async (t) => { inp.focus(); inp.value = t; inp.dispatchEvent(new Event("input", { bubbles: true })); await sleep(60); return $$("#bkIdeas button").map((x) => x.textContent); };
    const a = await type("SEN0193"); must(a.length === 1 && /Soil moisture sensor/.test(a[0]), a); must(!(await type("SEN0395")).some((x) => /send message|shaken/.test(x)), "nothing guessed from single letters"); must(/I don’t know SEN9999/.test((await type("SEN9999"))[0]));
    const co = await type("co2"); must(/CO2/.test(co[0]) && co.some((x) => /When CO2 goes above 1000|when CO2/i.test(x)), co); await type("");
    addSensor(); await until(() => AS(".as-find")); const f = AS(".as-find"), look = (t) => { f.value = t; f.oninput(); return $$("#modalRoot .as-list .li b").map((x) => x.textContent); };
    same(look("sen 0193"), ["Soil moisture sensor"]); must(look("plant").length >= 3); same(look("SEN0395").length, 2, "by USB or on a pin"); same(look("zzz").length, 4, "asks how it is connected"); must(/don’t know a sensor/.test(AS(".as-none").textContent));
    look("scd41"); $$("#modalRoot .as-list .li")[0].click(); await sleep(50); same($$("#modalRoot .as-wires tr").map((x) => x.textContent), ["+ or VCCpin 1 (3.3 V)", "− or GNDpin 6 (GND)", "D or SDApin 3 (data)", "C or SCLpin 5 (clock)"]); must(/Connect your robot/.test(AS("").textContent || $("#modalRoot .as").textContent)); await closeAll();
    """


@case
def add_calibrate_and_use():
    r"""
    const live = (v) => R.ev({ t: "live", values: v }); await openText("Plant", "when the program starts\n    beep"); fakeRobot({ analog: [0, 1, 2, 3].map((n) => ({ id: "i2c:1:0x48:" + n, label: "ADS1115 input A" + n })), robot: { v: 1, name: "Robbie", drive: { kind: "none" }, front: "auto", ultra: null, parts: [], sensors: [], brake_cm: 15 } }); linkChanged(); await setMode("robot", true);
    addSensor("", { sensor: SENSOR["analog:soil"] }); await until(() => AS("select")); AS("select").value = "i2c:1:0x48:2"; AS("select").onchange({ target: AS("select") }); await sleep(30); must(/input A2/.test(AS(".as-wires").textContent), AS(".as-wires").textContent); clickText("Add it", $("#modalRoot"));
    await until(() => R.runs.length === 1); same(R.robot.sensors, [{ id: "s1", kind: "soil", name: "Soil moisture sensor", supply: 3.3, at: "i2c:1:0x48:2", divide: 1 }]); must(/own_volts\("own:s1"\)/.test(R.runs[0].code), R.runs[0].code); same(BK.inv.sources.moisture, [{ id: "own:s1", label: "Soil moisture sensor" }], "it is a measurement now");
    live({ now: [40, "%"], volts: [2.61, "V"] }); await until(() => /40 %/.test(AS("[data-live]").textContent)); const rem = () => $$("#modalRoot .as-step .btn"); rem()[0].click(); await sleep(30); live({ now: [90, "%"], volts: [1.31, "V"] }); await sleep(30); rem()[1].click(); await until(() => R.robot.sensors[0].cal); same(R.robot.sensors[0].cal, { dry: 2.61, wet: 1.31 }); await until(() => R.runs.length === 2);
    const use = $$("#modalRoot .as-uses .btn").map((x) => x.textContent); same(use[1], "When soil moisture goes below 30 %"); $$("#modalRoot .as-uses .btn")[1].click(); await until(() => !$("#modalRoot").firstChild); await until(() => typesNow().includes("when_sensor")); must(!R.on, "the test has ended");
    await showScreen("robot"); await sleep(50); const rows = $$("#robotPage [aria-labelledby=rpHas] .li b").map((x) => x.textContent); must(rows.includes("Soil moisture") && rows.includes("3 free analog inputs") && rows.includes("Add a sensor"), rows);
    $("#robotPage [data-a=own]").click(); await until(() => AS("")|| $("#modalRoot .as")); clickText("Remove it", $("#modalRoot")); await until(() => !R.robot.sensors.length); await until(() => !$("#modalRoot").firstChild); must(!BK.inv.sources.moisture);
    addSensor("", { sensor: SENSOR["pin:pir"] }); await until(() => AS("select")); clickText("Add it", $("#modalRoot")); await until(() => R.robot.sensors.length === 1 && BK.inv.switches?.length === 1); must(+R.robot.sensors[0].pin > 0); await until(() => R.on); live({ now: ["yes", ""] }); await until(() => /Somebody moves/.test(AS("[data-live]").textContent)); await closeAll(); await until(() => !R.on);
    const u = Lang.understand("when somebody comes turn pin 11 on", langOpts()); same([u.sure, u.node.type, u.node.fields.S], [true, "when_notice", "own:s1"], "sentences know the motion sensor"); await showScreen("program");
    """


@case
def show_me_finds_the_limit():
    r"""
    const live = (v) => R.ev({ t: "live", values: v }), s = (id, label) => [{ id, label }]; fakeRobot({ sources: { distance: s("i2c:1:0x29:vl53l0x", "VL53L0X"), temperature: s("i2c:1:0x44:sht3x", "SHT3x") }, robot: { v: 1, name: "Robbie", drive: { kind: "none" }, front: "auto", ultra: null, parts: [{ name: "lamp", pin: 11 }], sensors: [], brake_cm: 15 } }); linkChanged(); await setMode("robot", true);
    showMe(); await until(() => R.on); let d = 120; const iv = setInterval(() => live({ distance: [d + Math.random(), "cm"], temperature: [21 + Math.random() / 10, "°C"] }), 60), b = () => $("#modalRoot .sm .btn.primary"); await until(() => b() && !b().disabled, 3000); b().click(); await until(() => /Now show me/.test($("#modalRoot .sm").textContent), 9000); d = 14; await sleep(100); b().click(); await until(() => /I found it/.test($("#modalRoot .sm").textContent), 9000); clearInterval(iv);
    must(/Distance below (50|60|70) cm/.test($("#modalRoot .sm .li").textContent), $("#modalRoot .sm .li").textContent); same($$("#modalRoot .sm .li").length, 1, "the temperature did not change"); $("#modalRoot .sm select").value = "lamp"; $("#modalRoot .sm select").onchange({ target: $("#modalRoot .sm select") }); b().click(); await until(() => BK.name.startsWith("Notice it") && typesNow().includes("when_sensor")); await until(() => !R.on);
    must(/when distance goes below/.test(toWords(bkSave())) && /turn pin 11 on/.test(toWords(bkSave())) && /turn pin 11 off/.test(toWords(bkSave())), toWords(bkSave())); S.connected = false; BK.inv = null; linkChanged(); setMode("practice", true); window.fetch = __fetch;
    """


@case
def practice_a_plant():
    r"""
    await openText("Plant2", BLOCK_EXAMPLES.find((e) => e.id === "plant").text); must($("#bkMap").hidden && !$("#bkRoomFold").hidden, "no driving room for a plant"); await runProgram(); await until(() => BK.running && BK.values.has("soil moisture")); const l = $("#bkControls [data-fake=moisture]"); must(l, "a slider"); const i = $("input", l); must(!/thirsty/.test($("#bkLog").textContent), "calm at first"); i.value = 10; i.oninput(); await until(() => /thirsty/.test($("#bkLog").textContent), 4000);
    await until(() => (BK.hist.get("soil moisture")?.length || 0) > 2, 9000); const row = $$("#bkValues .bk-val").find((x) => x.dataset.k === "soil moisture"); row.click(); await until(() => $("#bkValues .bk-graph svg")); must(/limit 30, 70/.test($("#bkValues .bk-graph").textContent), $("#bkValues .bk-graph").textContent); row.click(); await until(() => !$("#bkValues .bk-graph")); await stopProgram(); await until(() => !BK.running);
    await openText("PIR", BLOCK_EXAMPLES.find((e) => e.id === "motion").text); await runProgram(); await until(() => BK.running); const c = $$("#bkControls .check").find((x) => /on\/off sensor/.test(x.textContent)); must(c, "a check box"); $("input", c).click(); await until(() => BK.values.get("pin 11")?.v === "on", 4000); await stopProgram(); await until(() => !BK.running);
    """


@case
def tables_of_measurements():
    r"""
    await openText("Table", 'every 0.3 seconds\n    save temperature to file "uitable"\n    save CO2 to file "uitable"'); await runProgram(); await until(() => !$("#bkFile").hidden && /line/.test($("#bkFile").textContent), 9000); await sleep(1200); await stopProgram(); await until(() => !BK.running); $("#bkFile .btn").click(); await until(() => $("#modalRoot .sv-table"));
    same($$("#modalRoot .sv-table th").map((x) => x.textContent), ["time", "temperature", "CO2"]); must($$("#modalRoot .sv-table td").length >= 6 && $$("#modalRoot .sv-table tr")[1].children[1].textContent > 0, "values"); await closeAll(); showTable("", "practice"); await until(() => /uitable/.test($("#modalRoot").textContent)); await closeAll();
    """


@case
def typed_words_are_the_program():
    r"""
    await openText("W", "when the program starts\n    beep"); blocksTab("words"); const t = $("#bkWords"); t.value = "when the program starts\n    say \"from words\""; t.oninput(); await runProgram(); await until(() => /from words/.test($("#bkLog").textContent), 6000); await until(() => !BK.running); must(typesNow().includes("say") && !typesNow().includes("beep"));
    blocksTab("words"); t.value = "when the program starts\n    fribble the wobble"; t.oninput(); await runProgram(); await sleep(300); must(!BK.running && BK.tab === "words" && $("#bkWordErrors .bk-werr"), "stays where the mistake is"); await openText("W2", "when the program starts\n    beep");
    """


@case
def little_helpers():
    r"""
    await openText("H", "when the program starts\n    drive around at 60 % and avoid things closer than 30 cm"); const inp = $("#bkSay"), type = async (x) => { inp.focus(); inp.value = x; inp.dispatchEvent(new Event("input", { bubbles: true })); await sleep(60); return $$("#bkIdeas button"); };
    let l = await type("faster"); must(/60 % to 80 %/.test(l[0].textContent), l[0].textContent); l[0].dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); await until(() => /at 80 %/.test(toWords(bkSave()))); await sleep(200); BK.ws.undo(false); await until(() => /at 60 %/.test(toWords(bkSave())));
    addStacks(LangProgram("when it gets shaken\n    say \"ouch\"").blocks.blocks); await until(() => typesNow().includes("when_motion")); same(BK.ws.getTopBlocks(false).length, 2);
    const w = BK.ws, b = Blockly.serialization.blocks.append({ type: "when_sensor", x: 28, y: 900, inputs: { N: { shadow: { type: "num", fields: { NUM: 20 } } } } }, w); b.setFieldValue("co2", "Q"); await until(() => b.getInputTargetBlock("N").getFieldValue("NUM") === 1000 || +b.getInputTargetBlock("N").getFieldValue("NUM") === 1000); same(b.getFieldValue("OP"), ">"); b.getInputTargetBlock("N").setFieldValue("100", "NUM"); b.setFieldValue("<", "OP"); await sleep(250); must(checkNow().some((n) => n.rule === "reach"), "CO2 never goes below 100");
    await openText("L", "when it gets shaken\n    say \"ouch\""); await runProgram(); await until(() => BK.running && BK.robot); await sleep(700); const s = $$("#bkControls .btn").find((x) => x.textContent === "Shake it"); press(s, "pointerdown"); await new Promise((r) => setTimeout(r, 80)); press(s, "pointerup"); await until(() => /ouch/.test($("#bkLog").textContent), 4000, "one click is enough"); await stopProgram(); await until(() => !BK.running);
    """


@case
def all_my_sensors():
    r"""
    fakeRobot({ sources: { co2: [{ id: "i2c:1:0x62:scd4x", label: "SCD4x CO2 sensor" }], temperature: [{ id: "i2c:1:0x62:scd4x", label: "SCD4x CO2 sensor" }], shake: [{ id: "i2c:1:0x68:mpu", label: "MPU motion sensor" }] } }); await showScreen("robot"); await sleep(50);
    $("#robotPage [data-a=station]").click(); await until(() => screenNow() === "program" && /every 2 seconds/.test(toWords(bkSave()))); const w = toWords(bkSave()); must(/show temperature as "temperature"\n\s+show CO2 as "CO2"/.test(w) && /save CO2 to file "my sensors"/.test(w) && /when CO2 goes above 1200/.test(w) && !/shaking/.test(w), w);
    S.connected = false; BK.inv = null; linkChanged(); setMode("practice", true); await runProgram(); await until(() => BK.running && BK.values.has("CO2") && BK.values.has("temperature"), 9000); await until(() => $$("#bkValues .bk-val").length >= 2 && $("#bkValues .mean"));
    same($$("#bkValues .bk-val").slice(0, 2).map((x) => x.dataset.k), ["temperature", "CO2"], "in the order of the program"); must(/°C/.test($$("#bkValues .bk-val b")[0].textContent) && /ppm/.test($$("#bkValues .bk-val b")[1].textContent), "with units"); same($("#bkValues .mean").textContent, "fresh air");
    must(!$("#bkWall").hidden); $("#bkWall").click(); must($$("#bkBig .wv").length >= 2 && /ppm/.test($("#bkBig").textContent)); document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); must(!$("#bkBig") && BK.running, "Escape closes it and nothing else"); await stopProgram();
    await openText("Drive", "when the program starts\n    drive forward at 30 %\n    show 5 as \"x\"\n    wait 5 seconds"); await runProgram(); await until(() => BK.values.has("x"), 9000); await sleep(200); must($("#bkWall").hidden, "not while something drives"); await stopProgram();
    """


@case
def beginners_get_out():
    r"""
    const live = (v) => R.ev({ t: "live", values: v }), wires = (k) => $$("#modalRoot .as-wires tr").map((x) => x.textContent).join(" | "), analog = [{ id: "iio:0:2", label: "analog pin 40" }, { id: "i2c:1:0x48:0", label: "ADS1115 input A0" }]; await openText("N", "when the program starts\n    beep");
    fakeRobot({ analog, sources: { temperature: [{ id: "i2c:1:0x44:sht3x", label: "SHT3x climate sensor" }] }, robot: { v: 1, name: "R", drive: { kind: "none" }, front: "auto", parts: [], sensors: [] } });
    addSensor("", { sensor: SENSOR["analog:gas"] }); await until(() => AS("select")); must(/20 kΩ from the signal to the input, 10 kΩ from the input to GND/.test(wires()), "a 1.8 V input: " + wires()); await closeAll();
    addSensor("", { sensor: SENSOR["analog:wind"] }); await until(() => AS("select")); must(/its own 12 V supply/.test(wires()) && !/3.3 V/.test($("#modalRoot .as-wires svg, #modalRoot .as-pins")?.textContent || ""), "no red wire on a pin"); await closeAll();
    addSensor("", { sensor: SENSOR["pin:pir"] }); await until(() => AS("select")); clickText("Add it", $("#modalRoot")); await until(() => R.robot.sensors.length === 1 && AS("input[maxlength]")); const i = AS("input[maxlength]"); i.focus(); i.value = "Front do"; i.oninput(); live({ now: ["yes", ""] }); await sleep(500);
    same(AS("input[maxlength]").value, "Front do", "a new drawing keeps what was typed"); AS("input[maxlength]").value = "Front door"; AS("input[maxlength]").oninput(); clickText("Done", $("#modalRoot")); await until(() => !$("#modalRoot").firstChild); same(R.robot.sensors[0].name, "Front door", "one click on Done keeps the name");
    addSensor("hc-sr04"); await until(() => /Trig and Echo/.test(AS(".as-list").textContent)); AS(".as-find").value = "MQ135"; AS(".as-find").oninput(); must($$("#modalRoot .as-list .li").length >= 1, "known by the word"); await closeAll();
    addSensor("", { how: "analog" }); await until(() => $$("#modalRoot .as-list .li").length > 40); same($("#modalRoot .as-list .li b").textContent, "Another analog sensor", "the way out comes first"); await closeAll();
    """


@case
def show_me_in_an_open_room():
    r"""
    const live = (v) => R.ev({ t: "live", values: v }); fakeRobot({ sources: { distance: [{ id: "i2c:1:0x29:vl53l0x", label: "VL53L0X" }] } }); showMe(); await until(() => R.on); let d = null; const iv = setInterval(() => live({ distance: [d, "cm"] }), 60), b = () => $("#modalRoot .sm .btn.primary");
    await until(() => b() && !b().disabled); b().click(); await until(() => /Come closer/.test($("#modalRoot .sm").textContent) && !b().disabled, 9000); d = 120; await sleep(200); b().click(); await until(() => /Distance below/.test($("#modalRoot .sm").textContent), 9000); must(/nothing in reach/.test($("#modalRoot .sm").textContent)); clearInterval(iv); await closeAll();
    """
