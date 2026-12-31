/* The catalogue for gases, dust and climate: finding a sensor by its number or by words, and knowing it again when the robot has found it.   node tests/sensors_gas.test.js */
const assert = require("assert"), S = require("../static/sensors.js"), D = require("../static/blocks_defs.js"), L = require("../static/blocks_lang.js");
let bad = 0; const test = (name, fn) => { try { fn(); } catch (e) { bad++; console.log("FAIL", name, "\n   ", e.message.split("\n").slice(0, 12).join("\n    ")); } };
const first = (t) => S.sensorKey(S.findSensors(t)[0] || { how: "", kind: "" }), all = (t) => S.findSensors(t).map(S.sensorKey);

test("numbers", () => {
  for (const [no, key] of [["SEN0465", "i2c:gas_o2"], ["sen 0466", "i2c:gas_co"], ["SEN-0472", "i2c:gas_o3"], ["SEN0476", "i2c:gas_ph3"], ["SEN0322", "i2c:sen0322"], ["SEN0321", "i2c:sen0321"], ["SEN0460", "i2c:sen0460"], ["SEN0501", "i2c:sen0501"], ["SEN0248", "i2c:bme680"], ["BMP390", "i2c:bmp388"],
    ["SHT40", "i2c:sht4x"], ["HTU21D", "i2c:sht2x"], ["SEN0227", "i2c:sht2x"], ["HDC1080", "i2c:hdc1080"], ["LPS22HB", "i2c:lps22"], ["SGP41", "i2c:sgp40"], ["SEN0394", "i2c:sgp40"], ["SEN0177", "usb:pms"], ["PMS5003", "usb:pms"], ["MH-Z19B", "usb:mhz19"], ["SEN0220", "usb:mhz19"]]) assert.strictEqual(first(no), key, no);
  assert.deepStrictEqual(all("SEN0466"), ["i2c:gas_co", "usb:gas_usb"]);
});
test("words", () => {
  for (const [t, key] of [["carbon monoxide", "i2c:gas_co"], ["ozone sensor", "i2c:gas_o3"], ["rotten eggs", "i2c:gas_h2s"], ["barometer", "i2c:bmp388"]]) assert.strictEqual(first(t), key, t);
  for (const [t, key] of [["oxygen", "i2c:gas_o2"], ["co2", "usb:mhz19"], ["dust", "usb:pms"], ["dust", "i2c:sen0460"], ["air quality", "i2c:sgp40"], ["ammonia", "usb:gas_usb"], ["humidity", "i2c:sht4x"]]) assert(all(t).includes(key), t);
});
test("what the robot has found", () => {
  const ports = [{ path: "/dev/serial/by-id/usb-x:1", kind: "air", measures: "dust" }, { path: "/dev/b", kind: "air", measures: "co2" }, { path: "/dev/c", kind: "air", measures: "o3" }, { path: "/dev/d", kind: "tof" }, { path: "/dev/e", kind: "gps" }, { path: "/dev/f", kind: "values" }];
  assert.deepStrictEqual(ports.map((p) => S.sensorOf(`serial:${p.path}#x`, ports)?.kind), ["pms", "mhz19", "gas_usb", "tof", "gps", undefined]); assert.strictEqual(S.sensorOf("serial:/dev/b"), null);
  assert.strictEqual(S.sensorOf("i2c:1:0x74:gas_no2").no, "SEN0471"); assert.strictEqual(S.sensorOf("radar:ld2450:256000:/dev/x").kind, "ld2450");
});
test("every gas has its place in the lists and says what it is not for", () => {
  assert.deepStrictEqual(D.Q_GROUPS.find((g) => g[0] === "Gases")[1], D.GAS_Q);
  for (const q of [...D.GAS_Q, "voc_index"]) { const s = S.SENSORS.find((x) => x.q === q); assert(D.QUANTITIES.some((x) => x[1] === q) && s, q); if (q !== "voc_index") assert.match(s.tip, /protect people/); }
});
test("sentences", () => {
  for (const [t, py] of [["when carbon monoxide goes above 30\n    say \"open the window\"", 'sense("co")'], ["when CO goes above 30\n    beep", 'sense("co")'], ["when oxygen goes below 19.5\n    beep", 'sense("o2")'], ["every 5 seconds\n    say hydrogen sulphide", 'sense("h2s"'], ["when bad air index goes above 200\n    beep", 'sense("voc_index")'],
    ["every 5 seconds\n    say oxygen in water", 'sense("water_o2"'], ["when bad air goes above 500\n    beep", 'sense("tvoc")'], ["every 5 seconds\n    say the ozone", 'sense("o3"']]) { const r = L.program(t); assert.deepStrictEqual(r.errors, [], t); assert(D.toPython(r.program).includes(py), t + "\n" + D.toPython(r.program)); }
  for (const v of ["oxygen", "CO", "ammonia", "h2"]) { const r = L.program(`when the program starts\n    set ${v} to 1\n    say ${v}`, { vars: [v] }); assert.deepStrictEqual(r.errors, [], v); assert(!/sense\(/.test(D.toPython(r.program)), "a program's own name wins: " + v); }
});
console.log(bad ? `${bad} failed` : "all tests of the air sensors pass"); process.exit(bad ? 1 : 0);
