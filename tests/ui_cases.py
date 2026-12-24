"""More screen tests for ui_test.py: the set-up wizard with a pretend robot, program files, missions."""
GROUPS = {"wizard": {}, "missions": {}, "editor": {}}
HELP = r"""
window.fakeRobot = (over = {}) => {
  const R = window.R = { posts: [], jogs: [], runs: [], stops: 0, robot: null, slow: 0, live: null, brake: false, fail: null };
  const ev = (m) => (evHandlers.blk || []).forEach((f) => f({ type: "blk", ...m }));
  R.ev = ev; R.end = (finished) => { if (!R.on) return; R.on = false; clearInterval(R.iv); clearTimeout(R.to); ev({ t: "stopped", finished, reason: finished ? "done" : "stop" }); ev({ t: "ended", code: 0, stderr: "" }); };
  window.__fetch ||= window.fetch;
  window.fetch = async (u, o = {}) => {
    const b = typeof o.body === "string" ? JSON.parse(o.body) : null, ok = (x, status = 200) => new Response(JSON.stringify(x), { status });
    if (!S.connected) return __fetch(u, o);
    if (u === "/api/blocks/robot") { R.posts.push(b); if (R.fail) return ok({ error: R.fail }, 400); if (R.on) return ok({ error: "Stop the program first." }, 409); R.robot = { ...b, updated: "now" }; return ok(R.robot); }
    if (u === "/api/blocks/run" && b.mode === "robot") { await sleep(R.slow); R.runs.push(b); R.on = true; ev({ t: "run", mode: "robot", name: b.name });
      const s = b.code.match(/drive_for\(.*, (\d+)\)/); if (s) { if (R.brake) R.to = setTimeout(() => ev({ t: "brake", on: true, d: 20 }), 100); else R.to = setTimeout(() => R.end(true), 250); }
      if (/ultrasonic/.test(b.code)) R.iv = setInterval(() => ev({ t: "live", values: { front: [R.live, "show"] } }), 60);
      return ok({ ok: true }); }
    if (u === "/api/blocks/programs") { const r = await (await __fetch(u, o)).json(); return ok(R.on ? { ...r, running: true, mode: "robot", name: R.runs.at(-1)?.name } : r); }
    if (u === "/api/blocks/send") { if (b.jog) R.jogs.push([Date.now(), ...b.jog]); return ok({ ok: true }); }
    if (u === "/api/blocks/stop") { R.stops++; R.end(false); return ok({ ok: true }); }
    return __fetch(u, o);
  };
  S.connected = true; S.board = { id: "b1", name: "Robbie" };
  BK.inv = { model: "N2", sources: {}, cameras: [], lidars: [], analog: [], displays: [], serial: [], servos: [], pads: [], topics: [], i2c: [], missing: [], ros: false, robot: null, pins: N2_PINS.map((n) => ({ n, used: "", note: [19, 21, 23, 24].includes(n) ? "SPI" : "" })), ...over };
};
window.w$ = (s) => document.querySelector("#modalRoot " + s);
window.W$ = (id) => w$(`[data-w=${id}]`);
window.press = (el, t) => el.dispatchEvent(new PointerEvent(t, { pointerId: 1, bubbles: true }));
HTMLElement.prototype.setPointerCapture = () => {}; SVGElement.prototype.setPointerCapture = () => {};
"""


def _case(group):
    def add(fn):
        GROUPS[group][fn.__name__.strip("_")] = fn.__doc__
        return fn
    return add


case = _case("wizard")


@case
def s1_move():
    r"""fakeRobot(); BK.mode = "robot"; robotWizard(); await until(() => w$(".wz")); await sleep(250);"""


@case
def s2_pins():
    r"""W$("next").click(); await until(() => w$(".wz-pins")); same(R.posts.length, 0, "nothing stored before pins"); await sleep(150);"""


@case
def s3_wheels():
    r"""W$("next").click(); await until(() => W$("lifted")); same(R.posts.length, 1); must(W$("hold").disabled && w$("[data-turned=left]").disabled, "disabled"); W$("lifted").click(); await until(() => R.runs.length); must(!W$("hold").disabled, "enabled");
    press(W$("hold"), "pointerdown"); await sleep(600); must(R.jogs.length >= 3, "jogs " + R.jogs.length); press(W$("hold"), "pointerup"); const n = R.jogs.length; await sleep(400); same(R.jogs.length, n, "no jog after release");
    w$("[data-turned=right]").click(); await sleep(100);"""


@case
def s4_solved():
    r"""w$("[data-way=backward]").click(); await sleep(50); press(W$("hold"), "pointerdown"); await sleep(400); press(W$("hold"), "pointerup"); same(R.jogs.at(-1).slice(1), [1, 1]); w$("[data-turned=left]").click(); w$("[data-way=forward]").click(); await until(() => /Done/.test(modalText()));
    same(R.robot.drive.left, [35, 36, 26]); same(R.robot.drive.right, [31, 29, 32]); same(BK.running, false); await sleep(200);"""


@case
def s5_sensor():
    r"""W$("next").click(); await until(() => w$("[data-has=yes]")); w$("[data-has=yes]").click(); await sleep(50); W$("try").click(); await sleep(200); must(/No answer/.test(modalText()), "null reading"); R.live = 42.3; await until(() => /42 cm/.test(modalText()));"""


@case
def s6_measure():
    r"""W$("next").click(); await until(() => W$("floor")); same(R.robot.ultra, { trig: 13, echo: 15 }); same(BK.inv.sources.distance[0].id, "ultra:13:15"); must(W$("go").disabled, "needs tick"); W$("floor").click(); await sleep(30); W$("go").click(); await until(() => W$("cm")); must(W$("next").disabled, "no number yet"); W$("cm").value = "62"; W$("cm").oninput(); await sleep(150);"""


@case
def s7_turn():
    r"""W$("next").click(); await until(() => /How far|Turn left/.test(modalText()) && w$(".wz-goodline")); same(R.robot.drive.top_cm_s, 62); W$("go").click(); await until(() => w$(".wz-dial")); const g = w$(".wz-dial"), r = g.getBoundingClientRect();
    g.dispatchEvent(new PointerEvent("pointerdown", { pointerId: 1, clientX: r.left + 20, clientY: r.top + r.height / 2 })); same(w$(".wz-deg").textContent, "90°"); W$("more").click(); same(w$(".wz-deg").textContent, "1 turn and 90°"); g.dispatchEvent(new PointerEvent("pointerdown", { pointerId: 1, clientX: r.left + 60, clientY: r.top + r.height - 20 })); await sleep(200);"""


@case
def s8_end():
    r"""W$("next").click(); await until(() => W$("close")); must(R.robot.drive.top_deg_s > 100 && R.robot.drive.measured, "stored"); await sleep(200);"""


@case
def s9_card():
    r"""W$("close").click(); blocksTab("devices"); await until(() => $("#bkRobot")); BK.inv.robot.parts = [{ name: "lamp", pin: 11 }]; renderDevices(); await sleep(200);"""


@case
def close_stops():
    r"""fakeRobot(); robotWizard({ step: "wheels" }); await until(() => W$("lifted")); W$("lifted").click(); await until(() => R.on); const s = R.stops; document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); await until(() => !w$(".wz")); await sleep(50); must(R.stops > s && !R.on, "stopped"); same(WZ, null);"""


@case
def close_while_starting_stops():
    r"""fakeRobot(); R.slow = 400; robotWizard({ step: 3 }); await until(() => W$("lifted")); W$("lifted").click(); await sleep(100); w$(".wz").closest(".modal-back").dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); await until(() => !w$(".wz")); await sleep(700); must(R.runs.length === 1 && !R.on, "the late start is stopped again");"""


@case
def hold_survives_starting_and_space_stops():
    r"""fakeRobot(); R.slow = 500; robotWizard({ step: 3 }); await until(() => W$("lifted")); W$("lifted").click(); await sleep(50); const b = W$("hold"); press(b, "pointerdown"); await sleep(900); must(b.isConnected, "button stays"); must(R.jogs.length >= 2, "jogs after start"); 
    b.dispatchEvent(new KeyboardEvent("keydown", { key: " ", bubbles: true, cancelable: true })); await until(() => !R.on); const n = R.jogs.length; await sleep(400); same(R.jogs.length, n, "nothing after space"); press(b, "pointerup");
    const c = W$("hold"); R.slow = 0; c.dispatchEvent(new KeyboardEvent("keydown", { key: " ", bubbles: true, cancelable: true })); await sleep(300); same(R.on, false, "space never starts it");
    c.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); await until(() => R.jogs.length > n + 1, 3000, "Enter holds"); await sleep(3300); const m = R.jogs.length; await sleep(400); same(R.jogs.length, m, "at most 3 seconds"); must(R.jogs.at(-1)[0] - R.jogs[n][0] < 3000, "time"); c.dispatchEvent(new KeyboardEvent("keyup", { key: "Enter", bubbles: true })); window.dispatchEvent(new Event("blur")); """


@case
def nothing_turned():
    r"""w$("[data-turned=none]").click(); await until(() => /Nothing turned/.test(modalText())); must(/own power/.test(modalText()) && /GND/.test(modalText()), "checklist"); await sleep(100); same(R.on, false); W$("pins").click(); await until(() => w$(".wz-pins"));
    const at = () => [...document.querySelectorAll(".wz-slot b")].map((x) => x.textContent); w$("[data-slot='2']").click(); W$("nowire").click(); same(at()[2], "no wire"); w$("[data-slot='0']").click(); w$("[data-pin='31']").click(); same(at().slice(0, 2), ["pin 31", "pin 29"], "swapped, never double"); must(w$("[data-pin='6']").disabled, "GND"); W$("next").click(); await until(() => W$("lifted")); same(R.robot.drive.left, [31, 29, 0]);"""


@case
def same_wheel_twice():
    r"""if (!W$("lifted").checked) W$("lifted").click(); await sleep(50); for (let i = 0; i < 2; i++) { press(W$("hold"), "pointerdown"); await sleep(350); press(W$("hold"), "pointerup"); w$("[data-wheel=left]").dispatchEvent(new MouseEvent("click", { bubbles: true })); await until(() => w$("[data-way=forward]")); w$("[data-way=forward]").click(); await sleep(60); } must(/left wheel both times/.test(modalText()), "asks again"); same(R.posts.length, 1, "nothing stored"); must(/first wheel/.test(W$("hold").textContent), "from the start");"""


@case
def refused_is_told():
    r"""R.fail = "Pin 29 is used twice."; w$("[data-step=pins]").click(); await until(() => w$(".wz-pins")); W$("next").click(); await until(() => /used twice/.test(w$(".wz-err").textContent)); must(w$(".wz-pins"), "stays"); await sleep(80); R.fail = null; WZ.ctl.close(); await sleep(50);"""


@case
def braked_and_stopped_drives_do_not_count():
    r"""fakeRobot(); R.brake = true; robotWizard({ step: "measure" }); await until(() => W$("floor")); W$("floor").click(); await sleep(30); W$("go").click(); await until(() => /closer than 25 cm/.test(modalText())); must(!W$("cm") && W$("next").disabled, "no number asked"); await sleep(100);
    R.brake = false; W$("go").click(); await until(() => R.on); W$("stop").click(); await until(() => /stopped early/.test(modalText())); must(!W$("cm"), "not used"); W$("go").click(); await until(() => W$("cm")); W$("cm").value = "2"; W$("cm").oninput(); W$("next").click(); await until(() => /too little/.test(modalText())); W$("skip").click(); await until(() => /How fast does it turn/.test(modalText())); WZ.ctl.close(); await sleep(50);"""


@case
def asks_when_a_program_runs():
    r"""fakeRobot(); BK.running = true; robotWizard(); await until(() => /A program is running/.test(modalText())); clickText("Cancel", $("#modalRoot")); await sleep(80); must(!w$(".wz"), "refused"); BK.running = false; BK.inv.autostart = "Guard"; robotWizard({ step: "wheels" }); await until(() => w$(".wz")); must(/Guard/.test(modalText()) && /stopped for this test/.test(modalText()), "autostart told"); WZ.ctl.close(); await sleep(50);"""


@case
def ros_robot():
    r"""fakeRobot({ ros: true, drive_topics: ["/diff/cmd_vel"] }); robotWizard(); await until(() => w$(".wz")); must(w$("[data-kind=ros]").classList.contains("on"), "ROS suggested"); W$("next").click(); await until(() => w$("[data-topic]")); same(W$("topic").value, "/diff/cmd_vel"); await sleep(100);"""


@case
def ros_robot2():
    r"""W$("next").click(); await until(() => w$("[data-has=no]")); same(R.robot.drive.topic, "/diff/cmd_vel"); w$("[data-has=no]").click(); W$("next").click(); await until(() => W$("floor")); W$("floor").click(); W$("go").click(); await until(() => W$("cm")); must(/top_speed\(40\)/.test(R.runs.at(-1).code), "fixed speed"); W$("cm").value = "60"; W$("next").disabled = false; W$("cm").oninput(); W$("next").click(); await until(() => /wheel size/.test(modalText())); same(R.robot.drive.top_cm_s, 40); WZ.ctl.close(); await sleep(50);"""


@case
def remember_motors_once():
    r"""fakeRobot(); S.ui.seen = {}; const p = LangProgram('when the program starts\n    my robot\'s motors: left pins 11 13 speed 33 , right pins 16 18 speed 35\n    my robot\'s top speed is 55 cm per second\n    drive forward 10 cm'); must(JSON.stringify(p).includes("motor_pins"), "block"); rememberMotors(p); await until(() => /Remember these motors/.test($("#toasts").textContent)); clickText("Remember them", $("#toasts")); await until(() => R.robot); same(R.robot.drive.left, [11, 13, 33]); same(R.robot.drive.top_cm_s, 55); R.robot = null; BK.inv.robot = null; $("#toasts").innerHTML = ""; rememberMotors(p); await sleep(50); must(!/Remember these/.test($("#toasts").textContent), "once");"""


@case
def new_card():
    r"""fakeRobot({ robot_copy: true }); blocksTab("devices"); must(/Set up Robbie/.test($("#bkRobot").textContent) && /saved on this computer/.test($("#bkRobot").textContent), "both"); await sleep(150);"""


@case
def card_changes():
    r"""BK.inv.robot = defaultRobot("R", null); renderDevices(); $(".pins [data-pin='12']").click(); menuItem("Give it a name"); await until(() => w$("input[name=name]")); w$("input[name=name]").value = "lamp"; w$("select").value = "12"; clickText("OK", $("#modalRoot")); await until(() => R.robot?.parts.length); same(R.robot.parts, [{ name: "lamp", pin: 12 }]); await until(() => /Lamppin 12/.test($("#bkDevices").textContent)); BK.inv = null; S.connected = false; setMode("practice");"""


@case
def history():
    r"""await openText("H1", "when the program starts\n    drive forward 40 cm\n    beep\n    say \"old\""); loadProgram("H1", LangProgram("when the program starts\n    beep")); await saveProgram("words"); await sleep(50); showHistory(); await until(() => w$(".pf-words .other")); same([...document.querySelectorAll(".pf-words .other")].length, 2, "two lines marked"); must(/before “Turn into blocks”/.test(modalText()), "reason"); await sleep(150);"""


@case
def history_back():
    r"""clickText("Go back to this", $("#modalRoot")); await until(() => typesNow().includes("say")); same(BK.name, "H1"); await sleep(100); same((await api("/api/blocks/history?name=H1")).versions.length, 2, "the newer state is kept"); showHistory(); await until(() => w$(".pf-words div")); await sleep(100); clickText("Open as a copy", $("#modalRoot")); await until(() => BK.name !== "H1"); same(BK.name, "H1 copy");"""


@case
def bin_():
    r"""await post("/api/blocks/op", { op: "delete", name: "H1 copy" }); await openProgram("H1"); showBin(); await until(() => w$(".pf-bin .btn")); await sleep(120);"""


@case
def bin_back():
    r"""w$(".pf-bin .btn").click(); await until(() => /The bin is empty/.test(modalText())); clickText("Open it", $("#toasts")); await until(() => /^H1 copy/.test(BK.name)); must(!w$(".pf-bin"), "closed");"""


@case
def drop_and_import():
    r"""const mk = (t, n = "X.robot") => new File([t], n), dt = (f) => { const d = new DataTransfer(); d.items.add(f); return d; }; const t = toExchange("../a/b", { ...LangProgram("when the program starts\n    beep\n    wait 1 seconds"), studio: { format: 1, world: { evil: 1 } } }, "3.1.0").replace('"beep"', '"future"');
    const f = mk(t); $("#blocks").dispatchEvent(new DragEvent("dragover", { bubbles: true, cancelable: true, dataTransfer: dt(f) })); must($(".pf-drop"), "hint"); $("#blocks").dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: dt(f) })); must(!$(".pf-drop"), "gone");
    await until(() => /a block this version doesn't know/.test(modalText())); await sleep(120);"""


@case
def import_opens():
    r"""clickText("Open it", $("#modalRoot")); await until(() => BK.name === "a b"); await sleep(100); same([BK.running, BK.mode, typesNow().includes("wait"), BK.meta.world], [false, "practice", true, undefined]); $("#toasts").innerHTML = ""; await importFile(new File(["{}"], "y.json")); must(/not a program from/.test($("#toasts").textContent), "told"); await importFile(new File([new Uint8Array(3e6)], "y.json")); must(/too big/.test($("#toasts").textContent), "big");
    let got = null; const c = URL.createObjectURL; URL.createObjectURL = (b) => (got = b, c.call(URL, b)); await exportProgram(); URL.createObjectURL = c; same(JSON.parse(await got.text()).name, "a b");"""


@case
def real_runtime():
    r"""fakeRobot(); const f = window.fetch; window.room = { ...WORLDS.living, fakes: undefined }; R.sent = [];
    window.fetch = async (u, o = {}) => { if (/blocks\/(run|send|stop)/.test(u)) { let b = JSON.parse(o.body || "{}"); if (/run/.test(u)) b = { ...b, mode: "practice", world: room }; R.sent.push([u, b]); return __fetch(u, { ...o, body: JSON.stringify(b) }); } return f(u, o); };
    robotWizard({ step: "wheels" }); await until(() => W$("lifted")); W$("lifted").click(); await until(() => WZ.test?.state === "on"); await sleep(400); press(W$("hold"), "pointerdown"); await until(() => BK.values.get("wheel test")?.v === "motor 1 on"); press(W$("hold"), "pointerup"); await until(() => BK.values.get("wheel test")?.v === "off", 1500, "off after release");
    w$("[data-turned=left]").click(); w$("[data-way=forward]").click(); press(W$("hold"), "pointerdown"); await until(() => BK.values.get("wheel test")?.v === "motor 2 on"); WZ.ctl.close(); await until(() => !BK.running, 4000, "closing ends the real test");"""


@case
def real_sensor():
    r"""robotWizard({ step: "sensor" }); await until(() => w$("[data-has=yes]")); w$("[data-has=yes]").click(); W$("try").click(); await until(() => /\d+ cm/.test(w$(".wz-live .n").textContent)); W$("endtest").click(); await until(() => !BK.running && W$("try")); must(!w$(".wz-err span").textContent, "no complaint"); W$("next").click(); await until(() => W$("floor"));"""


@case
def real_measure():
    r"""room = { ...room, start: [60, 64, 0] }; W$("floor").click(); W$("go").click(); await until(() => /closer than 25 cm/.test(modalText())); await until(() => !BK.running); room = { ...room, boxes: [], w: 900, h: 600, start: [200, 300, 0], real: { lin: 1.5, ang: 1 } }; W$("go").click(); await until(() => W$("cm")); W$("cm").value = Math.hypot(BK.robot.x - 200, BK.robot.y - 300); W$("cm").oninput(); W$("next").click(); await until(() => /turning/.test(modalText())); must(Math.abs(R.robot.drive.top_cm_s - 60) < 2, "speed " + R.robot.drive.top_cm_s);
    W$("go").click(); await until(() => w$(".wz-dial")); await sleep(100); for (let i = 0; i < 9; i++) w$(".wz-dial").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true })); same(w$(".wz-deg").textContent, "135°"); W$("next").click(); await until(() => W$("close")); must(Math.abs(R.robot.drive.top_deg_s - 100) < 1, "turn"); W$("close").click(); """


@case
def blind():
    r"""robotWizard({ step: "measure" }); await until(() => W$("floor")); WZ.test = { kind: "drive", state: "on" }; R.ev({ t: "brake", on: true, d: null, why: "blind" }); R.ev({ t: "ended" }); must(/doesn't answer/.test(modalText()), "blind"); WZ.ctl.close();"""


case = _case("missions")


@case
def m_next_and_back():
    r"""await startMission('star'); await sleep(200); same(BK.name,'Mission 2: Reach the star'); Blockly.serialization.workspaces.load(LangProgram(MISSIONS[1].solution), BK.ws); await sleep(200); await runProgram(); await until(()=>/Done in/.test($('#bkMission').textContent),20000); await until(()=>!BK.running); same(S.ui.missions.star,2);
 clickText('Next mission',$('#bkMission')); await until(()=>BK.meta.mission==='corner'); await sleep(300); must(/flag/.test($('#bkMission').textContent),'card 3'); same(BK.name,'Mission 3: Around the corner');
 await startMission('star'); await until(()=>BK.meta.mission==='star'); await sleep(200); same(BK.name,'Mission 2: Reach the star','the old attempt'); must(/150/.test(toWords(bkSave())),'with my blocks');
 clickText('Start over'); await until(()=>BK.name==='Mission 2: Reach the star 2'); await sleep(200); must(/50 cm/.test(toWords(bkSave())),'fresh');"""


@case
def m_hints_solution():
    r"""for (let i=0;i<2;i++){ await runProgram(); await until(()=>BK.running); await until(()=>!BK.running,9000); await sleep(150);} must(/Show me a solution/.test($('#bkMission').textContent),'after two tries');
 clickText('Hint',$('#bkMission')); clickText('Next hint',$('#bkMission')); clickText('Next hint',$('#bkMission')); const n=typesNow().length; $('#bkMission .chip-b').click(); await sleep(200); same(typesNow().length,n+1,'hint adds');
 clickText('Show me a solution',$('#bkMission')); await until(()=>$('#modalRoot').children.length); clickText('Put it into',$('#modalRoot')); await sleep(900); same(toWords(bkSave()).trim(),MISSIONS[1].solution); same(BK.meta.mission,'star'); const v=(await api('/api/blocks/history?'+qs({name:BK.name}))).versions; must(v.length>=1,'old kept');"""


@case
def m_robot_mode_and_leave():
    r"""must(BK.ws.getToolbox().getToolboxItems().length===2,'two groups'); clickText('Show all blocks',$('#bkMission')); await sleep(100); must(BK.ws.getToolbox().getToolboxItems().length>=12,'all'); clickText('Leave the mission',$('#bkMission')); await sleep(200); must($('#bkMission').hidden,'gone'); await until(()=>!BK.saveTimer); await sleep(200); await openProgram(BK.name); await sleep(200); must($('#bkMission').hidden && currentWorld().id==='mission-star','stays a normal program with its room');"""


@case
def m_drag_while_running():
    r"""await openText('D','when the program starts\n    forever\n        wait 1 seconds'); await runProgram(); await until(()=>BK.running && BK.robot); await sleep(300); const c=$('#bkMap'),r=c.getBoundingClientRect(),s=r.width/400; c.setPointerCapture=()=>{};
 const ev=(t,x,y)=>c.dispatchEvent(new PointerEvent(t,{clientX:r.left+x*s,clientY:r.top+y*s,pointerId:1,bubbles:true,button:0,pointerType:'mouse'}));
 ev('pointermove',60,135); ev('pointerdown',60,135); for(let i=1;i<=10;i++){ev('pointermove',60+i*14,135-i*3.5); await sleep(25);} ev('pointerup',200,100); await sleep(500); must(Math.hypot(BK.robot.x-200,BK.robot.y-100)<3,'robot '+BK.robot.x+','+BK.robot.y); same(currentWorld().start,WORLDS.living.start);
 const red=currentWorld().balls.red; ev('pointerdown',red[0],red[1]); ev('pointermove',red[0]-20,red[1]+10); ev('pointerup',red[0]-20,red[1]+10); await sleep(400); same(BK.world.balls.red,[red[0]-20,red[1]+10],'the runtime moved it too'); await stopProgram(); await until(()=>!BK.running); same(currentWorld().balls.red,[red[0]-20,red[1]+10],'kept');"""


@case
def m_bump_marks_block():
    r"""await openText('BB','when the program starts\n    drive backward at 100 %'); await runProgram(); await until(()=>$('.bk-bumped'),9000,'red frame'); must(WorldView.flash,'flash'); await stopProgram(); await until(()=>!BK.running);"""


@case
def m_from_home():
    r"""showScreen('home'); await startMission('ball'); await sleep(300); must(!$('#blocks').hidden && missionActive().id==='ball','from the start screen'); S.connected=true; BK.mode='robot'; missionShow(); must($('#bkMission').hidden,'hidden for the real robot'); await openProgram('Mission 7: Find the blue ball'); await sleep(200); same([BK.mode,$('#bkMission').hidden],['practice',false]); S.connected=false;"""


@case
def m_solution_asks_when_not_saved():
    r"""BK.meta && 0; await startMission('star'); await sleep(400); addNode(newBlock('beep')); await until(()=>!BK.saveTimer && $('#bkSaved').textContent==='saved'); const real=api; let bad=true, tries=0; api=async(p,...a)=>{ if(bad && p==='/api/blocks/program'){tries++; throw new Error('No space left on device');} return real(p,...a); };
 try { addNode(newBlock('say')); await until(()=>BK.unsaved); const m=missionOpen(), before=JSON.stringify(typesNow()); must(m,'mission open');
 let done=false; missionSolution(m).then(()=>done=true); await until(()=>$('#modalRoot').children.length); clickText('Put it into',$('#modalRoot')); await sleep(900);
 must(/could not be saved/.test(modalText()),'asked; now '+JSON.stringify(typesNow())+' before '+before+' undo disabled '+$('#bkUndo').disabled+' file has say '+(await server(BK.name)).includes('"say"'));
 clickText('Cancel',$('#modalRoot')); await until(()=>done); same(JSON.stringify(typesNow()),before,'kept');
 bad=false; missionSolution(m); await until(()=>$('#modalRoot').children.length); clickText('Put it into',$('#modalRoot')); await sleep(900); same(toWords(bkSave()).trim(),m.solution);
 const v=(await api('/api/blocks/history?'+qs({name:BK.name}))).versions; let ok=false; for(const x of v) ok ||= JSON.stringify(await api('/api/blocks/version?'+qs({name:BK.name,id:x.id}))).includes('"say"'); must(ok,'old one in history');
 bad=true; addNode(newBlock('beep')); await until(()=>BK.unsaved); missionSolution(m); await until(()=>$('#modalRoot').children.length); clickText('Put it into',$('#modalRoot')); await until(()=>/could not be saved/.test(modalText())); clickText('Go on',$('#modalRoot')); await sleep(400); same(toWords(bkSave()).trim(),m.solution,'go on');
 } finally { api=real; }"""


@case
def reload_keeps_progress():
    r"""same(S.ui.missions.star, 2); await openProgram("Mission 3: Around the corner"); await sleep(200); same(missionActive()?.id, "corner"); must(!$("#bkMission").hidden, "card is back");"""


case = _case("wizard")


@case
def trust_question_is_plain():
    r"""const real = api; api = async (p, o) => { if (p !== "/api/connect") return real(p, o); const e = new Error("x"); e.data = { need_trust: true, fingerprint: "SHA256:abc", algorithm: "ssh-ed25519" }; throw e; };
    const r = connectFlow({ host: "a", user: "b" }).catch((e) => e.message); await until(() => modalText().includes("your own robot")); must(!$(".modal .fp").closest("details").open, "fingerprint is under Details"); clickText("Cancel", $("#modalRoot")); same(await r, "Connection cancelled."); api = real;"""


@case
def double_click_does_not_swap_the_motors():
    r"""fakeRobot(); robotWizard({ step: "wheels" }); await until(() => W$("lifted")); W$("lifted").click(); await until(() => R.on); const turn = async (side) => { press(W$("hold"), "pointerdown"); await sleep(350); press(W$("hold"), "pointerup"); w$(`[data-turned=${side}]`).click(); await until(() => w$("[data-way=forward]")); };
    await turn("left"); w$("[data-way=forward]").click(); await sleep(60); await turn("right"); const b = w$("[data-way=forward]"); b.click(); b.click(); await until(() => /Done/.test(modalText())); await sleep(300); same(R.robot.drive.left, [29, 31, 32]); same(R.robot.drive.right, [35, 36, 26]); WZ.ctl.close(); S.connected = false; BK.inv = null; setMode("practice");"""


case = _case("editor")


@case
def older_copy_on_the_robot():
    r'''fakeRobot(); BK.mode="robot"; await openText("Auto","when the program starts\n    say \"a\""); BK.inv.autostart="Auto"; BK.inv.autostart_hash=await codeHash(pythonOf(bkSave(),"robot")); $("#toasts").innerHTML="";
await runProgram(); await until(()=>R.on); R.end(true); await sleep(200); must(!/older version/.test($("#toasts").textContent),"same: silent"); addNode(newBlock("beep")); await sleep(50); await saveProgram();
const f=window.fetch; R.auto=[]; window.fetch=async(u,o={})=>{ if(u==="/api/blocks/autostart"){const b=JSON.parse(o.body); R.auto.push(b); return new Response(JSON.stringify({ok:true,name:b.name,hash:await codeHash(b.code)}));} return f(u,o);};
await runProgram(); await until(()=>R.on); const seen=pythonOf(bkSave(),"robot"); await openText("Other","when the program starts\n    say \"other\""); R.end(true); await sleep(200); same(R.auto.length,0);
await openProgram("Auto"); await until(()=>/older version/.test($("#toasts").textContent),4000,"told on open"); await openProgram("Other"); clickText("Send the new one",$("#toasts")); await until(()=>R.auto.length); same([R.auto[0].name,R.auto[0].code===seen],["Auto",true],"right program"); const hs=await codeHash(seen); await until(()=>BK.inv.autostart_hash===hs); $("#toasts").innerHTML="";
await openProgram("Auto"); await sleep(200); must(!/older version/.test($("#toasts").textContent),"silent again"); addNode(newBlock("beep")); await sleep(50); await runProgram(); await until(()=>R.on); $("#bkStop").click(); await until(()=>/older version/.test($("#toasts").textContent),3000,"told after run"); S.connected=false; BK.inv=null; setMode("practice"); $("#toasts").innerHTML="";'''


@case
def damaged_program_at_start():
    r'''await openText("Bad","when the program starts\n    beep"); const real=api; api=async(p,o)=>{ if(p.startsWith("/api/blocks/program?")&&p.includes("Bad")){const e=new Error("This program file is damaged.");e.data={};throw e;} return real(p,o);};
BK.name=""; store.set("bkLast","Bad"); await openLast(); await sleep(100); must(/^My program/.test(BK.name),"name "+BK.name); addNode(newBlock("say")); await until(()=>!BK.saveTimer); await sleep(200); must((await server(BK.name)).includes('"say"'),"saved");
await openText("Zed","when the program starts\n    beep"); store.set("bkLast","Zed"); const l=(await api("/api/blocks/programs")).programs.map(p=>p.name); api=async(p,o)=>{ if(p.startsWith("/api/blocks/program?")){const e=new Error("This program file is damaged.");e.data={};throw e;} return real(p,o);};
$("#toasts").innerHTML=""; await deleteProgram(); api=real; must(!$("#modalRoot").children.length,"no question"); must(BK.name!=="Zed"&&BK.name,"new: "+BK.name); await sleep(900); const names=async()=>(await api("/api/blocks/programs")).programs.map(p=>p.name); must(!(await names()).includes("Zed"),"stays deleted"); clickText("Undo",$("#toasts")); await until(async()=>(await names()).includes("Zed"),3000,"Undo brings it back");'''


@case
def newer_program_at_start():
    r'''const p=LangProgram("when the program starts\n    wait 1 seconds"); p.blocks.blocks[0].inputs.DO.block.next={block:{type:"future_block"}}; await post("/api/blocks/program",{name:"Nw",data:p}); BK.name=""; store.set("bkLast","Nw"); await openLast(); same(BK.name,"Nw (copy)"); await sleep(100);'''


@case
def space_bar_stops_after_any_click():
    r'''fakeRobot(); BK.mode="robot"; await openText("Sp","when the program starts\n    forever\n        if screen button \"go\" is pressed\n            drive forward"); S.ui.seen={["wheels:b1"]:1}; const go=async()=>{ BK.stops0=R.stops; runProgram("x"&&null); await sleep(200); if(/How does your robot drive/.test(modalText())) clickText("Run anyway",$("#modalRoot")); await until(()=>R.on&&BK.running); await sleep(200); };
const sp=(el)=>{ el.focus(); const e=new KeyboardEvent("keydown",{key:" ",bubbles:true,cancelable:true}); el.dispatchEvent(e); return e.defaultPrevented; };
for (const q of ['#bkTabs [data-tab=words]','#bkStop','#bkRun','#bkProgram']) { await go(); sp($(q)); await until(()=>!R.on,1500,"stop from "+q); }
await go(); $("#bkSay").focus(); must(!sp($("#bkSay")),"typing"); await sleep(100); must(R.on,"still on"); const b=$("#bkControls .bk-btns button"); must(b,"screen button"); b.focus(); press(b,"pointerdown"); press(b,"pointerup"); must(document.activeElement!==b,"no focus after a click"); sp(document.body); await until(()=>!R.on,1500,"after a click"); 
await go(); const c=$("#bkControls .bk-btns button"); sp(c); await sleep(100); must(R.on&&c.classList.contains("held"),"keyboard hold stays"); await stopProgram(); S.connected=false; BK.inv=null; setMode("practice");'''


@case
def nothing_runs_on_under_another_program():
    r'''setMode("practice"); await openText("RUN1","when the program starts\n    forever\n        turn left 20 degrees"); await runProgram(); await until(()=>BK.running); const ex=BLOCK_EXAMPLES[2], i=$("#bkSay"); i.value=ex.title; i.oninput(); const b=[...document.querySelectorAll("#bkIdeas button")].find(x=>/example program/.test(x.textContent)); b.dispatchEvent(new MouseEvent("mousedown",{bubbles:true,cancelable:true})); await until(()=>BK.name.startsWith(ex.title)); await sleep(300); same((await api("/api/blocks/programs")).running,false); same(BK.running,false);
await openText("RUN2","when the program starts\n    forever\n        turn left 20 degrees"); await runProgram(); await until(()=>BK.running); const real=api; api=async(p,o)=>p==="/api/blocks/programs"?{...(await real(p,o)),programs:[]}:real(p,o); await deleteProgram(); api=real; same((await api("/api/blocks/programs")).running,false,"delete stops"); $("#modalRoot").innerHTML="";'''


@case
def free_pins_in_the_pins_group():
    r'''await openText("Pi","when the button on pin 11 is pressed\n    beep"); const t=BK.ws.getToolbox(), it=t.getToolboxItems().find(x=>/Pins/.test(x.getName?.()||"")); t.setSelectedItem(it); await sleep(200); const fl=BK.ws.getFlyout().getWorkspace().getTopBlocks(false), ps=fl.find(b=>b.type==="pin_set"); same(ps.getFieldValue("P"),"7"); const n={}; for(const x of t.getToolboxItems().filter(x=>x.getName&&x.getName()!=="More blocks")){ t.setSelectedItem(x); await sleep(60); const k=BK.ws.getFlyout().getWorkspace().getTopBlocks(false).length; n[x.getName()]=k; must(k>0,"empty "+x.getName()); } t.clearSelection(); return JSON.stringify(n);'''


@case
def a_tip_is_applied_once():
    r'''setMode("practice"); await openText("Br","when the program starts\n    drive forward\n    stop driving"); await runProgram(); await until(()=>BK.running); same($("#bkCheck").textContent,"Running","no tips while running"); same($("#bkNotes").hidden,true); await until(()=>!BK.running); await until(()=>$("#bkLog .btn.sm"),2000,"hint in "+$("#bkLog").textContent+BK.ending); await sleep(200); const bs=[...document.querySelectorAll("#bkLog .btn.sm")]; const b=bs.at(-1); const lbl=b.textContent; b.click(); await sleep(300); const a=toWords(bkSave()); b.click(); await sleep(300); same(toWords(bkSave()),a,"second click ("+lbl+")");
await openText("Br2","when the program starts\n    drive forward\n    turn left 90 degrees"); await sleep(300); $("#bkCheck").click(); await sleep(50); const c=$("#bkNotes .btn.primary"); const w0=toWords(bkSave()); c.click(); const w1=toWords(bkSave()); must(w0!==w1,"first works"); c.click(); same(toWords(bkSave()),w1,"double click"); return a+w1;'''


@case
def an_old_hint_is_applied_once():
    r'''setMode("practice"); const q=toWords({blocks:{blocks:[newBlock("steer")]}}).trim(); await openText("St","when the program starts\n    "+q+"\n    stop driving"); await sleep(300); $("#bkCheck").click(); await sleep(50); const c=$("#bkNotes .btn.primary"); must(c,"note "+q); hideCheck(); await runProgram(); await until(()=>BK.running); await until(()=>!BK.running); await until(()=>$("#bkLog .btn.sm"),2000,"hint"); const b=[...document.querySelectorAll("#bkLog .btn.sm")].at(-1); const l=b.textContent; b.click(); await sleep(600); b.click(); await sleep(300); const w=toWords(bkSave()); same((w.match(/wait 1/g)||[]).length,1,l+w);'''


@case
def a_double_click_is_one_fix():
    r'''const q=toWords({blocks:{blocks:[newBlock("steer")]}}).trim(); await openText("St2","when the program starts\n    "+q+"\n    turn left 90 degrees"); await sleep(300); $("#bkCheck").click(); await sleep(50); const c=$("#bkNotes .btn.primary"); c.click(); await sleep(90); c.click(); const w=toWords(bkSave()); same((w.match(/wait 1/g)||[]).length,1,w);'''


@case
def unticked_means_no():
    r'''setMode("practice"); await openText("Mo","when the program starts\n    forever\n        show camera sees movement as \"m\"\n        wait 0.2 seconds"); blocksTab("live"); await sleep(300); const g=()=>[...document.querySelectorAll("#bkControls label.check")].find(x=>/moves/.test(x.textContent)); must(g(),"box "+typesNow()); await runProgram(); await until(()=>BK.running); const i=()=>$("input",g()); i().click(); await until(()=>BK.values.get("m")?.v===true,4000,"yes"); i().click(); await sleep(700); const s=new Set(); const t=Date.now(); while(Date.now()-t<9000){ s.add(BK.values.get("m")?.v); await sleep(50);} same([...s],[false]); same(i().checked,false); await stopProgram(); await until(()=>!BK.running); await sleep(900); await openProgram("Mo"); same(BK.meta.fakes,{motion:0});'''


@case
def bump_hint_is_told_once():
    r'''setMode("practice"); await openText("Hit","when the program starts\n    drive backward for 4 seconds at 100 %"); await runProgram(); await until(()=>BK.running); await until(()=>!BK.running,9000); await until(()=>/while doing this/.test($("#bkLog").textContent),2000,"told once: "+$("#bkLog").textContent); let shown=null; const o=showBlock; showBlock=(x)=>{shown=x;}; [...document.querySelectorAll("#bkLog .btn")].at(-1).click(); showBlock=o; must(BK.ws.getBlockById(shown),"button works"); await stopProgram(); await sleep(200); same($("#bkLog").textContent.match(/while doing this/g).length,1,"not twice: "+$("#bkLog").textContent); await openText("Calm","when the program starts\n    beep"); await stopProgram(); await sleep(200); must(!/while doing this/.test($("#bkLog").textContent),"not in B");'''


@case
def mission_brakes_on_the_robot():
    r'''await startMission("star"); await sleep(200); fakeRobot(); BK.inv.robot=defaultRobot("R",null); must(missionActive()); const w=LangProgram("when the program starts\n    drive forward"); must(/brake_before/.test(pythonOf(w,"robot")),"robot brakes"); must(!/brake_before/.test(pythonOf(w)),"mission not"); S.connected=false; BK.inv=null; leaveMission(); await sleep(200); must(/brake_before/.test(pythonOf(w)));'''


@case
def try_only_this_with_own_block():
    r'''setMode("practice"); await openText("Da","to dance do\n    say \"dancing\"\nwhen the program starts\n    dance"); must(typesNow().includes("call"),"call "+toWords(bkSave())); tryBlock(BK.ws.getAllBlocks(false).find(b=>b.type==="call")); await until(()=>/dancing/.test($("#bkLog").textContent),6000,"ran: "+$("#bkError").textContent); await until(()=>!BK.running); tryBlock(BK.ws.getAllBlocks(false).find(b=>b.type==="def")); await sleep(300); await until(()=>/dancing/.test($("#bkLog").textContent)); await until(()=>!BK.running);'''


@case
def motors_of_the_program_that_ran():
    r'''fakeRobot(); BK.mode="robot"; S.ui.seen={["wheels:b1"]:1}; await openText("Mot","when the program starts\n    my robot's motors: left pins 11 13 speed 33 , right pins 16 18 speed 35\n    drive forward 10 cm"); await openText("Lamp","when the program starts\n    say \"x\""); $("#toasts").innerHTML=""; await runProgram(); await until(()=>R.on); await openProgram("Mot"); await sleep(600); must(!/Remember these/.test($("#toasts").textContent),"never ran"); 
runProgram(); await sleep(200); if($("#modalRoot").children.length) throw new Error(modalText()); await until(()=>R.on); R.end(true); await until(()=>/Remember these/.test($("#toasts").textContent),2000,"asked for the one that ran"); S.connected=false; BK.inv=null; setMode("practice");'''
