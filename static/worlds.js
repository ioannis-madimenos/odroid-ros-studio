"use strict";
/* ODROID Studio - the practice rooms. Data only.
   Units are cm and degrees; y points down, 0 degrees is to the right, turning left counts up.
   {v, id, name, w, h, start: [x, y, degrees], boxes: [[x, y, w, h]], balls: {colour: [x, y]}, zones: [{id, name, x, y, w, h, color}], fakes?: {quantity: value}}
   The living room is also the built-in room of blocks_runtime.py (LIVING); tests/test_runtime.py checks that both are the same. */

const WORLD_ORDER = ["living", "empty", "maze", "tables", "parking"];

const tableLegs = (x, y, w, h, leg = 6) => [[x, y, leg, leg], [x + w - leg, y, leg, leg], [x, y + h - leg, leg, leg], [x + w - leg, y + h - leg, leg, leg]];

const WORLDS = {
  living: {
    v: 1, id: "living", name: "Living room", w: 400, h: 300, start: [60, 135, 0],
    boxes: [[130, 45, 42, 38], [270, 150, 40, 70], [90, 200, 60, 35]],
    balls: { red: [345, 60], green: [40, 270], blue: [215, 205], yellow: [105, 30], orange: [245, 105], purple: [150, 190] },
    zones: [],
  },
  empty: {
    v: 1, id: "empty", name: "Empty floor", w: 400, h: 300, start: [200, 150, 0],
    boxes: [],
    balls: { red: [350, 60], green: [50, 60], blue: [350, 240], yellow: [50, 240], orange: [200, 40], purple: [200, 260] },
    zones: [],
  },
  maze: {
    v: 1, id: "maze", name: "Maze", w: 480, h: 360, start: [50, 310, 90],
    boxes: [[100, 120, 10, 240], [110, 120, 130, 10], [200, 220, 10, 140], [310, 0, 10, 240], [320, 230, 80, 10]],
    balls: { red: [440, 50], green: [155, 320], blue: [260, 50], yellow: [50, 50], orange: [265, 310], purple: [440, 320] },
    zones: [{ id: "goal", name: "Goal", x: 370, y: 20, w: 90, h: 80, color: "#3fb950" }],
  },
  tables: {
    v: 1, id: "tables", name: "Table legs", w: 420, h: 320, start: [45, 160, 0],
    boxes: [...tableLegs(90, 45, 110, 80), ...tableLegs(270, 40, 90, 90), ...tableLegs(100, 200, 90, 80), ...tableLegs(260, 195, 120, 85)],
    balls: { red: [315, 85], green: [145, 240], blue: [320, 238], yellow: [145, 85], orange: [390, 160], purple: [230, 285] },
    zones: [],
  },
  parking: {
    v: 1, id: "parking", name: "Parking", w: 440, h: 300, start: [50, 150, 0],
    boxes: [[70, 15, 45, 75], [150, 15, 45, 75], [310, 15, 45, 75], [70, 210, 45, 75], [230, 210, 45, 75], [310, 210, 45, 75]],
    balls: { red: [250, 40], blue: [172, 260], green: [405, 150], yellow: [30, 40], orange: [405, 260], purple: [30, 260] },
    zones: [{ id: "spot", name: "Free place", x: 215, y: 10, w: 75, h: 85, color: "#4c8dff" }, { id: "spot2", name: "Free place", x: 135, y: 205, w: 75, h: 85, color: "#4c8dff" }],
  },
};

if (typeof module !== "undefined") module.exports = { WORLDS, WORLD_ORDER };
