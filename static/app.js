/* ODROID ROS Studio - front end */
"use strict";

/* =====================================================================
   Small helpers
   ===================================================================== */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const b64 = (u8) => { let s = ""; for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000)); return btoa(s); };
const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const joinPath = (a, b) => a.replace(/\/+$/, "") + "/" + b;
const dirname = (p) => p.replace(/\/[^/]*$/, "") || "/";
const basename = (p) => p.split("/").pop();
const onWindows = /Windows/.test(navigator.userAgent);      // this computer; the robot runs Linux
const stripAnsi = (s) => s.replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, "").replace(/\x1b\][^\x07]*\x07/g, "").replace(/\r/g, "");
const fmtDur = (s) => { s = Math.max(0, Math.round(s)); if (s < 60) return s + "s"; if (s < 3600) return Math.floor(s / 60) + "m " + (s % 60) + "s"; const h = Math.floor(s / 3600); if (h < 48) return h + "h " + Math.floor((s % 3600) / 60) + "m"; return Math.floor(h / 24) + " days"; };
const ago = (t) => fmtDur(Date.now() / 1000 - t) + " ago";
const store = {
  get: (k, d) => { try { const v = localStorage.getItem("studio." + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set: (k, v) => { try { localStorage.setItem("studio." + k, JSON.stringify(v)); } catch (e) {} },
};

/* ---------- icons (stroke icons, 24px grid) ---------- */
const ICONS = {
  files: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>',
  file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>',
  fileCode: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="m10 13-2 2 2 2M14 17l2-2-2-2"/>',
  filePlus: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M12 12v6M9 15h6"/>',
  folder: '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
  folderOpen: '<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"/>',
  folderPlus: '<path d="M12 10v6M9 13h6"/><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
  package: '<path d="m7.5 4.27 9 5.15"/><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
  graph: '<circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="19" r="2.5"/><circle cx="19" cy="19" r="2.5"/><path d="M10.8 7.2 6.2 16.8M13.2 7.2l4.6 9.6M7.5 19h9"/>',
  search: '<circle cx="11" cy="11" r="7.5"/><path d="m21 21-4.3-4.3"/>',
  cpu: '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M15 2v2M15 20v2M2 15h2M2 9h2M20 15h2M20 9h2M9 2v2M9 20v2"/>',
  play: '<path d="M7 4.5v15a1 1 0 0 0 1.5.86l12.5-7.5a1 1 0 0 0 0-1.72L8.5 3.64A1 1 0 0 0 7 4.5Z" fill="currentColor"/>',
  stop: '<rect x="5" y="5" width="14" height="14" rx="2.5" fill="currentColor"/>',
  hammer: '<path d="m15 12-8.4 8.4a2.1 2.1 0 1 1-3-3L12 9"/><path d="M17.6 6.4 22 10.8l-2.8 2.8-1.6-1.6-1.4 1.4-4-4 1.4-1.4-1.6-1.6L14.8 3.6Z"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  terminal: '<path d="m4 17 6-6-6-6"/><path d="M12 19h8"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.64-6.36L21 8"/><path d="M21 3v5h-5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  chev: '<path d="m9 18 6-6-6-6"/>',
  chevdown: '<path d="m6 9 6 6 6-6"/>',
  trash: '<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5M12 3v12"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
  wifi: '<path d="M5 12.55a11 11 0 0 1 14.08 0M1.42 9a16 16 0 0 1 21.16 0M8.53 16.11a6 6 0 0 1 6.95 0"/><path d="M12 20h.01"/>',
  key: '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6M15.5 7.5l3 3L22 7l-3-3"/>',
  power: '<path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><path d="M12 2v10"/>',
  flask: '<path d="M9 3h6M10 3v6.5L4.5 19a1.5 1.5 0 0 0 1.3 2.2h12.4a1.5 1.5 0 0 0 1.3-2.2L14 9.5V3"/><path d="M7 15h10"/>',
  rocket: '<path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z"/><path d="m12 15-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2z"/><path d="M9 12H4s.55-3.03 2-4c1.62-1.08 5 0 5 0M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5"/>',
  plug: '<path d="M12 22v-5M9 8V2M15 8V2M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5M21 12H9"/>',
  save: '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><path d="M17 21v-8H7v8M7 3v5h8"/>',
  thermo: '<path d="M14 4v10.54a4 4 0 1 1-4 0V4a2 2 0 0 1 4 0Z"/>',
  memory: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10v4M10 10v4M14 10v4M18 10v4"/>',
  disk: '<path d="M22 12H2M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11Z"/><path d="M6 16h.01M10 16h.01"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  alert: '<circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/>',
  warn: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4M12 17h.01"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  checkCircle: '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
  edit: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
  topic: '<circle cx="12" cy="12" r="2"/><path d="M16.24 7.76a6 6 0 0 1 0 8.49m-8.48-.01a6 6 0 0 1 0-8.49m11.31-2.82a10 10 0 0 1 0 14.14m-14.14 0a10 10 0 0 1 0-14.14"/>',
  service: '<path d="m16 3 4 4-4 4M20 7H4M8 21l-4-4 4-4M4 17h16"/>',
  node: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3" fill="currentColor"/>',
  send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
  sparkle: '<path d="M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2z"/><path d="M19 3v4M21 5h-4"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
  maximize: '<path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3"/>',
  minimize: '<path d="M8 3v3a2 2 0 0 1-2 2H3M21 8h-3a2 2 0 0 1-2-2V3M3 16h3a2 2 0 0 1 2 2v3M16 21v-3a2 2 0 0 1 2-2h3"/>',
  collapse: '<path d="m7 20 5-5 5 5M7 4l5 5 5-5"/>',
  help: '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3M12 17h.01"/>',
  command: '<path d="M18 3a3 3 0 0 0-3 3v12a3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3H6a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3V6a3 3 0 0 0-3-3 3 3 0 0 0-3 3 3 3 0 0 0 3 3h12a3 3 0 0 0 3-3 3 3 0 0 0-3-3z"/>',
  board: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M6 8h.01M10 8h.01M6 16h12M14 8h4v4h-4z"/>',
  broom: '<path d="m13 11 9-9M14.6 12.6c.8.8.9 2.1.2 3L10 22l-8-8 6.4-4.8c.9-.7 2.2-.6 3 .2Z"/><path d="m6.8 10.4 6.8 6.8"/>',
  doctor: '<path d="M11 2v2M5 2v2M5 3H4a2 2 0 0 0-2 2v4a6 6 0 0 0 12 0V5a2 2 0 0 0-2-2h-1"/><path d="M8 15a6 6 0 0 0 12 0v-3"/><circle cx="20" cy="10" r="2"/>',
  params: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
  puzzle: '<path d="M9 4h6v3.2a1.8 1.8 0 1 0 3.4 1V8H21v6h-2.6a1.8 1.8 0 1 0 0 3H21v3.5H4V8h5V4Z"/>',
  usb: '<circle cx="12" cy="20" r="1.6"/><path d="M12 18.4V4M9.5 6.5 12 3l2.5 3.5M12 14l-4.5-2.2V9M12 12l4.5-2.2V7.6"/><rect x="15.5" y="5.6" width="2" height="2"/><circle cx="7.5" cy="8" r="1"/>',
  camera: '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/><circle cx="12" cy="13" r="3"/>',
  gamepad: '<rect x="2" y="6" width="20" height="12" rx="6"/><path d="M6 12h4M8 10v4M15 13h.01M18 11h.01"/>',
  compass: '<circle cx="12" cy="12" r="9"/><path d="m15.500 8.500-2 5-5 2 2-5Z"/>',
  magnet: '<path d="M5 4h4v8a3 3 0 0 0 6 0V4h4v8a7 7 0 0 1-14 0V4Z"/><path d="M5 8h4M15 8h4"/>',
  person: '<circle cx="12" cy="7.500" r="3.500"/><path d="M5 20a7 7 0 0 1 14 0"/>',
  drop: '<path d="M12 3s6 6.600 6 11a6 6 0 0 1-12 0c0-4.400 6-11 6-11Z"/>',
  wind: '<path d="M3 9h11a3 3 0 1 0-3-3M3 14h15a3 3 0 1 1-3 3M3 19h7"/>',
  cloud: '<path d="M7 18h10a4 4 0 0 0 .6-7.950A6 6 0 0 0 6.100 11.500 3.300 3.300 0 0 0 7 18Z"/>',
  radar: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1" fill="currentColor"/><path d="m12 12 6.4-6.4"/>',
  wrench: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
  school: '<path d="M22 10 12 5 2 10l10 5 10-5Z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/><path d="M22 10v6"/>',
  bulb: '<path d="M9 18h6M10 22h4"/><path d="M12 2a7 7 0 0 0-4 12.7c.6.5 1 1.3 1 2.3h6c0-1 .4-1.8 1-2.3A7 7 0 0 0 12 2Z"/>',
  lock: '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  home: '<path d="M3 11.2 12 3.6l9 7.6"/><path d="M5.5 9.5V19a1.5 1.5 0 0 0 1.5 1.5h10a1.5 1.5 0 0 0 1.5-1.5V9.5"/><path d="M10 20.500v-5.500h4v5.500"/>',
  blocks: '<rect x="3.5" y="4" width="13" height="6.6" rx="2"/><rect x="7.500" y="13.400" width="13" height="6.600" rx="2"/><path d="M7.500 10.600v2.800"/>',
  robot: '<rect x="4" y="8" width="16" height="11.5" rx="3.5"/><path d="M12 8V4.6"/><circle cx="12" cy="3.600" r="1"/><circle cx="9" cy="13.200" r="1.100" fill="currentColor"/><circle cx="15" cy="13.200" r="1.100" fill="currentColor"/><path d="M1.800 12.500v3M22.200 12.500v3"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.500a5.500 5.500 0 0 1 0 11H11"/>',
  redo: '<path d="m15 14 5-5-5-5"/><path d="M20 9H9.500a5.500 5.500 0 0 0 0 11H13"/>',
  flag: '<path d="M5 21V4M5 4.500c4.500-2.500 8 2 13.500 0v9.500c-5.500 2-9-2.500-13.500 0"/>',
  loop: '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
  move: '<path d="M12 3v18M3 12h18"/><path d="m9 6 3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/>',
  sound: '<path d="M11 5 6.500 9H3v6h3.500L11 19Z"/><path d="M15.500 8.500a5 5 0 0 1 0 7M18.500 5.500a9 9 0 0 1 0 13"/>',
  star: '<path d="m12 3 2.700 5.700 6.300.9-4.500 4.400 1 6.200L12 17.300 6.500 20.200l1-6.200L3 9.600l6.300-.9Z"/>',
  ruler: '<path d="M4 12h16M4 12l3.500-3.500M4 12l3.500 3.500M20 12l-3.500-3.500M20 12l-3.500 3.500"/><path d="M2 5v14M22 5v14"/>',
  minus: '<path d="M5 12h14"/>',
  screen: '<rect x="3" y="4" width="18" height="12.500" rx="2"/><path d="M8.500 20.500h7M12 16.500v4"/>',
  wheel: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/><path d="M12 3v6M12 15v6M3 12h6M15 12h6"/>',
  enter: '<path d="m9 10-5 5 5 5"/><path d="M20 4v7a4 4 0 0 1-4 4H4"/>',
  pin: '<path d="M4 9h16v6H4Z"/><path d="M8 9V4M12 9V4M16 9V4M8 15v5M12 15v5M16 15v5"/>',
  math: '<path d="M4 7h7M7.500 3.500v7M14 7h6M4.800 14.800l5.200 5.200M10 14.800 4.800 20M14 15.700h6M14 19.200h6"/>',
  box: '<path d="M3.500 8.500h17V18a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2Z"/><path d="M3.500 8.500 6 4h12l2.500 4.500M9.500 12.500h5"/>',
  keyb: '<rect x="2" y="6" width="20" height="12" rx="2.500"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7.500 14h9"/>',
};
function icon(name, extra = "") {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" ${extra}>${ICONS[name] || ICONS.file}</svg>`;
}
const spin = (words, cls = "") => `<span class="spinner ${cls}"></span><span>${esc(words)}</span>`;
function hydrateIcons(root = document) {
  $$("i[data-icon]", root).forEach((el) => { if (!el.firstChild) el.innerHTML = icon(el.dataset.icon); });
}
function ic(name, cls = "ic", style = "") { return `<span class="${cls}" ${style ? `style="${style}"` : ""}>${icon(name)}</span>`; }

const FILE_COLORS = { py: "#6ea8ff", cpp: "#b197fc", cc: "#b197fc", cxx: "#b197fc", c: "#b197fc", hpp: "#d0bfff", h: "#d0bfff", hh: "#d0bfff",
  xml: "#ff9f5a", launch: "#34d399", yaml: "#f783ac", yml: "#f783ac", json: "#fcc419", md: "#9aa5bd", txt: "#9aa5bd", sh: "#69db7c", bash: "#69db7c",
  cmake: "#22d3ee", msg: "#ffd43b", srv: "#ffd43b", action: "#ffd43b", urdf: "#ff8787", xacro: "#ff8787", cfg: "#9aa5bd", ini: "#9aa5bd", js: "#fcc419", html: "#ff8787", css: "#74c0fc" };
function fileIcon(name) {
  const lower = name.toLowerCase();
  if (/launch\.(py|xml|ya?ml)$/.test(lower) || /_launch\.py$/.test(lower)) return { icon: "rocket", color: FILE_COLORS.launch };
  if (lower === "cmakelists.txt" || lower.endsWith(".cmake")) return { icon: "fileCode", color: FILE_COLORS.cmake };
  if (lower === "package.xml") return { icon: "package", color: "#ff9f5a" };
  const ext = lower.includes(".") ? lower.split(".").pop() : "";
  const code = ["py", "cpp", "cc", "cxx", "c", "hpp", "h", "hh", "sh", "bash", "js", "html", "css", "xml", "urdf", "xacro"].includes(ext);
  return { icon: code ? "fileCode" : "file", color: FILE_COLORS[ext] || "#8a93a8" };
}
function fileIconHtml(name, cls = "ic") { const f = fileIcon(name); return ic(f.icon, cls, `color:${f.color}`); }

/* =====================================================================
   API & events
   ===================================================================== */
async function api(path, opts = {}) {
  const init = Object.assign({ headers: {} }, opts);
  if (opts.body && !(opts.body instanceof FormData) && typeof opts.body !== "string") {
    init.body = JSON.stringify(opts.body); init.headers["Content-Type"] = "application/json";
  }
  let res;
  try { res = await fetch(path, init); } catch (e) { throw new Error("The app's backend is not reachable. Is it still running?"); }
  let data = null;
  try { data = await res.json(); } catch (e) {}
  if (!res.ok) {
    const err = new Error((data && data.error) || res.statusText || "Request failed");
    err.data = data || {}; err.status = res.status; throw err;
  }
  return data;
}
const post = (p, body = {}) => api(p, { method: "POST", body });
const qs = (o) => new URLSearchParams(o).toString();
/** The same as code_hash() in blocks_api.py: is the program on the robot still the one in the editor? */
async function codeHash(text) { return [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)))].map((x) => x.toString(16).padStart(2, "0")).join(""); }

const S = {
  cfg: { boards: [], ui: {} }, connected: false, info: {}, board: null,
  jobs: new Map(), selJob: null, files: new Map(), active: null, selPath: null, root: null,
  expanded: new Set(), packages: null, pkgOpen: new Set(store.get("pkgOpen", [])), problemsByJob: new Map(),
  rosKind: "nodes", ros: {}, rosSel: null, stats: null, password: null, lastConnect: null,
  ui: { fontSize: 13, autoSave: true, wordWrap: false, minimap: false }, view: "files", panel: "terminal",
  fileIndex: null, scanHosts: new Map(), grepCase: false,
  hintsByJob: new Map(), changedPkgs: new Set(), exitWaiters: new Map(), guideOpen: false, link: null, retrying: false,
};
const GUIDE = "guide:";
const emit = (name, detail) => document.dispatchEvent(new CustomEvent("studio:" + name, { detail }));

let evWs = null;
const evHandlers = {};
function onEvent(type, fn) { (evHandlers[type] = evHandlers[type] || []).push(fn); }
function connectEvents() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/events`);
  evWs = ws;
  ws.onopen = () => emit("events");
  ws.onmessage = (e) => { let m; try { m = JSON.parse(e.data); } catch (_) { return; } (evHandlers[m.type] || []).forEach((fn) => fn(m)); };
  ws.onclose = () => { if (evWs === ws) setTimeout(connectEvents, 1200); };
}
const sendEv = (m) => { if (evWs && evWs.readyState === 1) evWs.send(JSON.stringify(m)); };

/* =====================================================================
   Toasts, menus, modals, quick pick
   ===================================================================== */
function toast(title, msg = "", opts = {}) {
  const type = opts.type || "info";
  const el = document.createElement("div");
  el.className = "toast " + type; if (type === "error") el.setAttribute("role", "alert");
  const ico = { info: "info", success: "checkCircle", error: "alert", warn: "warn" }[type];
  el.innerHTML = `${ic(ico, "ti")}<div class="tb"><b></b><div></div><div class="tacts"></div></div><button class="icon-btn tx" aria-label="Close">${icon("x")}</button>`;
  $(".tb b", el).textContent = title;
  $(".tb div", el).textContent = msg;
  if (!msg) $(".tb div", el).remove();
  const acts = $(".tacts", el);
  (opts.actions || []).forEach((a) => {
    const b = document.createElement("button");
    b.className = "btn sm"; b.textContent = a.label;
    b.onclick = () => { close(); S.userAsked = true; try { a.run(); } finally { S.userAsked = false; } }; acts.appendChild(b);
  });
  if (!acts.children.length) acts.remove();
  const close = () => { el.style.transition = "opacity .2s, transform .2s"; el.style.opacity = "0"; el.style.transform = "translateY(6px)"; setTimeout(() => el.remove(), 200); };
  $(".tx", el).onclick = close;
  $("#toasts").appendChild(el);
  const t = opts.timeout ?? (opts.actions ? 12000 : type === "error" ? 9000 : 4500);
  if (t) setTimeout(close, t);
  while ($("#toasts").children.length > 4) $("#toasts").firstChild.remove();
  return close;
}
const toastErr = (e, title = "Something went wrong") => toast(title, e.message || String(e), { type: "error" });

/* One menu for the whole app: #menu, rows .mi.
   items: {label, action, icon | pic (svg), sub (second line), kbd, act (blue word on the right), danger, disabled,
           on (true or false: a switch, the menu stays open), checked (tick), first (marked when it opens), keep (stays open after a click)}
          | {el: element} | {header} | "-" | anything false
   opts: {title, big, label (for screen readers), again (draws the menu anew: menuAgain())} */
const MENU = { btn: null, before: null, again: null, open: false };
function menuRow(it) {
  const b = document.createElement("button"), sw = typeof it.on === "boolean"; b.type = "button"; b.className = `mi${it.danger ? " danger" : ""}${it.sub ? " two" : ""}`; b.disabled = !!it.disabled;
  b.setAttribute("role", sw ? "menuitemcheckbox" : "checked" in it ? "menuitemradio" : "menuitem"); if (sw || "checked" in it) b.setAttribute("aria-checked", String(!!(sw ? it.on : it.checked))); if (it.title) b.title = it.title;
  const words = esc(String(it.label).replace(/\s*…$/, ""));
  b.innerHTML = `${it.pic || ic(it.icon || "chev")}<span class="grow">${it.sub ? `<b>${words}</b><small>${esc(it.sub)}</small>` : words}</span>${it.act ? `<span class="act">${esc(it.act)}</span>` : ""}${it.kbd ? `<kbd>${esc(it.kbd)}</kbd>` : ""}${sw ? '<span class="sw"></span>' : it.checked ? ic("check", "ic end") : ""}`;
  b.onclick = async (e) => {
    e.stopPropagation();
    if (sw) { const want = b.getAttribute("aria-checked") !== "true"; b.setAttribute("aria-checked", String(want)); let r = false; try { r = await it.action(want); } catch (x) { toastErr(x); } if (typeof r === "boolean") b.setAttribute("aria-checked", String(r)); return; }
    if (!it.keep) hideMenu(true); it.action(e);
  };
  return b;
}
function showMenu(x, y, items, { title = "", big = false, label = "", again = null, btn = null, byKey = false } = {}) {
  const m = $("#menu"), anew = MENU.open && MENU.btn === btn && btn; if (!anew) { hideMenu(); MENU.before = document.activeElement; }
  m.innerHTML = ""; m.className = "menu" + (big ? " big" : ""); m.tabIndex = -1; m.setAttribute("aria-label", label || title || btn?.getAttribute("aria-label") || "Menu");
  if (title) m.insertAdjacentHTML("beforeend", `<div class="mh">${esc(title)}</div>`);
  const list = []; for (const it of items) if (it && (it !== "-" || (list.length && list[list.length - 1] !== "-"))) list.push(it); if (list[list.length - 1] === "-") list.pop();      // no line at the ends, no double line
  for (const it of list) {
    if (it === "-") m.insertAdjacentHTML("beforeend", '<div class="sep" role="separator"></div>');
    else if (it.header) m.insertAdjacentHTML("beforeend", `<div class="mh">${esc(it.header)}</div>`);
    else m.append(it.el || menuRow(it));
  }
  Object.assign(MENU, { btn, again, open: true }); m.hidden = false; if (btn) { btn.setAttribute("aria-expanded", "true"); btn.classList.add("on"); }
  const r = m.getBoundingClientRect(), at = btn?.getBoundingClientRect();
  if (at) { x = at.left + at.width / 2 > innerWidth / 2 ? at.right - r.width : at.left; y = at.bottom + 6 + r.height > innerHeight - 8 && at.top > r.height + 14 ? at.top - 6 - r.height : at.bottom + 6; }
  m.style.left = Math.max(8, Math.min(x, innerWidth - r.width - 8)) + "px"; m.style.top = Math.max(8, Math.min(y, innerHeight - r.height - 8)) + "px";
  const first = list.findIndex((it) => it.first), rows = menuRows(), input = $("input", m);
  (input || (first >= 0 ? rows[list.slice(0, first).filter((it) => it !== "-" && !it.header && !it.disabled).length] : byKey ? rows[0] : m) || m).focus({ preventScroll: true });
}
const menuRows = () => $$(".mi:not(:disabled)", $("#menu"));
/** back: the focus returns to where it was before the menu. */
function hideMenu(back = false) {
  if (!MENU.open) return; const { btn, before } = MENU, had = $("#menu").contains(document.activeElement); Object.assign(MENU, { btn: null, before: null, again: null, open: false });
  $("#menu").hidden = true; if (btn) { btn.setAttribute("aria-expanded", "false"); btn.classList.remove("on"); }
  if (back === true && had) (btn?.isConnected ? btn : before?.isConnected ? before : null)?.focus({ preventScroll: true });
}
/** Opens a menu under its button; a second click closes it. */
function menuFor(btn, items, opts = {}) {
  if (MENU.open && MENU.btn === btn && !opts.anew) return hideMenu(true);
  btn.setAttribute("aria-haspopup", "menu"); showMenu(0, 0, items, { ...opts, btn, byKey: opts.byKey ?? (window.event?.type === "click" && window.event.detail === 0) });
}
const menuAgain = () => { if (MENU.open && MENU.again) redraw($("#menu"), MENU.again); };      // a typed password stays
/** Keys of the open menu, called by the key handler in shell.js. Returns true when the key was for the menu. */
function menuKey(e) {
  if (!MENU.open || e.ctrlKey || e.metaKey || e.altKey) return false;
  const rows = menuRows(), i = rows.indexOf(document.activeElement), typing = e.target.tagName === "INPUT", n = rows.length;
  if (e.key === "Tab" && e.target.closest(".ask")) { const all = $$("input, button", e.target.closest(".ask")); if (all[all.indexOf(e.target) + (e.shiftKey ? -1 : 1)]) return false; }      // from the password to its buttons
  if (e.key === "Escape" || e.key === "Tab") { hideMenu(true); return true; }
  if (!$("#menu").contains(document.activeElement) || !n) return false;
  const to = { ArrowDown: (i + 1) % n, ArrowUp: (i < 0 ? n : i + n) - 1, Home: 0, End: n - 1 }[e.key];
  if (to !== undefined && !(typing && ["Home", "End"].includes(e.key))) { rows[to % n].focus(); return true; }
  if (typing || e.key.length !== 1 || e.key === " ") return false;
  const hit = [...rows.slice(i + 1), ...rows.slice(0, i + 1)].find((b) => $(".grow", b).textContent.trim().toLowerCase().startsWith(e.key.toLowerCase())); hit?.focus(); return !!hit;
}
window.addEventListener("mousedown", (e) => { if (!e.target.closest("#menu") && !MENU.btn?.contains(e.target)) hideMenu(); });
window.addEventListener("blur", () => hideMenu());

let modalNo = 0;
/** Generic modal. Resolves with the clicked action's value (or null when dismissed). */
function modal({ icon: iconName = "info", iconClass = "", title, subtitle = "", body = "", wide = false, actions = [{ label: "OK", primary: true, value: true }], onOpen, dismissable = true }) {
  return new Promise((resolve) => {
    const back = document.createElement("div"), before = document.activeElement, id = "dlg" + ++modalNo;
    back.className = "modal-back";
    back.innerHTML = `<div class="modal ${wide ? "wide" : ""} ${wide === "more" ? "more" : ""}" role="dialog" aria-modal="true" aria-labelledby="${id}"><div class="modal-head"><div class="mico ${iconClass}">${icon(iconName)}</div><div><h3></h3>${subtitle ? "<p></p>" : ""}</div></div>
      <div class="modal-body"></div><div class="modal-foot"></div></div>`;
    $("h3", back).textContent = title; $("h3", back).id = id;
    if (subtitle) $("p", back).textContent = subtitle;
    const bodyEl = $(".modal-body", back);
    if (typeof body === "string") bodyEl.innerHTML = body; else if (body) bodyEl.appendChild(body);
    if (!bodyEl.innerHTML.trim()) bodyEl.style.display = "none";
    const foot = $(".modal-foot", back);
    let done = false;
    const finish = (v) => {
      if (done) return; done = true; const had = back.contains(document.activeElement) || document.activeElement === document.body; back.remove(); document.removeEventListener("keydown", onKey, true);
      if (had && before?.isConnected) before.focus({ preventScroll: true }); resolve(v);
    };
    const ctl = { close: finish, el: back, body: bodyEl, buttons: [], setError(msg) { let e = $(".err", bodyEl); if (!e) { e = document.createElement("div"); e.className = "err"; bodyEl.appendChild(e); } e.textContent = msg || ""; bodyEl.style.display = ""; } };
    actions.forEach((a) => {
      const b = document.createElement("button");
      b.className = "btn" + (a.primary && !a.danger ? " primary" : "") + (a.danger ? " danger" : "") + (a.left ? " left" : "") + (a.ghost ? " ghost" : "");
      b.innerHTML = (a.icon ? `<i>${icon(a.icon)}</i>` : "") + `<span>${esc(a.label)}</span>`;
      b.onclick = async () => {
        if (a.run) {
          const label = $("span", b).textContent; b.disabled = true; $("span", b).textContent = a.busy || "Working…"; ctl.setError("");
          try { const v = await a.run(ctl); if (v !== undefined) finish(v); }
          catch (e) { ctl.setError(e.message || String(e)); }
          finally { b.disabled = false; $("span", b).textContent = label; }
        } else finish(a.value ?? null);
      };
      a.el = b; ctl.buttons.push(b); foot.appendChild(b);
    });
    const onKey = (e) => {
      if (!back.isConnected) return document.removeEventListener("keydown", onKey, true);
      if (back !== $("#modalRoot").lastElementChild) return;      // only the dialog on top listens
      if (e.key === "Tab") {      // stays inside the dialog
        const all = $$("button, input, select, textarea, summary, a[href], [tabindex]", back).filter((x) => !x.disabled && x.tabIndex >= 0 && x.getClientRects().length), i = all.indexOf(document.activeElement);
        if (all.length && (i < 0 || i === (e.shiftKey ? 0 : all.length - 1))) { e.preventDefault(); all[e.shiftKey ? all.length - 1 : 0].focus(); }
      }
      if (e.key === "Escape" && dismissable) { e.preventDefault(); e.stopPropagation(); finish(null); }
      if (e.key === "Enter" && !e.shiftKey && e.target.tagName !== "TEXTAREA" && back.contains(e.target) && !["BUTTON", "SUMMARY"].includes(e.target.tagName)) {
        const p = actions.find((a) => a.primary); if (p) { e.preventDefault(); p.el.click(); }
      }
    };
    document.addEventListener("keydown", onKey, true);
    back.addEventListener("mousedown", (e) => { if (e.target === back && dismissable) finish(null); });
    $("#modalRoot").appendChild(back);
    if (onOpen) onOpen(ctl);
    const first = $("input:not([type=checkbox]):not([readonly]), select, textarea", bodyEl);
    setTimeout(() => (first || actions.find((a) => a.primary)?.el)?.focus(), 30);
  });
}
function confirmModal(title, message, { okLabel = "OK", danger = false, iconName } = {}) {
  return modal({ icon: iconName || (danger ? "warn" : "info"), iconClass: danger ? "danger" : "", title, body: `<p>${esc(message)}</p>`,
    actions: [{ label: "Cancel", value: false }, { label: okLabel, primary: !danger, danger, value: true }] });
}
/** Form modal: fields -> values. onSubmit may throw to show an error. */
function formModal({ title, subtitle, icon: iconName = "edit", fields, submitLabel = "OK", submitIcon, onSubmit, wide, extra }) {
  const form = document.createElement("div");
  for (const f of fields) {
    if (f.type === "html") { const d = document.createElement("div"); d.innerHTML = f.html; form.appendChild(d); continue; }
    const wrap = document.createElement(f.type === "checkbox" ? "label" : "label");
    if (f.type === "checkbox") {
      wrap.className = "check"; wrap.innerHTML = `<input type="checkbox" name="${f.key}" ${f.value ? "checked" : ""}><span></span>`;
      $("span", wrap).textContent = f.label; form.appendChild(wrap); continue;
    }
    wrap.className = "fld";
    wrap.innerHTML = `<span></span>`;
    $("span", wrap).innerHTML = esc(f.label) + (f.optional ? " <em>(optional)</em>" : "");
    let input;
    if (f.type === "select") {
      input = document.createElement("select");
      for (const o of f.options) { const op = document.createElement("option"); const [v, l] = Array.isArray(o) ? o : [o, o]; op.value = v; op.textContent = l; input.appendChild(op); }
    } else if (f.type === "textarea") { input = document.createElement("textarea"); input.spellcheck = false; if (f.rows) input.rows = f.rows; }
    else {
      input = document.createElement("input"); input.type = f.type || "text"; input.autocomplete = "off"; input.spellcheck = false;
      if (f.list) { const id = "dl" + Math.random().toString(36).slice(2); const dl = document.createElement("datalist"); dl.id = id; f.list.forEach((x) => { const o = document.createElement("option"); o.value = x; dl.appendChild(o); }); wrap.appendChild(dl); input.setAttribute("list", id); }
    }
    input.name = f.key;
    if (f.placeholder) input.placeholder = f.placeholder;
    if (f.value != null) input.value = f.value;
    if (f.readonly) input.readOnly = true;
    if (f.mono) input.style.fontFamily = "var(--mono)";
    wrap.appendChild(input);
    if (f.hint) { const h = document.createElement("div"); h.className = "hint"; h.innerHTML = f.hint; wrap.appendChild(h); }
    form.appendChild(wrap);
  }
  const values = () => { const v = {}; $$("[name]", form).forEach((el) => { v[el.name] = el.type === "checkbox" ? el.checked : el.value.trim(); }); return v; };
  return modal({ icon: iconName, title, subtitle, body: form, wide, onOpen: (ctl) => extra && extra(form, ctl),
    actions: [{ label: "Cancel", value: null }, { label: submitLabel, icon: submitIcon, primary: true, run: async (ctl) => { const v = values(); await onSubmit(v, ctl, form); return v; } }] });
}

/* fuzzy matcher used by the palette */
function fuzzy(q, s) {
  if (!q) return { score: 0, idx: [] };
  const ql = q.toLowerCase(), sl = s.toLowerCase();
  const direct = sl.indexOf(ql);
  if (direct !== -1) {
    const idx = []; for (let i = 0; i < ql.length; i++) idx.push(direct + i);
    const wordStart = direct === 0 || /[\s/_.\-›]/.test(s[direct - 1]);
    return { score: 1000 - direct - s.length * 0.5 + (wordStart ? 300 : 0), idx };
  }
  let qi = 0, score = 0, last = -2; const idx = [];
  for (let i = 0; i < sl.length && qi < ql.length; i++) {
    if (sl[i] === ql[qi]) {
      idx.push(i); score += (i === last + 1 ? 12 : 1) + (i === 0 || /[\s/_.\-›]/.test(s[i - 1]) ? 10 : 0); last = i; qi++;
    }
  }
  return qi === ql.length ? { score: score - s.length * 0.2, idx } : null;
}
function highlight(s, idx) {
  if (!idx || !idx.length) return esc(s);
  const set = new Set(idx); let out = "";
  for (let i = 0; i < s.length; i++) out += set.has(i) ? `<mark>${esc(s[i])}</mark>` : esc(s[i]);
  return out;
}

/** Quick pick: a list to choose from with a search field. getItems(query) -> [{label, detail, icon, iconColor, tile (html instead of the icon), el (a picture above the rows, not a choice), group, act, kbd, run({shift, ctrl})}] */
function quickPick({ placeholder, getItems, initial = "", foot = "", empty = "Nothing found", label = "Search" }) {
  const back = document.createElement("div"), before = document.activeElement;
  back.className = "modal-back qp-back";
  back.innerHTML = `<div class="qp" role="dialog" aria-modal="true" aria-label="${esc(label)}"><label class="qp-in">${ic("search")}<input role="combobox" aria-expanded="true" aria-controls="qpList" autocomplete="off" spellcheck="false"><kbd>Esc</kbd></label><div class="qp-list" id="qpList" role="listbox"></div>${foot ? `<div class="qp-foot">${foot}</div>` : ""}</div>`;
  const input = $("input", back), list = $(".qp-list", back);
  input.placeholder = placeholder; input.setAttribute("aria-label", placeholder); input.value = initial;
  let items = [], sel = 0, token = 0;
  const close = (stay) => { back.remove(); if (!stay && before?.isConnected) before.focus({ preventScroll: true }); };
  const mark = () => { $$(".qp-item", list).forEach((x) => { const on = +x.dataset.i === sel; x.classList.toggle("on", on); x.setAttribute("aria-selected", String(on)); if (on) x.scrollIntoView({ block: "nearest" }); }); input.setAttribute("aria-activedescendant", items[sel] ? "qp" + sel : ""); };
  const render = () => {
    list.innerHTML = items.length ? "" : `<div class="qp-empty">${esc(empty)}</div>`; let group = null;
    items.forEach((it, i) => {
      if (it.group && it.group !== group) { group = it.group; const g = document.createElement("div"); g.className = "qp-group"; g.textContent = group; list.appendChild(g); }
      if (it.el) return list.appendChild(it.el);
      const d = document.createElement("div"); d.className = "mi qp-item"; d.id = "qp" + i; d.dataset.i = i; d.setAttribute("role", "option");
      d.innerHTML = `${it.tile || ic(it.icon || "file", "ic", it.iconColor ? `color:${it.iconColor}` : "")}<div class="t"><b>${highlight(it.label, it._idx)}</b>${it.detail ? `<span>${esc(it.detail)}</span>` : ""}</div>${it.act ? `<small>${esc(it.act)}</small>` : ""}${it.kbd ? `<kbd>${esc(it.kbd)}</kbd>` : ""}${ic("enter", "ic go")}`;
      d.onmousemove = () => { if (sel !== i) { sel = i; mark(); } };
      d.onclick = (e) => pick(i, e);
      list.appendChild(d);
    });
    mark();
  };
  const move = (by) => { let i = sel + by; while (items[i]?.el) i += by; if (items[i]) { sel = i; mark(); } };
  const update = async () => {
    const my = ++token, res = await getItems(input.value);
    if (my !== token) return;
    items = res; sel = items.findIndex((x) => !x.el); if (items[sel]?.guess) sel = -1; render();      // guess: only a guess, so Enter does not take it at once
  };
  const pick = (i, e) => { const it = items[i]; if (!it || it.el) return; close(); it.run({ shift: e && e.shiftKey, ctrl: e && (e.ctrlKey || e.metaKey) }); };
  input.addEventListener("input", update);
  back.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
    else if (e.key === "Enter") { e.preventDefault(); if (sel < 0) move(1); else pick(sel, e); }
    else if (e.key === "Tab") { e.preventDefault(); input.focus(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
  });
  back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
  $("#modalRoot").appendChild(back);
  input.focus();
  update();
  return { close, input, refresh: update };
}
function rankItems(all, q, key = (x) => x.label) {
  if (!q) return all;
  const out = [];
  for (const it of all) { const m = fuzzy(q, key(it)); if (m) out.push(Object.assign({}, it, { _score: m.score, _idx: key === undefined || key(it) === it.label ? m.idx : [] })); }
  return out.sort((a, b) => b._score - a._score);
}

/* =====================================================================
   Robots: the saved ones, and the connection
   ===================================================================== */
async function editBoard(b) {
  const v = await formModal({
    title: "Change address or user", icon: "edit", submitLabel: "Save",
    fields: [
      { key: "name", label: "What is it called?", value: b.name },
      { type: "html", html: '<div class="grid2" id="eb2"></div>' },
      { key: "user", label: "User name on the robot", value: b.user },
      { key: "ws", label: "Workspace folder on the robot", value: b.ws, mono: true },
    ],
    extra: (form) => {
      const g = $("#eb2", form);
      g.innerHTML = `<label class="fld"><span>Name or address</span><input name="host"></label><label class="fld"><span>SSH port</span><input name="port"></label>`;
      $("[name=host]", g).value = b.host; $("[name=port]", g).value = b.port;
    },
    onSubmit: async (vals) => { await post("/api/boards", Object.assign({}, b, vals)); },
  });
  if (v) { await loadConfig(); if (S.board?.id === b.id) S.board = S.cfg.boards.find((x) => x.id === b.id) || S.board; updateChip(); }
}

async function loadConfig() {
  S.cfg = await api("/api/config");
  Object.assign(S.ui, S.cfg.ui || {}); applyLook();
}

let linking = 0, linked = 0;      // attempts under way; how often one has succeeded
/** Connect, handling host-key trust and password prompts. Returns "ok", "need_password", or "cancelled" when wanted() is no longer true. */
async function connectFlow(params, password, { trust = false, quiet = false, wanted = () => true } = {}) {
  const body = Object.assign({}, params, { password: password || null, trust }), before = linked;
  try {
    let r; linking++; try { r = await post("/api/connect", body); } finally { linking--; }
    if (!wanted()) {      // the user has changed their mind. A newer attempt replaces this connection by itself
      if (linking || (linked !== before && S.connected)) return "cancelled";      // or another attempt has succeeded meanwhile: that one is wanted
      S.userDisconnect = true; setTimeout(() => { S.userDisconnect = false; }, 1500); S.connected = false; S.board = null;
      await post("/api/disconnect").catch(() => {}); return "cancelled";
    }
    S.password = password || null; S.lastConnect = params; linked++;
    await onConnected(r, !!password);
    return "ok";
  } catch (e) {
    const d = e.data || {};
    if (quiet && (d.need_trust || d.host_key_changed)) throw e;
    if (d.need_trust) {
      const ok = await modal({
        icon: "lock", title: "Is this your own robot, on your own network?", subtitle: "The first time with this robot",
        body: `<p>If yes, connect. The app remembers this robot and warns you if another device ever pretends to be it.</p>
               <details><summary class="muted small" style="cursor:pointer">Details</summary><div class="fp">${esc(d.algorithm)}<br>${esc(d.fingerprint)}</div>
               <p class="muted small">This is the robot's fingerprint. To compare it, run this on the robot: <code>ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub</code></p></details>`,
        actions: [{ label: "Cancel", value: false }, { label: "Yes, connect", icon: "check", primary: true, value: true }],
      });
      if (!ok) throw new Error("Connection cancelled.");
      return connectFlow(params, password, { trust: true, wanted });
    }
    if (d.host_key_changed) {
      const host = params.host || (S.cfg.boards.find((b) => b.id === params.id) || {}).host;
      const port = params.port || (S.cfg.boards.find((b) => b.id === params.id) || {}).port || 22;
      const ok = await modal({
        icon: "warn", iconClass: "danger", title: "The robot's identity changed", body: `<p>${esc(e.message)}</p><p class="muted">If you just installed its system again, choose <b>Forget old identity</b> and then confirm the new one.</p>`,
        actions: [{ label: "Cancel", value: false }, { label: "Forget old identity", danger: true, value: true }],
      });
      if (!ok) throw new Error("Connection cancelled.");
      await post("/api/forget_host", { host, port });
      return connectFlow(params, password, { wanted });
    }
    if (d.need_password && !password) return "need_password";
    throw e;
  }
}

async function onConnected(status, usedPassword) {
  S.userDisconnect = false;      // from now on a lost connection is a lost one
  applyStatus(status);
  await loadConfig();
  enterIDE();
  if (usedPassword && !S.info.key_auth) {
    setTimeout(() => toast("Skip the password next time?", "Set up passwordless (SSH key) login with one click.", {
      actions: [{ label: "Set it up", run: setupKey }, { label: "Not now", run: () => {} }], timeout: 15000,
    }), 1500);
  }
}

/* =====================================================================
   IDE: enter/leave, status
   ===================================================================== */
let statsTimer = null, ideInit = false;
function applyStatus(st) {
  S.connected = st.connected;
  if (st.connected) { S.info = st.info || {}; S.board = st.board; }
  for (const j of st.jobs || []) S.jobs.set(j.id, Object.assign(S.jobs.get(j.id) || {}, j));
}

/** Everything that follows a new connection. It does not change the screen. */
function enterIDE() {
  if (!ideInit) { initIDE(); ideInit = true; }
  $("#banner").hidden = true; keepForeign();
  S.root = null; S.expanded = new Set(store.get("expanded:" + (S.board?.id || ""), []));
  S.packages = null; S.fileIndex = null; S.ros = {}; autoNo++; S.auto = "";
  updateChip();
  applyEditorPrefs();
  loadTree();
  loadPackages();
  renderWelcome();
  renderJobs();
  if (!terms.length) newTerminal(); else terms.forEach((t) => t.reconnect());
  clearInterval(statsTimer); S.stats = null; pollStats(); statsTimer = setInterval(pollStats, 5000);
  setTimeout(fitAll, 60);
  stopAutoReconnect();
  emit("connected", S.board); updateStop(); drawTools();
}

/** closed: another window has disconnected, so nobody tries again. */
function leaveIDE(lost, closed = false) {
  clearInterval(statsTimer);
  if (lost) {
    const b = $("#banner"); b.className = ""; b.hidden = false;
    b.innerHTML = `${ic("alert")}<span id="bnText"><b>${closed ? `${esc(robotLabel())} was disconnected in another window.</b>` : `The connection to ${esc(S.board?.name || lost.host || "the robot")} was lost.</b> It may have restarted or left the network.`} Your open files are kept.</span><span class="spacer"></span>
      <button class="btn sm primary" id="bnRe">Reconnect</button><button class="btn sm" id="bnHome">${closed ? "Close them" : "Stop trying"}</button>`;
    $("#bnRe").onclick = reconnect; $("#bnHome").onclick = () => disconnect();
    if (closed) stopAutoReconnect(); updateChip(); updateStatusBar();
    if (!closed) autoReconnect();
  }
}

/* The robot restarted or dropped off the network: keep trying for a few minutes. S.retrying: it is being tried right now. */
let autoTimer = null;
function stopAutoReconnect() { clearTimeout(autoTimer); autoTimer = null; S.retrying = false; }
function autoReconnect(attempt = 0) {
  stopAutoReconnect();
  const params = S.lastConnect || (S.board ? { id: S.board.id } : null);
  if (!params || attempt > 36) return linkChanged();
  S.retrying = true; if (!attempt) linkChanged();
  const label = $("#bnText");
  if (label && attempt) label.innerHTML = `<b>Reconnecting</b> (try ${attempt}). Waiting for the robot to come back.`;
  autoTimer = setTimeout(async () => {
    if (S.connected || S.userDisconnect) return;
    try {
      const r = await connectFlow(params, S.password, { quiet: true, wanted: () => S.retrying });
      if (r === "need_password") { S.retrying = false; linkChanged(); }      // the Connect buttons take over
    } catch (e) { if (S.retrying) autoReconnect(attempt + 1); }
  }, attempt ? 5000 : 3000);
}

async function reconnect() {
  clearTimeout(autoTimer);      // one attempt is enough; the next one of the app comes when this one fails
  if (!S.lastConnect && S.board) S.lastConnect = { id: S.board.id };
  const btn = $("#bnRe"); if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>Reconnecting…'; }
  try {
    const params = S.lastConnect || { id: S.cfg.last };
    let r = await connectFlow(params, S.password);
    if (r === "need_password") {
      const v = await formModal({ title: "Password needed", icon: "lock", fields: [{ key: "password", label: "Password", type: "password" }], submitLabel: "Connect",
        onSubmit: async (vals) => { const r2 = await connectFlow(params, vals.password); if (r2 !== "ok") throw new Error("Wrong password"); } });
      if (!v) throw new Error("Cancelled");
    }
  } catch (e) { toastErr(e, "Could not reconnect"); if (btn) { btn.disabled = false; btn.textContent = "Reconnect"; } if (S.retrying && !S.connected) autoReconnect(1); }
}

/** Nothing of the robot stays in this window. to: the id of the robot that comes next; what is open of that one stays. */
function letGo(to) {
  clearInterval(statsTimer); stopAutoReconnect(); closeAllTabs(true, to); terms.slice().forEach((t) => t.dispose());
  S.jobs.clear(); S.problemsByJob.clear(); renderJobs(); renderProblems(); $("#banner").hidden = true;
  S.connected = false; S.board = null; S.password = null;
}
/** Resolves with true when the robot is let go. The screen stays, only Tools has nothing to show then. */
async function disconnect(force, to) {
  const dirty = [...S.files.values()].filter((f) => f.dirty && !(to && f.board === to)).length;
  const running = [...S.jobs.values()].filter((j) => j.status === "running").length;
  if (!force && (dirty || running)) {
    const msg = [dirty && `${dirty} file(s) have unsaved changes (they will be lost)`, running && `${running} job(s) will be stopped`].filter(Boolean).join(". ") + ".";
    if (!(await confirmModal(`Disconnect ${S.board?.name || "the robot"}?`, msg, { okLabel: "Disconnect", danger: true }))) return false;
  }
  S.userDisconnect = true; stopAutoReconnect(); await leaveBlocks();
  try { await post("/api/disconnect"); } catch (e) {}
  setTimeout(() => { S.userDisconnect = false; }, 1500);
  letGo(to); await loadConfig(); if (screenNow() === "tools") showScreen("home"); linkChanged(); return true;
}

onEvent("status", (m) => {
  const was = S.connected;
  applyStatus(m);
  if ((was || S.retrying) && !m.connected && !S.userDisconnect) {
    for (const j of S.jobs.values()) if (j.status === "running") j.status = "exited";
    renderJobs(); if (m.lost) leaveIDE(m.lost); else if ([...S.files.values()].some((f) => f.dirty)) leaveIDE(S.info, true); else letGo();      // without "lost" somebody has disconnected in another window
  }
  if (S.booted && m.connected && !was && !linking && !S.userDisconnect && S.link?.state !== "busy") enterIDE();      // the page was loaded again while it connected
  linkChanged();
});

/** The name or state of the robot has changed: every place that shows it. */
function updateChip() { updateStatusBar(); linkChanged(); }
function rosDistro() { const m = (S.board?.ros_setup || "").match(/\/opt\/ros\/([^/]+)\//); return m ? m[1] : ""; }

/* =====================================================================
   Layout: tabs, sidebar, panel, sashes
   ===================================================================== */
function showView(name, toggle = false) {
  if (screenNow() !== "tools") { if (name === "hardware") return showScreen("robot"); showScreen("tools"); }
  const ws = $("#workbench");
  if (toggle && S.view === name && !ws.classList.contains("noside")) { ws.classList.add("noside"); $$("#activity [data-view]").forEach((b) => b.classList.remove("on")); setTimeout(fitAll, 20); return; }
  ws.classList.remove("noside");
  S.view = name;
  $$("#activity [data-view]").forEach((b) => b.classList.toggle("on", b.dataset.view === name));
  $$("#sidebar .view").forEach((v) => v.hidden = v.dataset.view !== name);
  if (name === "packages" && !S.packages) loadPackages();
  if (name === "ros" && !S.ros[S.rosKind]) loadRos();
  if (name === "board") renderBoardView();
  if (name === "hardware" && typeof renderHardware === "function") { renderHardware(); if (!S.hw) scanHardware(); }
  if (name === "search") setTimeout(() => $("#grepInput").focus(), 20);
  setTimeout(fitAll, 20);
}
function showPanel(name) {
  if (S.userAsked && screenNow() !== "tools") showScreen("tools");
  const c = $("#center"); c.classList.remove("nopanel");
  S.panel = name;
  $$(".panel-tabs > button").forEach((b) => b.classList.toggle("on", b.dataset.panel === name));
  $$(".pview").forEach((v) => v.hidden = v.dataset.panel !== name);
  $$(".panel-tools").forEach((t) => t.hidden = t.dataset.for !== name);
  setTimeout(fitAll, 20);
}
function togglePanel() {
  const c = $("#center");
  c.classList.toggle("nopanel");
  if (!c.classList.contains("nopanel")) { showPanel(S.panel); const t = activeTerm(); if (S.panel === "terminal" && t) t.term.focus(); }
  setTimeout(fitAll, 20);
}
function initSashes() {
  const side = store.get("sideW", 290), panel = store.get("panelH", 300);
  document.documentElement.style.setProperty("--side-w", side + "px");
  document.documentElement.style.setProperty("--panel-h", panel + "px");
  const drag = (sash, onMove, onEnd) => {
    sash.addEventListener("mousedown", (e) => {
      e.preventDefault(); sash.classList.add("drag"); document.body.style.cursor = getComputedStyle(sash).cursor;
      const mv = (ev) => onMove(ev);
      const up = () => { sash.classList.remove("drag"); document.body.style.cursor = ""; window.removeEventListener("mousemove", mv); window.removeEventListener("mouseup", up); onEnd(); fitAll(); };
      window.addEventListener("mousemove", mv); window.addEventListener("mouseup", up);
    });
  };
  let sw = side, ph = panel;
  drag($("#sashSide"), (e) => { sw = Math.max(200, Math.min(620, e.clientX - 80)); document.documentElement.style.setProperty("--side-w", sw + "px"); }, () => store.set("sideW", sw));
  drag($("#sashBottom"), (e) => {
    const rect = $("#center").getBoundingClientRect();
    ph = Math.max(110, Math.min(rect.height - 120, rect.bottom - e.clientY)); document.documentElement.style.setProperty("--panel-h", ph + "px"); fitAll();
  }, () => store.set("panelH", ph));
}

/* =====================================================================
   Terminals (xterm)
   ===================================================================== */
const XTERM_THEMES = {
  dark: { background: "#111318", foreground: "#d7dce8", cursor: "#9db8ff", cursorAccent: "#111318", selectionBackground: "rgba(110,146,255,.35)",
    black: "#1b2130", red: "#f87171", green: "#34d399", yellow: "#fbbf24", blue: "#6d8bff", magenta: "#c084fc", cyan: "#22d3ee", white: "#d7dce8",
    brightBlack: "#7d879c", brightRed: "#fca5a5", brightGreen: "#6ee7b7", brightYellow: "#fde68a", brightBlue: "#9db0ff", brightMagenta: "#d8b4fe", brightCyan: "#67e8f9", brightWhite: "#ffffff" },
  light: { background: "#fbfbfa", foreground: "#1c1f24", cursor: "#2450c4", cursorAccent: "#fbfbfa", selectionBackground: "rgba(47,95,224,.25)",
    black: "#1c1f24", red: "#b3262c", green: "#1a7a4c", yellow: "#8a5b00", blue: "#2450c4", magenta: "#7a35b8", cyan: "#0f6f86", white: "#646a75",
    brightBlack: "#1c1f24", brightRed: "#b3262c", brightGreen: "#1a7a4c", brightYellow: "#8a5b00", brightBlue: "#2450c4", brightMagenta: "#7a35b8", brightCyan: "#0f6f86", brightWhite: "#646a75" },
};
function makeXterm(el, opts = {}) {
  const term = new Terminal(Object.assign({
    fontFamily: '"JetBrains Mono", "Fira Code", ui-monospace, "DejaVu Sans Mono", "Cascadia Mono", Consolas, monospace', fontSize: 12.5, lineHeight: 1.15,
    cursorBlink: true, theme: XTERM_THEMES[lookNow()], scrollback: 8000, allowProposedApi: true,
  }, opts));
  const fit = new FitAddon.FitAddon(); term.loadAddon(fit); term.open(el);
  addPathLinks(term); if (onWindows) windowsKeys(term);
  return { term, fit };
}
/** Windows has no "select and middle click": Ctrl C copies when text is selected (else it stops the program, as always), and Ctrl V pastes. keyCode: the same key in every alphabet. */
function windowsKeys(term) {
  term.attachCustomKeyEventHandler((e) => {
    if (e.type !== "keydown" || !e.ctrlKey || e.altKey || e.metaKey) return true;
    if (e.keyCode === 86) return false;      // now the browser pastes, and the terminal gets that
    if (e.keyCode === 67 && term.hasSelection()) { copyText(term.getSelection()); term.clearSelection(); e.preventDefault(); return false; }
    return true;
  });
}
/** Make "/path/file.py:12" and 'File "/path", line 12' clickable in terminals. */
function addPathLinks(term) {
  if (!term.registerLinkProvider) return;
  term.registerLinkProvider({
    provideLinks(y, cb) {
      const line = term.buffer.active.getLine(y - 1);
      if (!line) return cb(undefined);
      const text = line.translateToString(true);
      const links = [];
      const add = (start, len, path, ln) => links.push({
        range: { start: { x: start + 1, y }, end: { x: start + len, y } }, text: text.substr(start, len),
        decorations: { pointerCursor: true, underline: true }, activate: () => openFile(mapPath(path), ln),
      });
      let m;
      const r1 = /(\/[\w.\-+/]+\.(?:py|cpp|cc|cxx|c|hpp|h|hh|xml|ya?ml|txt|cmake|launch|urdf|xacro|sh|msg|srv)):(\d+)(?::\d+)?/g;
      while ((m = r1.exec(text))) add(m.index, m[0].length, m[1], +m[2]);
      const r2 = /File "(\/[^"]+)", line (\d+)/g;
      while ((m = r2.exec(text))) add(m.index, m[0].length, m[1], +m[2]);
      cb(links.length ? links : undefined);
    },
  });
}
/** build/ and install/ paths of python packages point back to the sources under src/. */
function mapPath(p) {
  const root = S.root || ""; if (!root || !S.packages) return p;
  for (const pkg of S.packages.packages) {
    const pre = [`${root}/build/${pkg.name}/${pkg.name}/`];
    for (const x of pre) if (p.startsWith(x)) return `${pkg.path}/${pkg.name}/` + p.slice(x.length);
    const m = p.match(new RegExp(`^${root.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}/install/${pkg.name}/lib/python[^/]+/site-packages/${pkg.name}/(.+)$`));
    if (m) return `${pkg.path}/${pkg.name}/${m[1]}`;
  }
  return p;
}

const terms = [];
let termSeq = 0, activeTermId = null;
class TermSession {
  constructor() {
    this.id = ++termSeq; this.name = `shell ${this.id}`;
    this.el = document.createElement("div"); this.el.className = "term-pane"; $("#terms").appendChild(this.el);
    const x = makeXterm(this.el); this.term = x.term; this.fit = x.fit;
    this.term.onData((d) => { if (this.ws && this.ws.readyState === 1) this.ws.send(new TextEncoder().encode(d)); });
    this.term.onResize(({ cols, rows }) => { if (this.ws && this.ws.readyState === 1) this.ws.send(JSON.stringify({ resize: [cols, rows] })); });
    this.term.onTitleChange?.((t) => { if (t) { this.title = t; renderTermTabs(); } });
    this.reconnect();
  }
  reconnect() {
    if (this.ws) { try { this.ws.onclose = null; this.ws.close(); } catch (e) {} }
    if (!S.connected) { this.term.write("\r\n\x1b[90m[not connected]\x1b[0m\r\n"); return; }
    safeFit(this);
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/term?${qs({ cols: this.term.cols, rows: this.term.rows, ros: 1 })}`);
    ws.binaryType = "arraybuffer"; this.ws = ws;
    ws.onmessage = (e) => this.term.write(typeof e.data === "string" ? e.data : new Uint8Array(e.data));
    ws.onclose = () => { if (this.ws === ws) { this.term.write("\r\n\x1b[33m[terminal closed — press Enter to reopen]\x1b[0m\r\n"); this.closed = true; } };
    this.closed = false;
    const sub = this.term.onData(() => { if (this.closed) { sub.dispose(); this.term.reset(); this.reconnect(); } });
  }
  send(text) { if (this.ws && this.ws.readyState === 1) this.ws.send(new TextEncoder().encode(text)); else setTimeout(() => this.send(text), 300); }
  dispose() {
    try { this.ws && (this.ws.onclose = null, this.ws.close()); } catch (e) {}
    this.term.dispose(); this.el.remove();
    terms.splice(terms.indexOf(this), 1);
    if (activeTermId === this.id) activeTermId = terms.length ? terms[terms.length - 1].id : null;
    renderTermTabs();
  }
}
function activeTerm() { return terms.find((t) => t.id === activeTermId); }
function newTerminal(cdTo) {
  if (!S.connected) return toast("Not connected", "Connect to a robot first.", { type: "warn" });
  if (!terms.length) termSeq = 0;
  const t = new TermSession(); terms.push(t); activeTermId = t.id; renderTermTabs();
  showPanel("terminal");
  setTimeout(() => { fitAll(); t.term.focus(); }, 40);
  if (cdTo) setTimeout(() => t.send(`cd '${cdTo.replace(/'/g, "'\\''")}'\n`), 900);
  return t;
}
function renderTermTabs() {
  const box = $("#termTabs"); box.innerHTML = "";
  terms.forEach((t) => {
    t.el.classList.toggle("on", t.id === activeTermId);
    const d = document.createElement("div");
    d.className = "mini-tab" + (t.id === activeTermId ? " on" : "");
    d.innerHTML = `${ic("terminal", "ic", "width:12px;height:12px")}<span class="nm"></span><span class="x">${icon("x")}</span>`;
    $(".nm", d).textContent = t.name;
    d.onclick = () => { activeTermId = t.id; renderTermTabs(); setTimeout(() => { fitAll(); t.term.focus(); }, 20); };
    $(".x", d).onclick = (e) => { e.stopPropagation(); t.dispose(); fitAll(); };
    box.appendChild(d);
  });
  if (!terms.length) box.innerHTML = '<span class="muted small" style="padding:0 6px">no terminal</span>';
}

let jobX = null;
/** Fit a terminal to its box, then drop rows while the text would still overflow
 *  (fractional display scaling can make the last row spill out of view). */
function safeFit(x) {
  try {
    x.fit.fit();
    const box = x.term.element.parentElement, scr = x.term.element.querySelector(".xterm-screen");
    if (!box || !scr || !box.clientHeight) return;
    const cs = getComputedStyle(box);
    const avail = box.getBoundingClientRect().bottom - parseFloat(cs.paddingBottom);
    let guard = 0;
    while (scr.getBoundingClientRect().bottom > avail + 0.5 && x.term.rows > 2 && guard++ < 5) x.term.resize(x.term.cols, x.term.rows - 1);
  } catch (e) {}
}
function fitAll() {
  const t = activeTerm();
  if (t && !$("#center").classList.contains("nopanel") && S.panel === "terminal") safeFit(t);
  if (jobX && S.panel === "output") safeFit(jobX);
  if (editor) editor.layout();
}
window.addEventListener("resize", () => { clearTimeout(fitAll._t); fitAll._t = setTimeout(fitAll, 60); });

/* =====================================================================
   Jobs (Output panel)
   ===================================================================== */
function initJobs() {
  jobX = makeXterm($("#jobOut"), { cursorBlink: false });
  jobX.term.onData((d) => { if (S.selJob != null) sendEv({ type: "stdin", job: S.selJob, data: b64(new TextEncoder().encode(d)) }); });
  jobX.term.onResize(({ cols, rows }) => { if (S.selJob != null) sendEv({ type: "resize", job: S.selJob, cols, rows }); });
  $("#jobStop").onclick = () => S.selJob != null && stopJob(S.selJob);
  $("#jobRestart").onclick = () => S.selJob != null && jobStarts(S.jobs.get(S.selJob)?.kind, () => post(`/api/jobs/${S.selJob}/restart`).catch(toastErr));
  $("#jobClear").onclick = async () => { await post("/api/jobs/clear"); for (const [id, j] of S.jobs) if (j.status !== "running") { S.jobs.delete(id); } if (!S.jobs.has(S.selJob)) { S.selJob = null; jobX.term.reset(); } renderJobs(); };
}
async function startJob(spec, { show = true } = {}) {
  if (!S.connected) { toast("Not connected", "Connect to a robot first.", { type: "warn" }); return null; }
  try {
    if (["build", "test"].includes(spec.kind) && S.ui.autoSave !== false) await saveAll(true);
    const j = await jobStarts(spec.kind, () => post("/api/jobs", Object.assign({ cols: jobX.term.cols || 120, rows: jobX.term.rows || 30 }, spec)));
    pendingSpecs.set(j.id, spec);
    const known = S.jobs.get(j.id); if (known) known.spec_packages = spec.packages || "";
    if (["run", "launch"].includes(spec.kind)) { store.set("lastRun:" + S.board.id, spec); }
    return j;
  } catch (e) { toastErr(e, "Could not start"); return null; }
}
function stopJob(id) { return post(`/api/jobs/${id}/stop`).catch(toastErr); }
function stopAll() { return post("/api/jobs/stop_all").catch(toastErr); }

const pendingSpecs = new Map();
onEvent("start", (m) => {
  m.job.spec_packages = (pendingSpecs.get(m.job.id) || {}).packages || "";
  S.jobs.set(m.job.id, m.job);
  if (m.job.kind === "build") for (const [id, j] of S.jobs) if (j.kind === "build" && id !== m.job.id) S.problemsByJob.delete(id);
  renderJobs(); renderProblems();
  selectJob(m.job.id); showPanel("output");
  renderPackages();
});
/* live output: write only bytes we have not shown yet (the initial fetch and the stream overlap) */
let jobPos = 0, jobQueue = null;
function writeJobChunk(m) {
  if (m.end <= jobPos) return;
  let u8 = unb64(m.data);
  const fresh = m.end - jobPos;
  if (fresh < u8.length) u8 = u8.subarray(u8.length - fresh);
  jobX.term.write(u8); jobPos = m.end;
}
onEvent("out", (m) => {
  const text = new TextDecoder().decode(unb64(m.data));
  if (/\[sudo\] password for |^Password:\s*$/m.test(text)) askSudo(m.job);
  if (S.selJob !== m.job) return; if (jobQueue) jobQueue.push(m); else writeJobChunk(m);
});
/* the robot asks for the admin (sudo) password: ask in a dialog and type it into the job */
let sudoOpen = false;
/** It stands at the question for the password right now. */
async function waitsForSudo(jobId) {
  try { const r = await api(`/api/jobs/${jobId}/output`); return r.job.status === "running" && /(\[sudo\] password for |(^|\n)Password:)[^\n]*$/.test(stripAnsi(new TextDecoder().decode(unb64(r.data)))); } catch (e) { return false; }
}
async function askSudo(jobId) {
  let j = S.jobs.get(jobId); if (j?.noPassword) return stopJob(jobId);      // its next step asks again
  if (sudoOpen) return; sudoOpen = true;
  try {
    const v = await formModal({
      title: "Password needed on the robot", icon: "lock", submitLabel: "Send",
      subtitle: `"${j ? j.title : "This task"}" needs administrator rights (sudo).`,
      fields: [{ key: "pw", label: `Password of ${S.info.user || "your user"} on the robot`, type: "password", hint: "It is typed into the running task only; it is not stored." }],
      onSubmit: async (v) => { sendEv({ type: "stdin", job: jobId, data: b64(new TextEncoder().encode(v.pw + "\n")) }); },
    });
    j = S.jobs.get(jobId); if (!v && j && (await waitsForSudo(jobId))) { j.noPassword = true; stopJob(jobId); toast(`${j.title} was stopped`, "It can’t go on without the password of the robot."); }      // else it would wait for ever, and nothing else could be installed
  } finally { sudoOpen = false; }
}
onEvent("exit", async (m) => {
  const j = S.jobs.get(m.job); if (!j) return;
  Object.assign(j, m.summary || { status: "exited", code: m.code });
  renderJobs(); renderPackages();
  let problems = [];
  try { const r = await api(`/api/jobs/${j.id}/output`); j.__text = stripAnsi(new TextDecoder().decode(unb64(r.data))); problems = parseProblems(j.__text, j.id); } catch (e) {}
  if (problems.length) S.problemsByJob.set(j.id, problems); else S.problemsByJob.delete(j.id);
  const hints = j.code !== 0 ? findHints(j.__text || "", j) : [];
  if (hints.length) S.hintsByJob.set(j.id, hints); else S.hintsByJob.delete(j.id);
  if (j.kind === "build" && j.code === 0) {
    const built = (j.spec_packages || "").split(/\s+/).filter(Boolean);
    if (built.length) built.forEach((n) => S.changedPkgs.delete(n)); else S.changedPkgs.clear();
  }
  renderProblems();
  const waiter = S.exitWaiters.get(j.id); if (waiter) { S.exitWaiters.delete(j.id); waiter(j); }
  emit("exit", j);
  const dur = j.ended && j.started ? fmtDur(j.ended - j.started) : "";
  if (j.kind === "build") {
    if (j.code === 0) {
      const warns = problems.filter((p) => p.severity === "warning").length;
      toast("Build succeeded", `${dur}${warns ? ` · ${warns} warning(s)` : ""}`, { type: "success" });
      loadPackages(); loadTree(); S.fileIndex = null;
    } else {
      const errs = problems.filter((p) => p.severity === "error").length;
      const h = S.hintsByJob.get(j.id)?.[0];
      toast("Build failed", h ? h.text : errs ? `${errs} error(s) found.` : "See the output for details.", { type: "error",
        actions: [h && h.action ? { label: h.action.label, run: h.action.run } : null, { label: "Show problems", run: () => showPanel("problems") }].filter(Boolean) });
      if (errs || h) showPanel("problems");
    }
  } else if (!["run", "launch", "echo", "hz", "bw", "pub"].includes(j.kind) && j.code !== 0 && j.code !== 130 && S.hintsByJob.get(j.id)) {
    const h = S.hintsByJob.get(j.id)[0];
    toast(h.title, h.text, { type: "error", actions: [h.action, { label: "Show output", run: () => { selectJob(j.id); showPanel("output"); } }].filter(Boolean) });
  }
  if (j.kind === "test") {
    toast(j.code === 0 ? "Tests passed" : "Tests failed", dur, { type: j.code === 0 ? "success" : "error" });
  } else if (j.kind === "pkg_create") {
    if (j.code === 0) { toast("Package created", "", { type: "success", actions: [{ label: "Build it", run: () => buildAll() }] }); loadTree(); loadPackages(); }
  } else if (j.kind === "clean") { loadPackages(); loadTree(); }
  else if (j.kind === "install_ros" && j.code === 0) {
    toast("ROS 2 is installed", "Reconnect so the app can use it.", { type: "success", timeout: 0, actions: [{ label: "Reconnect now", run: reconnectNow }] });
  }
  else if (["run", "launch"].includes(j.kind) && j.code !== 0 && j.code !== 130 && j.code !== -1 && (Date.now() / 1000 - j.started) < 8) {
    const h = S.hintsByJob.get(j.id)?.[0];
    toast(`${j.title} stopped`, h ? h.text : `It exited with code ${j.code}. Look at the Output panel to see why.`, { type: "warn",
      actions: [h && h.action ? { label: h.action.label, run: h.action.run } : null, { label: "Show output", run: () => { selectJob(j.id); showPanel("output"); } }].filter(Boolean) });
  }
});

function jobState(j) {
  if (j.status === "running") return ["running", "activity", "running"];
  if (j.code === 0) return ["ok", "check", "finished"];
  if (j.code === 130 || j.code === -1 || j.code === 143 || j.code === 137) return ["stopped", "stop", "stopped"];
  return ["fail", "x", `failed (${j.code})`];
}
function renderJobs() {
  const list = $("#jobList"); list.innerHTML = "";
  const jobs = [...S.jobs.values()].sort((a, b) => b.id - a.id);
  const running = jobs.filter((j) => j.status === "running").length;
  $("#jobBadge").hidden = !running; $("#jobBadge").textContent = running; $("#jobBadge").className = "badge accent";
  if (!jobs.length) list.innerHTML = '<div class="empty" style="padding:14px;color:var(--muted);font-size:12px">Nothing has run yet. Build, run a node, or echo a topic — its output appears here.</div>';
  for (const j of jobs) {
    const [cls, ico, label] = jobState(j);
    const d = document.createElement("div");
    d.className = "job" + (j.id === S.selJob ? " sel" : "");
    d.innerHTML = `<div class="ji ${cls}">${cls === "running" ? '<span class="spinner" style="width:11px;height:11px"></span>' : icon(ico)}</div><div class="jt"><b></b><span></span></div>
      <button class="icon-btn sm jx" title="${j.status === "running" ? "Stop" : "Remove"}">${icon(j.status === "running" ? "stop" : "x")}</button>`;
    $("b", d).textContent = j.title;
    $(".jt span", d).textContent = `${label} · ${j.status === "running" ? fmtDur(Date.now() / 1000 - j.started) : ago(j.ended || j.started)}`;
    d.onclick = () => selectJob(j.id);
    $(".jx", d).onclick = async (e) => {
      e.stopPropagation();
      if (j.status === "running") return stopJob(j.id);
      try { await api(`/api/jobs/${j.id}`, { method: "DELETE" }); } catch (err) {}
      S.jobs.delete(j.id); S.problemsByJob.delete(j.id); if (S.selJob === j.id) { S.selJob = null; jobX.term.reset(); }
      renderJobs(); renderProblems();
    };
    list.appendChild(d);
  }
  const sel = S.jobs.get(S.selJob);
  $("#jobStop").disabled = !sel || sel.status !== "running";
  $("#jobRestart").disabled = !sel;
  updateStatusBar(); updateStop();
}
setInterval(() => { if ([...S.jobs.values()].some((j) => j.status === "running") && S.panel === "output") renderJobs(); }, 5000);
async function selectJob(id) {
  S.selJob = id; renderJobs();
  jobX.term.reset(); jobQueue = []; jobPos = 0;
  try {
    const r = await api(`/api/jobs/${id}/output`);
    if (S.selJob === id) { jobX.term.write(unb64(r.data)); jobPos = r.end || 0; }
  } catch (e) {}
  const q = jobQueue || []; jobQueue = null;
  if (S.selJob === id) q.forEach(writeJobChunk);
  setTimeout(() => safeFit(jobX), 30);
}

/* ---------- problems ---------- */
function parseProblems(raw, jobId) {
  const text = stripAnsi(raw), out = [], seen = new Set();
  const add = (p) => { const k = `${p.file}:${p.line}:${p.msg}`; if (seen.has(k)) return; seen.add(k); p.job = jobId; out.push(p); };
  const lines = text.split("\n");
  const root = S.root || "";
  const absolutize = (f) => f.startsWith("/") ? f : (root ? `${root}/${f.replace(/^\.\//, "")}` : f);
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    let m = l.match(/^(\S[^:]*?):(\d+):(?:(\d+):)?\s+(fatal error|error|warning):\s+(.*)$/);
    if (m) { add({ file: mapPath(absolutize(m[1])), line: +m[2], col: +(m[3] || 1), severity: m[4] === "warning" ? "warning" : "error", msg: m[5] }); continue; }
    m = l.match(/^CMake (Error|Warning)(?: \(dev\))? at (\S+?):(\d+)/);
    if (m) { const msg = (lines[i + 1] || "").trim() + " " + (lines[i + 2] || "").trim(); add({ file: absolutize(m[2]), line: +m[3], col: 1, severity: m[1] === "Error" ? "error" : "warning", msg: "CMake: " + msg.trim() }); continue; }
    m = l.match(/^\s*File "(\/[^"]+)", line (\d+)/);
    if (m && !/\/(usr|opt)\//.test(m[1])) {
      let msg = ""; for (let k = i + 1; k < Math.min(lines.length, i + 40); k++) { if (/^\w*(Error|Exception)\b/.test(lines[k].trim()) || /^[A-Z]\w+(Error|Exception):/.test(lines[k].trim())) { msg = lines[k].trim(); break; } }
      add({ file: mapPath(m[1]), line: +m[2], col: 1, severity: "error", msg: msg || "Python traceback" }); continue;
    }
    m = l.match(/^\s*([\w./-]+\.py):(\d+):(\d+):\s+([EWF]\d+)\s+(.*)$/); // flake8 in colcon test
    if (m) add({ file: mapPath(absolutize(m[1])), line: +m[2], col: +m[3], severity: m[4][0] === "W" ? "warning" : "error", msg: `${m[4]} ${m[5]}` });
  }
  return out;
}
function allProblems() { return [...S.problemsByJob.values()].flat(); }
function renderProblems() {
  const box = $("#problems"), probs = allProblems();
  const hints = [...S.hintsByJob.values()].flat().filter((h, i, a) => a.findIndex((x) => x.title === h.title) === i);
  const errs = probs.filter((p) => p.severity === "error").length, warns = probs.length - errs;
  $("#probBadge").hidden = !(probs.length || hints.length); $("#probBadge").textContent = probs.length || hints.length; $("#probBadge").className = "badge " + (errs ? "bad" : "warn");
  box.innerHTML = "";
  for (const h of hints) {
    const d = document.createElement("div"); d.className = "hint-card";
    d.innerHTML = `${ic("bulb")}<div><b></b><div class="ht"></div></div>`;
    $("b", d).textContent = h.title; $(".ht", d).textContent = h.text;
    if (h.action) { const b = document.createElement("button"); b.className = "btn sm primary"; b.textContent = h.action.label; b.onclick = h.action.run; $("div", d).appendChild(b); }
    box.appendChild(d);
  }
  if (!probs.length && !hints.length) box.innerHTML = `<div class="empty-state">${ic("checkCircle", "ic", "width:30px;height:30px;color:var(--good)")}<b>No problems</b>Compiler errors and Python tracebacks from builds and runs show up here, with an explanation of what they mean.</div>`;
  for (const p of probs.sort((a, b) => (a.severity === "error" ? 0 : 1) - (b.severity === "error" ? 0 : 1))) {
    const d = document.createElement("div");
    d.className = "problem " + p.severity;
    d.innerHTML = `${ic(p.severity === "error" ? "alert" : "warn")}<div class="msg"></div><div class="loc"></div>`;
    $(".msg", d).textContent = p.msg;
    $(".loc", d).textContent = `${relPath(p.file)}:${p.line}`;
    d.title = p.file;
    d.onclick = () => openFile(p.file, p.line, p.col);
    box.appendChild(d);
  }
  updateMarkers(); updateStatusBar();
}
function relPath(p) { const r = S.root; return r && p.startsWith(r + "/") ? p.slice(r.length + 1) : p; }

/* =====================================================================
   File tree
   ===================================================================== */
async function loadTree() {
  if (!S.connected) return;
  const tree = $("#tree");
  if (!S.root) tree.innerHTML = '<div class="empty"><span class="spinner"></span></div>';
  const wsPath = S.board?.ws || "~/ros2_ws";
  try {
    let r;
    try { r = await api("/api/fs/list?" + qs({ path: wsPath })); }
    catch (e) { await post("/api/fs/op", { op: "mkdir", path: wsPath.replace(/\/+$/, "") + "/src" }); r = await api("/api/fs/list?" + qs({ path: wsPath })); }
    S.root = r.path;
    $("#rootPath").textContent = r.path.replace(S.info.home || "\0", "~"); $("#rootPath").title = r.path;
    const frag = document.createElement("div");
    await renderEntries(frag, r.path, r.entries, 0);
    tree.innerHTML = ""; tree.append(...frag.childNodes);
    markActiveInTree();
  } catch (e) { tree.innerHTML = ""; const d = document.createElement("div"); d.className = "empty"; d.textContent = e.message; tree.appendChild(d); }
}
async function renderEntries(container, base, entries, depth) {
  container.innerHTML = "";
  if (!entries.length) { const d = document.createElement("div"); d.className = "node"; d.style.paddingLeft = (12 + depth * 14 + 20) + "px"; d.innerHTML = '<span class="nm muted" style="font-style:italic">empty</span>'; container.appendChild(d); return; }
  const pkgPaths = new Set((S.packages?.packages || []).map((p) => p.path));
  const pending = [];
  for (const e of entries) {
    const path = joinPath(base, e.name);
    const wrap = document.createElement("div");
    const row = document.createElement("div");
    row.className = "node" + (e.dir ? " dir" : "") + (pkgPaths.has(path) ? " pkgdir" : "") + (S.selPath === path ? " sel" : "");
    row.dataset.path = path; row.dataset.dir = e.dir ? "1" : "";
    row.style.paddingLeft = (8 + depth * 14) + "px";
    const isOpen = e.dir && S.expanded.has(path);
    row.innerHTML = `<span class="tw ${e.dir ? (isOpen ? "open" : "") : "none"}">${icon("chev")}</span>` +
      (e.dir ? ic(pkgPaths.has(path) ? "package" : (isOpen ? "folderOpen" : "folder")) : fileIconHtml(e.name)) + `<span class="nm"></span>` +
      (e.link ? '<span class="hint">link</span>' : "") + (["build", "install", "log"].includes(e.name) && base === S.root ? '<span class="hint">generated</span>' : "");
    $(".nm", row).textContent = e.name;
    if (["build", "install", "log"].includes(e.name) && base === S.root) row.classList.add("made");
    const kids = document.createElement("div");
    kids.hidden = !isOpen;
    row.onclick = async (ev) => {
      ev.stopPropagation(); selectNode(row);
      if (e.dir) {
        const open = kids.hidden;
        if (open) {
          try { const r = await api("/api/fs/list?" + qs({ path })); await renderEntries(kids, path, r.entries, depth + 1); }
          catch (err) { return toastErr(err); }
          S.expanded.add(path);
        } else S.expanded.delete(path);
        kids.hidden = !open; $(".tw", row).classList.toggle("open", open);
        if (!pkgPaths.has(path)) row.querySelector(".ic").innerHTML = icon(open ? "folderOpen" : "folder");
        saveExpanded();
      } else openFile(path);
    };
    row.oncontextmenu = (ev) => { ev.preventDefault(); selectNode(row); treeMenu(ev.clientX, ev.clientY, path, e.dir); };
    row.draggable = false;
    wrap.append(row, kids); container.appendChild(wrap);
    if (isOpen) pending.push(api("/api/fs/list?" + qs({ path })).then((r) => renderEntries(kids, path, r.entries, depth + 1)).catch(() => { S.expanded.delete(path); kids.hidden = true; }));
  }
  await Promise.all(pending);
}
function saveExpanded() { if (S.board) store.set("expanded:" + S.board.id, [...S.expanded].slice(-200)); }
function selectNode(row) { $$(".node.sel").forEach((n) => n.classList.remove("sel")); row.classList.add("sel"); S.selPath = row.dataset.path; S.selIsDir = !!row.dataset.dir; }
function markActiveInTree() { $$(".node.active-file").forEach((n) => n.classList.remove("active-file")); if (S.active) { const n = $$(".node").find((x) => x.dataset.path === S.active); if (n) n.classList.add("active-file"); } }
function targetDir() { if (!S.selPath) return S.root; return S.selIsDir ? S.selPath : dirname(S.selPath); }
async function revealInTree(path) {
  if (!S.root || !path.startsWith(S.root + "/")) return;
  showView("files");
  let cur = S.root; const parts = path.slice(S.root.length + 1).split("/");
  for (const p of parts.slice(0, -1)) { cur += "/" + p; S.expanded.add(cur); }
  S.selPath = path; S.selIsDir = false;
  await loadTree();
  $$(".node").find((x) => x.dataset.path === path)?.scrollIntoView({ block: "center" });
}

function newEntry(op, dir = targetDir()) {
  if (!S.connected || !dir) return;
  return formModal({
    title: op === "mkdir" ? "New folder" : "New file", icon: op === "mkdir" ? "folderPlus" : "filePlus", submitLabel: "Create",
    subtitle: "in " + relPath(dir) + "/",
    fields: [{ key: "name", label: "Name", placeholder: op === "mkdir" ? "launch" : "my_node.py", hint: op === "mkdir" ? "" : "Tip: you can type a path like <code>launch/robot.launch.py</code> — folders are created for you." }],
    onSubmit: async (v) => {
      if (!v.name || v.name.startsWith("/") || v.name.split("/").includes("..")) throw new Error("Enter a valid name.");
      const full = joinPath(dir, v.name);
      if (op === "newfile" && v.name.includes("/")) await post("/api/fs/op", { op: "mkdir", path: dirname(full) });
      await post("/api/fs/op", { op, path: full });
      S.expanded.add(dir); if (v.name.includes("/")) S.expanded.add(dirname(full));
      await loadTree(); S.fileIndex = null;
      if (op === "newfile") openFile(full);
    },
  });
}
function treeMenu(x, y, path, isDir) {
  const name = basename(path);
  showMenu(x, y, [
    !isDir && { label: "Open", icon: "file", action: () => openFile(path) },
    isDir && { label: "New file", icon: "filePlus", action: () => newEntry("newfile", path) },
    isDir && { label: "New folder", icon: "folderPlus", action: () => newEntry("mkdir", path) },
    isDir && { label: "Upload files here", icon: "upload", action: () => pickUpload(path) },
    isDir && { label: "Open terminal here", icon: "terminal", action: () => newTerminal(path) },
    !isDir && { label: "Download", icon: "download", action: () => download(path) },
    !isDir && /\.(py|sh)$/.test(name) && { label: "Make executable", icon: "play", action: () => post("/api/fs/op", { op: "chmodx", path }).then(() => toast("Done", `${name} is now executable.`, { type: "success" })).catch(toastErr) },
    "-",
    { label: "Rename", icon: "edit", action: () => renameEntry(path) },
    { label: "Copy path", icon: "copy", action: () => copyText(path) },
    "-",
    { label: "Delete", icon: "trash", danger: true, action: () => deleteEntry(path, isDir) },
  ]);
}
function copyText(t) { navigator.clipboard?.writeText(t).catch(() => {}); }
async function renameEntry(path) {
  await formModal({ title: "Rename", icon: "edit", submitLabel: "Rename", fields: [{ key: "name", label: "New name", value: basename(path) }],
    extra: (form) => { const i = $("input", form); setTimeout(() => { const dot = i.value.lastIndexOf("."); i.setSelectionRange(0, dot > 0 ? dot : i.value.length); }, 40); },
    onSubmit: async (v) => {
      if (!v.name || v.name.includes("/")) throw new Error("Enter a name without slashes.");
      const np = joinPath(dirname(path), v.name);
      await post("/api/fs/op", { op: "rename", path, new_path: np });
      for (const [p, f] of [...S.files]) if (!foreign(f) && (p === path || p.startsWith(path + "/"))) { const nn = np + p.slice(path.length); retargetTab(f, nn); }
      await loadTree(); S.fileIndex = null;
    } });
}
async function deleteEntry(path, isDir) {
  if (!(await confirmModal(`Delete ${basename(path)}?`, isDir ? "This folder and everything inside it will be deleted from the robot. This cannot be undone." : "The file will be deleted from the robot. This cannot be undone.", { okLabel: "Delete", danger: true }))) return;
  try {
    await post("/api/fs/op", { op: "delete", path });
    for (const [p, f] of [...S.files]) if (!foreign(f) && (p === path || p.startsWith(path + "/"))) closeTab(p, true);      // a file of another robot stays
    await loadTree(); S.fileIndex = null; loadPackages();
  } catch (e) { toastErr(e); }
}
/** A name that every computer accepts for a file. */
const plainFileName = (n) => n.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_").replace(/[. ]+$/, "").replace(/^(con|prn|aux|nul|com\d|lpt\d)(?=\.|$)/i, "_$1") || "file";
function download(path) { const a = document.createElement("a"); a.href = "/api/fs/download?" + qs({ path }); a.download = onWindows ? plainFileName(basename(path)) : basename(path); document.body.appendChild(a); a.click(); a.remove(); }
let uploadDir = null;
function pickUpload(dir) { uploadDir = dir || targetDir(); $("#uploadInput").value = ""; $("#uploadInput").click(); }
async function uploadFiles(files, dir) {
  if (!files.length || !dir) return;
  const fd = new FormData(); fd.append("dir", dir); for (const f of files) fd.append("file", f, f.name);
  const close = toast("Uploading…", `${files.length} file(s) to ${relPath(dir)}`, { timeout: 0 });
  try { const r = await api("/api/fs/upload", { method: "POST", body: fd }); close(); toast("Uploaded", r.saved.join(", "), { type: "success" }); S.expanded.add(dir); loadTree(); S.fileIndex = null; }
  catch (e) { close(); toastErr(e, "Upload failed"); }
}

/* =====================================================================
   Editor (Monaco)
   ===================================================================== */
let monacoRef = null, editor = null;
const monacoReady = new Promise((resolve) => {
  require.config({ paths: { vs: "/static/vendor/monaco/vs" } });
  self.MonacoEnvironment = { getWorkerUrl: () => "/static/monaco-worker.js" };
  require(["vs/editor/editor.main"], () => {
    monacoRef = monaco;
    const rules = (c) => Object.entries(c).map(([token, foreground]) => ({ token, foreground, ...(token === "comment" ? { fontStyle: "italic" } : {}) }));
    monaco.editor.defineTheme("studio", { base: "vs-dark", inherit: true, rules: rules({ comment: "7d879c", keyword: "a5b4fc", string: "86efac", number: "fcd34d", type: "67e8f9" }),
      colors: { "editor.background": "#111318", "editor.lineHighlightBackground": "#1d2026", "editorLineNumber.foreground": "#5b6472", "editorLineNumber.activeForeground": "#bdc3ce",
        "editor.selectionBackground": "#2b3a6680", "editorIndentGuide.background1": "#262a32", "editorCursor.foreground": "#9db8ff", "editorWidget.background": "#22262d",
        "editorWidget.border": "#3a3f4a", "scrollbarSlider.background": "#3a3f4a80", "editorGutter.background": "#111318", "minimap.background": "#111318", "editor.wordHighlightTextBackground": "#32374280", "editor.wordHighlightBackground": "#32374280" } });
    monaco.editor.defineTheme("studio-light", { base: "vs", inherit: true, rules: rules({ comment: "6b7280", keyword: "5b3fc4", string: "1a7a4c", number: "8a5b00", type: "0f6f86" }),
      colors: { "editor.background": "#fbfbfa", "editor.lineHighlightBackground": "#f0f0ed", "editorLineNumber.foreground": "#9a9fa8", "editorLineNumber.activeForeground": "#474c55",
        "editor.selectionBackground": "#cdd9fb", "editorIndentGuide.background1": "#e6e6e1", "editorCursor.foreground": "#2450c4", "editorWidget.background": "#ffffff",
        "editorWidget.border": "#d3d4ce", "scrollbarSlider.background": "#d3d4ce80", "editorGutter.background": "#fbfbfa", "minimap.background": "#fbfbfa", "editor.wordHighlightTextBackground": "#e4e5e180", "editor.wordHighlightBackground": "#e4e5e180" } });
    monaco.languages.register({ id: "cmake", extensions: [".cmake"], filenames: ["CMakeLists.txt"] });
    monaco.languages.setMonarchTokensProvider("cmake", { ignoreCase: true, tokenizer: { root: [
      [/#.*$/, "comment"], [/"([^"\\]|\\.)*"/, "string"], [/\$\{[^}]*\}/, "variable"], [/\b[A-Z_][A-Z0-9_]{2,}\b/, "type"], [/\b\w+(?=\s*\()/, "keyword"], [/\d+/, "number"] ] } });
    monaco.languages.register({ id: "rosmsg", extensions: [".msg", ".srv", ".action"] });
    monaco.languages.setMonarchTokensProvider("rosmsg", { tokenizer: { root: [[/#.*$/, "comment"], [/^---$/, "keyword"], [/^\s*[\w/]+(\[\d*\])?(?=\s)/, "type"], [/=.*$/, "string"]] } });
    editor = monaco.editor.create($("#editor"), {
      model: null, theme: lookNow() === "light" ? "studio-light" : "studio", automaticLayout: true, fontSize: S.ui.fontSize || 13, fontFamily: '"JetBrains Mono", "Fira Code", ui-monospace, "Cascadia Mono", Consolas, monospace', fontLigatures: true,
      minimap: { enabled: !!S.ui.minimap }, scrollBeyondLastLine: false, tabSize: 4, renderWhitespace: "selection", wordWrap: S.ui.wordWrap ? "on" : "off",
      smoothScrolling: true, cursorSmoothCaretAnimation: "on", padding: { top: 10 }, bracketPairColorization: { enabled: true }, guides: { bracketPairs: true }, stickyScroll: { enabled: true },
    });
    editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => saveActive());
    editor.onDidChangeCursorPosition((e) => { $("#sbCursor").textContent = `Ln ${e.position.lineNumber}, Col ${e.position.column}`; });
    resolve();
  });
});
function applyEditorPrefs() {
  if (!editor) return;
  editor.updateOptions({ fontSize: +S.ui.fontSize || 13, minimap: { enabled: !!S.ui.minimap }, wordWrap: S.ui.wordWrap ? "on" : "off" });
}

/** New files get the line ends of Linux also when the app runs on Windows: the robot can't start a script with others. */
function linuxLines(model, text) { if (!text.includes("\r\n")) model.setEOL(monacoRef.editor.EndOfLineSequence.LF); }
async function openFile(path, line, col) {
  if (!S.connected) return;
  await monacoReady;
  let f = S.files.get(path);
  if (!f) {
    try {
      const r = await api("/api/fs/read?" + qs({ path }));
      const uri = monacoRef.Uri.file(path);
      monacoRef.editor.getModel(uri)?.dispose();
      const model = monacoRef.editor.createModel(r.content, undefined, uri); linuxLines(model, r.content);
      if (/\.(cpp|hpp|h|cc|xml|launch|ya?ml|urdf|xacro)$/.test(path) || basename(path) === "CMakeLists.txt") model.updateOptions({ tabSize: 2 });
      f = { path, model, mtime: r.mtime, saved: r.content, dirty: false, view: null, board: S.board?.id };
      model.onDidChangeContent(() => { const d = model.getValue() !== f.saved; if (d !== f.dirty) { f.dirty = d; renderTabs(); } });
      S.files.set(path, f);
      updateMarkers();
    } catch (e) { return toastErr(e, "Could not open " + basename(path)); }
  }
  activate(path);
  if (line) { editor.revealLineInCenter(line); editor.setPosition({ lineNumber: line, column: col || 1 }); editor.focus(); }
}
function activate(path) {
  const prev = S.files.get(S.active);
  if (prev && editor) prev.view = editor.saveViewState();
  S.active = path;
  const f = S.files.get(path);
  if (editor) { editor.setModel(f ? f.model : null); if (f && f.view) editor.restoreViewState(f.view); }
  const guide = path === GUIDE && S.guideOpen;
  $("#guide").hidden = !guide;
  $("#welcome").hidden = !!f || guide;
  if (guide && typeof renderGuide === "function") renderGuide();
  $("#sbLang").textContent = f ? langName(f.model.getLanguageId()) : "";
  if (!f) $("#sbCursor").textContent = "";
  renderTabs(); markActiveInTree();
  if (f && editor) editor.focus();
}
function langName(id) { return ({ python: "Python", cpp: "C++", xml: "XML", yaml: "YAML", cmake: "CMake", plaintext: "Plain text", markdown: "Markdown", shell: "Shell", ini: "INI", json: "JSON", rosmsg: "ROS interface" })[id] || id; }
function renderTabs() {
  const tabs = $("#tabs"); tabs.innerHTML = "";
  if (S.guideOpen) {
    const t = document.createElement("div");
    t.className = "tab guide-tab" + (S.active === GUIDE ? " on" : "");
    t.innerHTML = `${ic("school", "ic", "color:var(--accent2)")}<span class="nm">Start here</span><span class="x">${icon("x")}</span>`;
    t.onclick = () => activate(GUIDE);
    $(".x", t).onclick = (e) => { e.stopPropagation(); closeTab(GUIDE); };
    tabs.appendChild(t);
  }
  for (const f of S.files.values()) {
    const t = document.createElement("div");
    t.className = "tab" + (f.path === S.active ? " on" : "") + (f.dirty ? " dirty" : "");
    t.title = f.path;
    t.innerHTML = `${fileIconHtml(basename(f.path))}<span class="nm"></span><span class="x">${icon("x")}</span>`;
    $(".nm", t).textContent = basename(f.path);
    t.onclick = () => activate(f.path);
    t.onauxclick = (e) => { if (e.button === 1) closeTab(f.path); };
    t.oncontextmenu = (e) => { e.preventDefault(); showMenu(e.clientX, e.clientY, [
      { label: "Close", icon: "x", action: () => closeTab(f.path) },
      { label: "Close others", action: async () => { for (const p of [...S.files.keys()]) if (p !== f.path) await closeTab(p); } },
      { label: "Close all", action: () => closeAllTabs() }, "-",
      { label: "Reveal in files", icon: "folderOpen", action: () => revealInTree(f.path) },
      { label: "Copy path", icon: "copy", action: () => copyText(f.path) },
      { label: "Reload from the robot", icon: "refresh", action: () => reloadFile(f) },
    ]); };
    $(".x", t).onclick = (e) => { e.stopPropagation(); closeTab(f.path); };
    tabs.appendChild(t);
  }
  $(".tab.on", tabs)?.scrollIntoView({ inline: "nearest" });
}
async function closeTab(path, force) {
  if (path === GUIDE) {
    S.guideOpen = false;
    if (S.active === GUIDE) { const next = [...S.files.keys()].pop(); activate(next || null); } else renderTabs();
    return;
  }
  const f = S.files.get(path); if (!f) return;
  if (f.dirty && !force) {
    const v = await modal({ icon: "save", title: `Save changes to ${basename(path)}?`, body: "<p>Your changes will be lost if you don't save them.</p>",
      actions: [{ label: "Don't save", value: "discard", left: true }, { label: "Cancel", value: null }, { label: "Save", primary: true, value: "save" }] });
    if (!v) return;
    if (v === "save" && !(await saveFile(f))) return;
  }
  S.files.delete(path); f.model.dispose();
  if (S.active === path) { const next = [...S.files.keys()].pop(); activate(next || (S.guideOpen ? GUIDE : null)); } else renderTabs();
}
async function closeAllTabs(force, but) { for (const [p, f] of [...S.files]) if (!but || f.board !== but) await closeTab(p, force); if (force) { S.guideOpen = false; if (!S.files.has(S.active)) activate([...S.files.keys()].pop() || null); } }
/** An open file of another robot. It is never written to this one, which may have a file at the same place. */
const foreign = (f) => !!f.board && f.board !== S.board?.id;
const ownerOf = (f) => robotLabel(S.cfg.boards.find((b) => b.id === f.board) || { name: "another robot" });
const ownerGone = (f) => !S.cfg.boards.some((b) => b.id === f.board);
/** Another window has gone on to another robot: unsaved files of the one before stay open, with a bar that says so. */
function keepForeign() {
  for (const f of [...S.files.values()]) if (foreign(f) && !f.dirty) closeTab(f.path, true);
  const f = [...S.files.values()].find(foreign), b = $("#banner"); if (!f) return; b.className = ""; b.hidden = false;
  b.innerHTML = `${ic("alert")}<span><b>Your unsaved files belong to ${esc(ownerOf(f))}.</b> ${ownerGone(f) ? "It is no longer in your list. If it is the one you are connected to, just save them." : "Connect to it again to save them."}</span><span class="spacer"></span><button class="btn sm">Close them</button>`;
  $(".btn", b).onclick = async () => { for (const x of [...S.files.values()]) if (foreign(x)) await closeTab(x.path); if (![...S.files.values()].some(foreign)) b.hidden = true; };
}
/** A robot that was forgotten and added again has a new id, so its files can only be told apart by asking. */
async function refuseForeign(f, quiet) {
  if (!foreign(f) || quiet) return foreign(f);
  await loadConfig().catch(() => {}); const old = f.board, id = S.board?.id;      // another window may have forgotten it
  if (!S.connected || !ownerGone(f)) { toast(`${basename(f.path)} belongs to ${ownerOf(f)}`, "Connect to it again first.", { type: "warn" }); return true; }
  if (!(await confirmModal(`Does ${basename(f.path)} belong to ${robotLabel()}?`, "The robot you opened it on is no longer in your list. Say yes if it is the same one.", { okLabel: "Yes" }))) return true;
  for (const x of S.files.values()) if (x.board === old) x.board = id;
  if (S.connected) { $("#banner").hidden = true; keepForeign(); }
  return foreign(f);
}
function retargetTab(f, newPath) {
  const content = f.model.getValue(), wasActive = S.active === f.path;
  S.files.delete(f.path); f.model.dispose();
  const model = monacoRef.editor.createModel(content, undefined, monacoRef.Uri.file(newPath)); linuxLines(model, content);
  const nf = Object.assign(f, { path: newPath, model, view: null });
  model.onDidChangeContent(() => { const d = model.getValue() !== nf.saved; if (d !== nf.dirty) { nf.dirty = d; renderTabs(); } });
  S.files.set(newPath, nf);
  if (wasActive) S.active = null, activate(newPath); else renderTabs();
}
async function reloadFile(f) {
  if (await refuseForeign(f)) return;
  try { const r = await api("/api/fs/read?" + qs({ path: f.path })); f.saved = r.content; f.mtime = r.mtime; f.model.setValue(r.content); linuxLines(f.model, r.content); f.dirty = false; renderTabs(); }
  catch (e) { toastErr(e); }
}
async function saveFile(f, force = false, quiet = false) {
  if (await refuseForeign(f, quiet)) return false;
  const content = f.model.getValue();
  try {
    const r = await post("/api/fs/write", { path: f.path, content, expected_mtime: f.mtime, force });
    f.mtime = r.mtime; f.saved = content; f.dirty = f.model.getValue() !== content; renderTabs();
    const pk = packageOf(f.path); if (pk) { S.changedPkgs.add(pk.name); renderPackages(); }
    emit("saved", f.path);
    if (!quiet) toast("Saved", relPath(f.path), { type: "success", timeout: 1800 });
    return true;
  } catch (e) {
    if (e.data && e.data.conflict) {
      const v = await modal({ icon: "warn", iconClass: "danger", title: "File changed on the robot", body: `<p><b>${esc(basename(f.path))}</b> was changed on the robot after you opened it (maybe by a build or another editor).</p>`,
        actions: [{ label: "Cancel", value: null }, { label: "Load the version of the robot", value: "reload" }, { label: "Overwrite with mine", danger: true, value: "overwrite" }] });
      if (v === "overwrite") return saveFile(f, true, quiet);
      if (v === "reload") { await reloadFile(f); }
      return false;
    }
    toastErr(e, "Could not save"); return false;
  }
}
function saveActive() { const f = S.files.get(S.active); if (f) return saveFile(f); }
async function saveAll(quiet) { let n = 0; for (const f of S.files.values()) if (f.dirty && (await saveFile(f, false, true))) n++; if (n && !quiet) toast("Saved", `${n} file(s)`, { type: "success", timeout: 1800 }); return n; }
function updateMarkers() {
  if (!monacoRef) return;
  const byFile = {};
  for (const p of allProblems()) (byFile[p.file] = byFile[p.file] || []).push(p);
  for (const f of S.files.values()) {
    const ps = byFile[f.path] || [];
    monacoRef.editor.setModelMarkers(f.model, "build", ps.map((p) => ({
      startLineNumber: p.line, startColumn: p.col || 1, endLineNumber: p.line, endColumn: (p.col || 1) + 200, message: p.msg,
      severity: p.severity === "error" ? monacoRef.MarkerSeverity.Error : monacoRef.MarkerSeverity.Warning })));
  }
}

/* ---------- welcome page ---------- */
function renderWelcome() {
  const w = $("#welcome");
  const name = S.board?.name || S.info.host || "your robot";
  w.innerHTML = `<div class="welcome-in">
    <button class="guide-banner" id="wGuide"><div class="gi">${icon("school")}</div><div><b>New to ROS 2? Start here</b><span>A 10-minute guided tour: run your first robot programs, step by step. No ROS knowledge needed.</span></div>${icon("chev")}</button>
    <h2>Ready to build on ${esc(name)}</h2>
    <p class="lead">${esc(S.info.model || "Connected")}${S.info.os ? " · " + esc(S.info.os) : ""}${rosDistro() ? " · ROS 2 " + esc(rosDistro()) : ""}</p>
    <div class="qa-grid">
      <button class="qa" data-act="newPkg"><div class="qi">${icon("package")}</div><div><b>New package</b><span>Start a Python or C++ ROS 2 package</span></div></button>
      <button class="qa cyan" data-act="newNode"><div class="qi">${icon("sparkle")}</div><div><b>New node</b><span>Publisher, subscriber, service… from a template</span></div></button>
      <button class="qa amber" data-act="build"><div class="qi">${icon("hammer")}</div><div><b>Build workspace</b><span>colcon build on the robot</span></div></button>
      <button class="qa green" data-act="run"><div class="qi">${icon("play")}</div><div><b>Run a node</b><span>Pick a node or launch file</span></div></button>
      <button class="qa" data-act="ros"><div class="qi">${icon("graph")}</div><div><b>Inspect ROS</b><span>See running nodes and topics</span></div></button>
      <button class="qa" data-act="open"><div class="qi">${icon("search")}</div><div><b>Open a file</b><span>Find any file in the workspace</span></div></button>
    </div>
    <h3 class="h-sub">How it works</h3>
    <ol class="steps">
      <li><b>Create a package</b> (or open your existing code in <b>Files</b>). Everything lives on the robot in <code>${esc(S.board?.ws || "~/ros2_ws")}</code>.</li>
      <li><b>Write code</b> here. <kbd>Ctrl S</kbd> saves straight to the robot.</li>
      <li><b>Build</b> with <kbd>Ctrl B</kbd>. Errors appear in <b>Problems</b> and link to the right line.</li>
      <li><b>Run</b> nodes from the <b>Packages</b> panel ▶ or with <kbd>F5</kbd>. Watch topics live in the <b>ROS</b> panel.</li>
    </ol>
    <h3 class="h-sub">Keys</h3>
    <div class="shortcuts">${SHORTCUTS.map(([k, d]) => `<div><span>${esc(d)}</span><kbd>${esc(k)}</kbd></div>`).join("")}</div>
  </div>`;
  $("#wGuide", w).onclick = () => openGuide();
  $$(".qa", w).forEach((b) => b.onclick = () => ({ newPkg: newPackage, newNode: () => newNode(), build: buildAll, run: runPicker, ros: () => showView("ros"), open: () => openPalette("") })[b.dataset.act]());
}
const SHORTCUTS = [["Ctrl P", "Open a file"], ["Ctrl Shift P", "All commands"], ["Ctrl S", "Save"], ["Ctrl B", "Build workspace"], ["Ctrl Shift B", "Build current package"],
  ["F5", "Run (again)"], ["Shift F5", "Stop everything"], ["Ctrl `", "Show / hide terminal"], ["Ctrl Shift F", "Find in files"], ["Ctrl Shift E", "Files"]];

/* =====================================================================
   Packages
   ===================================================================== */
let pkgLoading = null;
async function loadPackages() {
  if (!S.connected) return;
  if (pkgLoading) return pkgLoading;
  if (!S.packages) $("#pkgList").innerHTML = '<div class="empty-state"><span class="spinner"></span><div style="margin-top:8px">Looking for packages…</div></div>';
  pkgLoading = (async () => {
    try { S.packages = await api("/api/ws/packages"); if (!S.root) S.root = S.packages.root; renderPackages(); emit("packages", S.packages); }
    catch (e) { if (!S.packages) $("#pkgList").innerHTML = `<div class="empty-state"><b>Could not list packages</b>${esc(e.message)}</div>`; }
    finally { pkgLoading = null; }
  })();
  return pkgLoading;
}
function runningJobFor(spec) {
  return [...S.jobs.values()].find((j) => j.status === "running" && j.spec_key === specKey(spec)) ||
    [...S.jobs.values()].find((j) => j.status === "running" && j.title === specTitle(spec));
}
const specKey = (s) => `${s.kind}:${s.package}:${s.executable || s.file}`;
const specTitle = (s) => `${s.package} › ${s.executable || s.file}`;
function renderPackages() {
  const box = $("#pkgList"); if (!S.packages) return;
  box.innerHTML = "";
  const pk = S.packages.packages;
  if (!pk.length) {
    box.innerHTML = `<div class="empty-state"><i>${icon("package")}</i><b>No packages yet</b>Create your first package to get started.<div style="margin-top:12px"><button class="btn primary sm" id="pkEmptyNew">${icon("plus")}New package</button></div></div>`;
    $("#pkEmptyNew").onclick = newPackage;
  }
  for (const p of pk) box.appendChild(pkgCard(p));
  // installed (system) executables
  const sys = S.packages.system || {};
  const names = Object.keys(sys);
  if (names.length) {
    const open = S.pkgOpen.has("__system");
    const head = document.createElement("div");
    head.className = "section-title";
    head.innerHTML = `<span class="tw" style="width:12px;height:12px;display:inline-flex;transform:rotate(${open ? 90 : 0}deg)">${icon("chev")}</span>Installed packages <span class="badge">${names.length}</span>`;
    head.onclick = () => { S.pkgOpen.has("__system") ? S.pkgOpen.delete("__system") : S.pkgOpen.add("__system"); store.set("pkgOpen", [...S.pkgOpen]); renderPackages(); };
    box.appendChild(head);
    if (open) {
      const f = document.createElement("div"); f.className = "filter"; f.innerHTML = `${ic("search")}<input placeholder="Filter installed nodes (e.g. turtlesim)">`;
      box.appendChild(f);
      const list = document.createElement("div"); box.appendChild(list);
      const draw = (q) => {
        list.innerHTML = ""; let n = 0;
        for (const name of names) for (const exe of sys[name]) {
          const label = `${name} › ${exe}`;
          if (q && !label.toLowerCase().includes(q.toLowerCase())) continue;
          if (++n > 300) return;
          list.appendChild(runnableRow({ kind: "run", package: name, executable: exe }, "node", label));
        }
      };
      const inp = $("input", f); inp.oninput = () => draw(inp.value); inp.value = S.sysFilter || ""; inp.addEventListener("input", () => S.sysFilter = inp.value); draw(inp.value);
    }
  }
  if (S.view === "files") markActiveInTree();
}
function pkgCard(p) {
  const card = document.createElement("div");
  const open = S.pkgOpen.has(p.name);
  card.className = "pkg" + (open ? " open" : "");
  const py = p.build_type === "ament_python";
  const changed = S.changedPkgs.has(p.name);
  card.innerHTML = `<div class="pkg-head"><span class="tw">${icon("chev")}</span><span class="state ${changed ? "changed" : p.built ? "built" : ""}" title="${changed ? "Code changed since the last build (it is rebuilt automatically when you run it)" : p.built ? "Built and ready to run" : "Not built yet"}"></span><b></b>
    <span class="tag ${py ? "py" : "cpp"}">${py ? "Python" : p.build_type === "ament_cmake" ? "C++" : esc(p.build_type)}</span>
    <span class="acts"><button class="icon-btn sm" data-a="build" title="Build this package">${icon("hammer")}</button><button class="icon-btn sm" data-a="more" title="More">${icon("more")}</button></span></div>
    <div class="pkg-body"></div>`;
  $("b", card).textContent = p.name;
  const body = $(".pkg-body", card);
  if (p.description && !/^TODO/i.test(p.description)) { const d = document.createElement("div"); d.className = "pkg-desc"; d.textContent = p.description; body.appendChild(d); }
  body.insertAdjacentHTML("beforeend", `<div class="pkg-sub">Nodes</div>`);
  if (p.executables.length) p.executables.forEach((e) => body.appendChild(runnableRow({ kind: "run", package: p.name, executable: e }, "node", e)));
  else body.insertAdjacentHTML("beforeend", `<div class="pkg-hint">${p.built ? "No executables. Add a node, then build." : "Build the package to see its nodes here."}</div>`);
  if (p.launch.length) {
    body.insertAdjacentHTML("beforeend", `<div class="pkg-sub">Launch files</div>`);
    p.launch.forEach((l) => body.appendChild(runnableRow({ kind: "launch", package: p.name, file: l.file }, "rocket", l.file, l.path)));
  }
  $(".pkg-head", card).onclick = (e) => {
    if (e.target.closest(".acts")) return;
    S.pkgOpen.has(p.name) ? S.pkgOpen.delete(p.name) : S.pkgOpen.add(p.name); store.set("pkgOpen", [...S.pkgOpen]);
    card.classList.toggle("open");
  };
  $("[data-a=build]", card).onclick = () => buildPackages([p.name]);
  $("[data-a=more]", card).onclick = (e) => menuFor(e.currentTarget, [
    { label: "Build", icon: "hammer", action: () => buildPackages([p.name]) },
    { label: "Test", icon: "flask", action: () => startJob({ kind: "test", packages: p.name }) },
    { label: "New node in this package", icon: "sparkle", action: () => newNode(p) },
    { label: "New launch file (start several nodes)", icon: "rocket", action: () => newLaunch(p) },
    "-",
    { label: "Open package.xml", icon: "package", action: () => openFile(p.path + "/package.xml") },
    { label: py ? "Open setup.py" : "Open CMakeLists.txt", icon: "fileCode", action: () => openFile(p.path + (py ? "/setup.py" : "/CMakeLists.txt")) },
    { label: "Show in files", icon: "folderOpen", action: async () => { S.expanded.add(p.path); let c = dirname(p.path); while (c.length > (S.root || "").length) { S.expanded.add(c); c = dirname(c); } showView("files"); await loadTree(); } },
    { label: "Open terminal here", icon: "terminal", action: () => newTerminal(p.path) },
  ]);
  return card;
}
function runnableRow(spec, iconName, label, filePath) {
  const row = document.createElement("div");
  const running = runningJobFor(spec);
  row.className = "runnable" + (running ? " running" : "");
  row.innerHTML = `${ic(iconName)}<span class="nm"></span>
    <button class="icon-btn sm more" title="Run with arguments…">${icon("params")}</button>
    <button class="play" title="${running ? "Stop" : spec.kind === "launch" ? "Launch" : "Run"}">${icon(running ? "stop" : "play")}</button>`;
  $(".nm", row).textContent = label;
  row.title = spec.kind === "launch" ? `ros2 launch ${spec.package} ${spec.file}` : `ros2 run ${spec.package} ${spec.executable}`;
  $(".play", row).onclick = (e) => { e.stopPropagation(); running ? stopJob(running.id) : runSpec(spec); };
  $(".more", row).onclick = (e) => { e.stopPropagation(); runWithArgs(spec); };
  row.ondblclick = () => filePath ? openFile(filePath) : runSpec(spec);
  if (filePath) row.onclick = () => openFile(filePath);
  return row;
}
/** Wait until a job ends; resolves with its summary. */
function waitForJob(id) { return new Promise((res) => S.exitWaiters.set(id, res)); }
async function runSpec(spec) {
  const args = store.get("args:" + specKey(spec), "");
  const pk = S.packages?.packages.find((p) => p.name === spec.package);
  if (pk && (S.changedPkgs.has(pk.name) || !pk.built) && S.ui.autoSave !== false) {
    // you changed this package's code since the last build: build it first
    toast(`Building ${pk.name} first`, "You changed its code, so it is rebuilt before running.", { timeout: 3500 });
    const b = await startJob({ kind: "build", packages: pk.name });
    if (!b) return null;
    const done = await waitForJob(b.id);
    if (done.code !== 0) return null;
    await loadPackages();
  }
  return startJob(Object.assign({}, spec, { args: spec.args ?? args }));
}
async function runWithArgs(spec) {
  const key = "args:" + specKey(spec);
  const isLaunch = spec.kind === "launch";
  await formModal({
    title: isLaunch ? `Launch ${spec.file}` : `Run ${spec.executable}`, subtitle: spec.package, icon: isLaunch ? "rocket" : "play", submitLabel: isLaunch ? "Launch" : "Run", submitIcon: "play",
    fields: [{ key: "args", label: "Arguments", value: store.get(key, ""), mono: true,
      placeholder: isLaunch ? "use_sim_time:=false" : "--ros-args -p rate:=5.0 -r chatter:=/talk",
      hint: isLaunch ? "Launch arguments as <code>name:=value</code>." : "Examples: parameters <code>-p name:=value</code>, remap <code>-r from:=to</code>, rename <code>-r __node:=my_name</code>. Remembered for next time." }],
    onSubmit: async (v) => { store.set(key, v.args); await startJob(Object.assign({}, spec, { args: v.args })); },
  });
}

async function runPicker() {
  if (!S.connected) return;
  if (!S.packages) { const c = toast("Loading packages…", "", { timeout: 0 }); await loadPackages(); c(); }
  const last = store.get("lastRun:" + S.board.id, null);
  const all = [];
  if (last) all.push({ label: `Run again: ${specTitle(last)}`, detail: last.args || "", icon: "refresh", iconColor: "var(--good)", group: "Recent", kbd: "F5", run: () => runSpec(last) });
  for (const p of S.packages?.packages || []) {
    for (const e of p.executables) all.push({ label: `${p.name} › ${e}`, detail: "ros2 run", icon: "play", iconColor: "var(--good)", group: "Your nodes", spec: { kind: "run", package: p.name, executable: e } });
    for (const l of p.launch) all.push({ label: `${p.name} › ${l.file}`, detail: "ros2 launch", icon: "rocket", iconColor: FILE_COLORS.launch, group: "Your launch files", spec: { kind: "launch", package: p.name, file: l.file } });
  }
  for (const [name, exes] of Object.entries(S.packages?.system || {})) for (const e of exes) all.push({ label: `${name} › ${e}`, detail: "installed", icon: "node", group: "Installed", spec: { kind: "run", package: name, executable: e } });
  all.push({ label: "Run a shell command", icon: "terminal", group: "Other", run: customCommand });
  all.forEach((it) => { if (it.spec) it.run = (ev) => (ev.shift ? runWithArgs(it.spec) : runSpec(it.spec)); });
  quickPick({ placeholder: "Run a node or launch file…", foot: "<span><kbd>Enter</kbd> run</span><span><kbd>Shift Enter</kbd> run with arguments</span>",
    getItems: (q) => { const r = rankItems(all, q); return q ? r.map((x) => Object.assign(x, { group: undefined })) : r; } });
}
function runAgain() {
  const last = S.board && store.get("lastRun:" + S.board.id, null);
  if (last) runSpec(last); else runPicker();
}
function customCommand() {
  return formModal({ title: "Run a command on the robot", icon: "terminal", submitLabel: "Run", submitIcon: "play",
    subtitle: "Runs in the workspace with ROS sourced. Output appears in the Output panel.",
    fields: [{ key: "command", label: "Command", placeholder: "ros2 topic list", mono: true, value: store.get("lastCmd", "") }],
    onSubmit: async (v) => { if (!v.command) throw new Error("Enter a command."); store.set("lastCmd", v.command); await startJob({ kind: "custom", command: v.command }); } });
}

/* ---------- build ---------- */
function buildAll() { return startJob({ kind: "build" }); }
function buildPackages(names) { return startJob({ kind: "build", packages: names.join(" ") }); }
function packageOf(path) {
  if (!path || !S.packages) return null;
  return S.packages.packages.filter((x) => path.startsWith(x.path + "/")).sort((a, b) => b.path.length - a.path.length)[0] || null;
}
function currentPackage() {
  const p = S.active || S.selPath; if (!p || !S.packages) return null;
  return S.packages.packages.filter((x) => p.startsWith(x.path + "/")).sort((a, b) => b.path.length - a.path.length)[0] || null;
}
function buildCurrent() {
  const p = currentPackage();
  if (p) return buildPackages([p.name]);
  toast("No package selected", "Open a file inside a package first — building the whole workspace instead.");
  return buildAll();
}
function buildMenu(btn) {
  const cur = currentPackage();
  menuFor(btn, [
    { label: "Build workspace", icon: "hammer", kbd: "Ctrl B", action: buildAll },
    cur && { label: `Build ${cur.name}`, icon: "package", kbd: "Ctrl Shift B", action: () => buildPackages([cur.name]) },
    { label: "Build selected packages", icon: "list", action: pickBuildPackages },
    "-",
    { label: "Run tests", icon: "flask", action: () => startJob({ kind: "test" }) },
    { label: "Install dependencies (rosdep)", icon: "download", action: () => startJob({ kind: "rosdep" }) },
    { label: "Clean workspace", icon: "broom", danger: true, action: cleanWs },
  ]);
}
async function pickBuildPackages() {
  if (!S.packages) await loadPackages();
  const pk = S.packages?.packages || [];
  if (!pk.length) return toast("No packages", "Create a package first.");
  const body = document.createElement("div");
  body.innerHTML = pk.map((p) => `<label class="check"><input type="checkbox" value="${esc(p.name)}" ${currentPackage()?.name === p.name ? "checked" : ""}><span>${esc(p.name)}</span></label>`).join("");
  const v = await modal({ icon: "hammer", title: "Build packages", body, actions: [{ label: "Cancel", value: null }, { label: "Build", primary: true, icon: "hammer",
    run: async () => { const sel = $$("input:checked", body).map((i) => i.value); if (!sel.length) throw new Error("Select at least one package."); return sel; } }] });
  if (v) buildPackages(v);
}
async function cleanWs() {
  if (await confirmModal("Clean the workspace?", "Deletes the build/, install/ and log/ folders on the robot. Your source code in src/ is not touched. The next build will take longer.", { okLabel: "Clean", danger: true }))
    startJob({ kind: "clean" });
}

/* ---------- new package / node ---------- */
function choiceGroup(name, options, value) {
  return `<div class="choice-grid" data-choice="${name}">${options.map(([v, t, d]) => `<button type="button" class="choice ${v === value ? "on" : ""}" data-v="${v}"><b>${esc(t)}</b><span>${esc(d)}</span></button>`).join("")}</div>
    <input type="hidden" name="${name}" value="${value}">`;
}
function wireChoices(form, onChange) {
  $$("[data-choice]", form).forEach((g) => $$(".choice", g).forEach((c) => c.onclick = () => {
    $$(".choice", g).forEach((x) => x.classList.toggle("on", x === c));
    $(`input[name="${g.dataset.choice}"]`, form).value = c.dataset.v; onChange && onChange(g.dataset.choice, c.dataset.v);
  }));
}
function newPackage() {
  if (!S.connected) return;
  return formModal({
    title: "New ROS 2 package", subtitle: `Created in ${relPath((S.root || "~/ros2_ws") + "/src")}/`, icon: "package", submitLabel: "Create package", wide: true,
    fields: [
      { key: "package", label: "Package name", placeholder: "my_robot", hint: "Lowercase letters, digits and underscores, e.g. <code>line_follower</code>." },
      { type: "html", html: `<div class="fld"><span>Language</span>${choiceGroup("build_type", [["ament_python", "Python", "rclpy · fastest to start"], ["ament_cmake", "C++", "rclcpp · compiled, fast"]], "ament_python")}</div>` },
      { key: "dependencies", label: "Dependencies", value: "rclpy std_msgs", mono: true, hint: "Space separated. Common: <code>geometry_msgs sensor_msgs</code>." },
      { key: "node_name", label: "Create an example node named", optional: true, placeholder: "my_node" },
    ],
    extra: (form) => wireChoices(form, (_n, v) => {
      const dep = $("[name=dependencies]", form);
      dep.value = dep.value.split(/\s+/).filter((d) => d && d !== "rclpy" && d !== "rclcpp").concat([]).join(" ");
      dep.value = (v === "ament_python" ? "rclpy " : "rclcpp ") + dep.value;
    }),
    onSubmit: async (v) => {
      if (!/^[a-z][a-z0-9_]*$/.test(v.package)) throw new Error("Package name: start with a letter; use lowercase letters, digits and _.");
      if (v.node_name && !/^[a-z][a-z0-9_]*$/.test(v.node_name)) throw new Error("Node name: lowercase letters, digits and _.");
      const j = await startJob({ kind: "pkg_create", package: v.package, build_type: v.build_type, dependencies: v.dependencies, node_name: v.node_name, license: "Apache-2.0" });
      if (!j) throw new Error("Could not start.");
      S.pkgOpen.add(v.package); store.set("pkgOpen", [...S.pkgOpen]);
    },
  });
}
async function newNode(pkg) {
  if (!S.connected) return;
  if (!S.packages) await loadPackages();
  const pk = (S.packages?.packages || []).filter((p) => ["ament_python", "ament_cmake"].includes(p.build_type));
  if (!pk.length) { toast("Create a package first", "A node lives inside a package.", { actions: [{ label: "New package", run: newPackage }] }); return; }
  pkg = pkg || currentPackage() || pk[0];
  const tmplFor = (bt) => bt === "ament_python"
    ? [["publisher", "Publisher", "Sends messages on a timer"], ["subscriber", "Subscriber", "Reacts to messages"], ["service", "Service", "Answers requests"], ["blank", "Blank", "Timer + parameter"]]
    : [["publisher", "Publisher", "Sends messages on a timer"], ["subscriber", "Subscriber", "Reacts to messages"], ["blank", "Blank", "Timer loop"]];
  const v = await formModal({
    title: "New node", icon: "sparkle", submitLabel: "Create node", wide: true,
    subtitle: "Creates the source file and registers it so it can be built and run.",
    fields: [
      { key: "package", label: "Package", type: "select", options: pk.map((p) => [p.name, `${p.name}  (${p.build_type === "ament_python" ? "Python" : "C++"})`]), value: pkg.name },
      { key: "name", label: "Node name", placeholder: "my_publisher", hint: "Becomes the executable name: <code>ros2 run &lt;package&gt; &lt;name&gt;</code>" },
      { type: "html", html: `<div class="fld"><span>Template</span><div id="tmplBox"></div></div>` },
    ],
    extra: (form) => {
      const sel = $("[name=package]", form);
      const draw = () => { const p = pk.find((x) => x.name === sel.value); $("#tmplBox", form).innerHTML = choiceGroup("template", tmplFor(p.build_type), "publisher"); wireChoices(form); };
      sel.onchange = draw; draw();
    },
    onSubmit: async (vals) => {
      if (!/^[a-z][a-z0-9_]*$/.test(vals.name)) throw new Error("Node name: start with a letter; lowercase letters, digits and _.");
      const p = pk.find((x) => x.name === vals.package);
      const r = await post("/api/ws/new_node", { package: p.name, path: p.path, name: vals.name, template: vals.template, lang: p.build_type === "ament_python" ? "python" : "cpp" });
      await openFile(r.file); S.expanded.add(dirname(r.file)); loadTree(); S.fileIndex = null;
      toast(`Node ${vals.name} created`, (r.notes || []).join("\n") || "Build the package, then run it from the Packages panel.", { type: r.notes?.length ? "warn" : "success",
        actions: [{ label: `Build ${p.name}`, run: () => buildPackages([p.name]) }] });
    },
  });
  return v;
}

/* =====================================================================
   ROS inspector
   ===================================================================== */
let rosTimer = null;
async function loadRos(kind = S.rosKind, quiet = false) {
  if (!S.connected) return;
  const list = $("#rosList");
  if (!quiet && !S.ros[kind]) list.innerHTML = '<div class="empty-state"><span class="spinner"></span><div style="margin-top:8px">Asking ROS…</div></div>';
  $("#rosRefresh").innerHTML = '<span class="spinner" style="width:13px;height:13px"></span>';
  try { S.ros[kind] = (await api("/api/ros/list?" + qs({ kind }))).items; if (kind === S.rosKind) renderRos(); }
  catch (e) { if (kind === S.rosKind) list.innerHTML = `<div class="empty-state"><b>ROS did not answer</b>${esc(e.message)}</div>`; }
  finally { $("#rosRefresh").innerHTML = `<i>${icon("refresh")}</i>`; }
}
function renderRos() {
  const list = $("#rosList"), items = S.ros[S.rosKind] || [], q = $("#rosFilter").value.trim().toLowerCase();
  list.innerHTML = "";
  const shown = items.filter((it) => !q || it.name.toLowerCase().includes(q) || it.type.toLowerCase().includes(q));
  if (!shown.length) {
    list.innerHTML = `<div class="empty-state"><i>${icon("graph")}</i><b>${items.length ? "No match" : `Nothing running yet`}</b>${items.length ? "" : "This list shows what is running on the robot right now. Start a node with ▶ in the Packages panel, then click refresh."}</div>`;
  }
  const ico = { nodes: "node", topics: "topic", services: "service" }[S.rosKind];
  if (shown.length) {
    const tip = document.createElement("div"); tip.className = "list-tip";
    tip.textContent = { nodes: "Programs running right now. Click one to learn more.", topics: "Channels where nodes exchange messages. Click one, then “Watch messages”.", services: "Things you can ask nodes to do. Click one, then “Call it”." }[S.rosKind];
    list.appendChild(tip);
  }
  for (const it of shown) {
    const d = document.createElement("div");
    d.className = "li" + (S.rosSel && S.rosSel.name === it.name && S.rosSel.kind === S.rosKind ? " sel" : "");
    d.innerHTML = `${ic(ico)}<div class="t"><b></b>${it.type ? "<span></span>" : ""}</div>`;
    $("b", d).textContent = it.name; if (it.type) $(".t span", d).textContent = it.type;
    d.onclick = () => { S.rosSel = Object.assign({ kind: S.rosKind }, it); renderRos(); renderRosDetail(); };
    d.ondblclick = () => rosPrimary(S.rosSel);
    list.appendChild(d);
  }
  renderRosDetail();
}
function rosPrimary(sel) {
  if (!sel) return;
  if (sel.kind === "topics") startJob({ kind: "echo", topic: sel.name });
  else if (sel.kind === "nodes") startJob({ kind: "node_info", node: sel.name });
  else callService(sel);
}
function renderRosDetail() {
  const box = $("#rosDetail"), sel = S.rosSel;
  if (!sel || sel.kind !== S.rosKind) { box.hidden = true; return; }
  box.hidden = false;
  const btn = (a, ic_, label, primary) => `<button class="btn sm ${primary ? "primary" : ""}" data-a="${a}"><i>${icon(ic_)}</i>${label}</button>`;
  const acts = {
    topics: btn("echo", "list", "Watch messages", true) + btn("pub", "send", "Send a message…") + btn("hz", "activity", "How often?") + btn("topic_info", "info", "Who uses it?"),
    nodes: btn("node_info", "info", "What does it do?", true) + btn("params", "params", "Its settings"),
    services: btn("call", "send", "Call it…", true),
  }[sel.kind];
  const explain = { topics: "A topic is a named channel. Nodes send (publish) messages to it and others listen (subscribe).", nodes: "A node is one running ROS program.", services: "A service answers requests: you ask, it does something and replies." }[sel.kind];
  box.innerHTML = `<h4></h4><div class="sub"></div><div class="explain"></div><div class="acts">${acts}</div>`;
  $(".explain", box).textContent = explain;
  $("h4", box).textContent = sel.name; $(".sub", box).textContent = sel.type || (sel.kind === "nodes" ? "node" : "");
  $$("[data-a]", box).forEach((b) => b.onclick = () => {
    const a = b.dataset.a;
    if (a === "pub") return publishTopic(sel);
    if (a === "call") return callService(sel);
    startJob({ kind: a, topic: sel.name, node: sel.name });
  });
}
async function interfaceTemplate(type) {
  try { const r = await api("/api/ros/interface?" + qs({ type })); return r; } catch (e) { return { proto: "", definition: "" }; }
}
async function publishTopic(sel = {}) {
  const type = (sel.type || "").split(",")[0].trim();
  await formModal({
    title: "Publish a message", icon: "send", submitLabel: "Publish", submitIcon: "send", wide: true,
    fields: [
      { type: "html", html: '<div class="grid-2" id="pubTop"></div>' },
      { key: "data", label: "Message (YAML)", type: "textarea", rows: 8, value: "", hint: "Edit the values. Example for std_msgs/msg/String: <code>{data: 'hello'}</code>" },
      { key: "rate", label: "How often", type: "select", options: [["", "Once"], ["1", "1 time per second"], ["5", "5 times per second"], ["10", "10 times per second"], ["30", "30 times per second"]] },
    ],
    extra: async (form) => {
      const top = $("#pubTop", form);
      top.innerHTML = `<label class="fld"><span>Topic</span><input name="topic" class="mono"></label><label class="fld"><span>Message type</span><input name="type" class="mono" placeholder="std_msgs/msg/String"></label>`;
      $("[name=topic]", top).value = sel.name || "/my_topic"; $("[name=type]", top).value = type;
      const ta = $("[name=data]", form);
      const load = async () => { const t = $("[name=type]", top).value.trim(); if (!t) return; ta.placeholder = "loading template…"; const r = await interfaceTemplate(t); if (r.proto) ta.value = r.proto; ta.placeholder = ""; };
      $("[name=type]", top).addEventListener("change", load);
      if (type) load();
    },
    onSubmit: async (v) => {
      if (!v.topic || !v.type) throw new Error("Enter the topic and its message type.");
      await startJob({ kind: "pub", topic: v.topic, type: v.type, data: v.data, rate: v.rate || null });
    },
  });
}
async function callService(sel = {}) {
  const type = (sel.type || "").split(",")[0].trim();
  await formModal({
    title: "Call a service", icon: "send", submitLabel: "Call", submitIcon: "send", wide: true,
    fields: [
      { type: "html", html: '<div class="grid-2" id="callTop"></div>' },
      { key: "data", label: "Request (YAML)", type: "textarea", rows: 8, value: "" },
    ],
    extra: async (form) => {
      const top = $("#callTop", form);
      top.innerHTML = `<label class="fld"><span>Service</span><input name="service" class="mono"></label><label class="fld"><span>Service type</span><input name="type" class="mono" placeholder="std_srvs/srv/Trigger"></label>`;
      $("[name=service]", top).value = sel.name || ""; $("[name=type]", top).value = type;
      const ta = $("[name=data]", form);
      const load = async () => { const t = $("[name=type]", top).value.trim(); if (!t) return; const r = await interfaceTemplate(t); ta.value = r.proto || "{}"; };
      $("[name=type]", top).addEventListener("change", load);
      if (type) load();
    },
    onSubmit: async (v) => {
      if (!v.service || !v.type) throw new Error("Enter the service and its type.");
      await startJob({ kind: "call", service: v.service, type: v.type, data: v.data });
    },
  });
}

/* =====================================================================
   Search in files
   ===================================================================== */
async function grep() {
  const q = $("#grepInput").value.trim(), box = $("#grepResults");
  if (!q) { box.innerHTML = ""; return; }
  box.innerHTML = '<div class="empty-state"><span class="spinner"></span></div>';
  try {
    const r = await api("/api/fs/grep?" + qs({ q, case: S.grepCase ? 1 : 0 }));
    box.innerHTML = "";
    if (!r.hits.length) { box.innerHTML = `<div class="empty-state"><b>No results</b>Build/install/log folders are not searched.</div>`; return; }
    const byFile = new Map(); r.hits.forEach((h) => { if (!byFile.has(h.path)) byFile.set(h.path, []); byFile.get(h.path).push(h); });
    const re = new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), S.grepCase ? "g" : "gi");
    for (const [path, hits] of byFile) {
      const f = document.createElement("div"); f.className = "grep-file";
      f.innerHTML = `${fileIconHtml(basename(path))}${esc(basename(path))}<span></span>`; $("span:last-child", f).textContent = relPath(dirname(path));
      box.appendChild(f);
      for (const h of hits) {
        const d = document.createElement("div"); d.className = "grep-hit";
        const t = h.text.trim();
        d.innerHTML = `<em>${h.line}</em><span>${esc(t).replace(new RegExp(esc(q).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), S.grepCase ? "g" : "gi"), (x) => `<mark>${x}</mark>`)}</span>`;
        d.onclick = () => openFile(path, h.line);
        box.appendChild(d);
      }
    }
    void re;
  } catch (e) { box.innerHTML = ""; toastErr(e); }
}

/* =====================================================================
   Computer: load, temperature, tools
   ===================================================================== */
async function pollStats() {
  if (!S.connected || document.hidden) return; const no = autoNo;
  try { S.stats = await api("/api/board/stats"); } catch (e) { return; }
  if ("autostart_running" in S.stats) setAuto(S.stats.autostart_running, no);
  updateStatusBar();
  if (S.view === "board" && !$("#workbench").classList.contains("noside")) renderBoardView();
}
function pct(a, b) { return b ? Math.round((100 * a) / b) : 0; }
function statCard(iconName, label, value, unit, barPct) {
  const cls = barPct >= 90 ? "bad" : barPct >= 75 ? "warn" : "";
  return `<div class="stat"><div class="lbl"><i>${icon(iconName)}</i>${esc(label)}</div><div class="val">${value}<small>${unit || ""}</small></div>${barPct != null ? `<div class="bar"><div class="${cls}" style="width:${Math.min(100, barPct)}%"></div></div>` : ""}</div>`;
}
function renderBoardView() {
  const box = $("#boardView"), st = S.stats, i = S.info;
  if (!S.connected) { box.innerHTML = '<div class="empty-state">Not connected</div>'; return; }
  let html = "";
  if (st) {
    const memUsed = st.mem_total - st.mem_avail, gb = (n) => (n / 1073741824).toFixed(1);
    const tempPct = st.temp != null ? Math.max(0, Math.min(100, ((st.temp - 30) / 55) * 100)) : null;
    html += `<div class="stat-grid">
      ${statCard("cpu", "CPU", st.cpu != null ? Math.round(st.cpu) : "…", "%", st.cpu)}
      ${statCard("thermo", "Temperature", st.temp != null ? st.temp.toFixed(0) : "—", "°C", tempPct)}
      ${statCard("memory", "Memory", gb(memUsed), ` / ${gb(st.mem_total)} GB`, pct(memUsed, st.mem_total))}
      ${statCard("disk", "Disk", gb(st.disk_used), ` / ${gb(st.disk_total)} GB`, pct(st.disk_used, st.disk_total))}
      ${statCard("activity", "Load (1 min)", st.load[0]?.toFixed(2) ?? "—", ` / ${st.cpus} cores`, pct(st.load[0] || 0, st.cpus))}
      ${statCard("clock", "Up for", fmtDur(st.uptime), "", null)}
    </div>`;
    if (st.swap_total === 0 && st.mem_total < 6e9) html += `<div class="pkg-hint" style="padding:0 2px 12px">${ic("info", "ic", "width:13px;height:13px;vertical-align:-2px;color:var(--warn)")} No swap on the robot: large C++ builds can run out of memory. Keep build workers at 1–2.</div>`;
  } else html += '<div class="empty-state"><span class="spinner"></span></div>';
  const rows = [["Model", i.model], ["System", i.os], ["Arch", i.arch], ["Hostname", i.hostname], ["Address", (st?.ips || []).join(", ") || i.host],
    ["ROS 2", (i.ros_distros || []).join(", ") || "not found in /opt/ros"], ["Workspace", S.root || S.board?.ws], ["Login", i.key_auth ? "SSH key (passwordless)" : "password"]];
  html += `<div class="h-sub">About</div><div class="kv">${rows.filter((r) => r[1]).map(([k, v]) => `<div><span>${esc(k)}</span><span>${esc(v)}</span></div>`).join("")}</div>`;
  const noRos = !(i.ros_distros || []).length;
  html += `<div class="h-sub">Tools</div><div class="tool-list">
    ${noRos ? `<button class="tool" data-t="install"><i style="color:var(--warn)">${icon("download")}</i><div><b>Install ROS 2 on the robot</b><span>ROS 2 was not found. One click installs it (needs internet)</span></div></button>` : ""}
    ${!i.key_auth ? `<button class="tool" data-t="key"><i>${icon("key")}</i><div><b>Set up passwordless login</b><span>Never type the password again (SSH key)</span></div></button>` : ""}
    <button class="tool" data-t="hardware"><i>${icon("usb")}</i><div><b>Setup and connected devices</b><span>Check the setup, find sensors and microcontrollers</span></div></button>
    <button class="tool" data-t="settings"><i>${icon("gear")}</i><div><b>ROS and code editor</b><span>ROS version, workspace, build workers, domain ID</span></div></button>
    <button class="tool" data-t="rosdep"><i>${icon("download")}</i><div><b>Install package dependencies</b><span>rosdep install for everything in src/</span></div></button>
    <button class="tool" data-t="doctor"><i>${icon("doctor")}</i><div><b>Check ROS setup</b><span>ros2 doctor report</span></div></button>
    <button class="tool" data-t="clean"><i>${icon("broom")}</i><div><b>Clean workspace</b><span>Remove build/, install/, log/</span></div></button>
  </div>
  <div class="h-sub">Power</div><div class="tool-list">
    <button class="tool danger" data-t="reboot"><i>${icon("refresh")}</i><div><b>Restart the robot</b><span>It may ask for your password</span></div></button>
    <button class="tool danger" data-t="poweroff"><i>${icon("power")}</i><div><b>Switch the robot off</b><span>Safe to unplug after the LED stops blinking</span></div></button>
  </div>`;
  box.innerHTML = html;
  $$("[data-t]", box).forEach((b) => b.onclick = () => ({
    key: setupKey, settings: openSettings, install: () => installRos(), hardware: () => showView("hardware"), rosdep: () => startJob({ kind: "rosdep" }), doctor: () => startJob({ kind: "doctor" }), clean: cleanWs,
    reboot: () => power("reboot"), poweroff: () => power("poweroff"),
  })[b.dataset.t]());
}
async function power(action) {
  const ok = await confirmModal(action === "reboot" ? `Restart ${robotLabel()}?` : `Switch ${robotLabel()} off?`,
    (action === "reboot" ? "It comes back in about a minute, and the app connects again by itself." : "To start it again, unplug it and plug it in.") +
    " Everything that runs on it stops.", { okLabel: action === "reboot" ? "Restart" : "Switch off", danger: true });
  if (!ok) return;
  try { await post("/api/board/power", { action }); showPanel("output"); if (screenNow() === "tools") setTimeout(() => jobX.term.focus(), 200); } catch (e) { toastErr(e); }
}
async function setupKey() {
  try {
    const r = await post("/api/install_key");
    S.info.key_auth = true;
    toast("Passwordless login is set up", `Your key (${r.key}) was added to the robot. Next time it connects without a password.`, { type: "success" });
    await loadConfig(); if (S.view === "board") renderBoardView();
  } catch (e) { toastErr(e, "Could not set up the key"); }
}

/* =====================================================================
   Status bar
   ===================================================================== */
function updateStatusBar() {
  const conn = $("#sbConn");
  $(".dot", conn).className = "dot " + (S.connected ? "on" : S.retrying ? "wait" : "");
  $("span:last-child", conn).textContent = S.connected ? S.board?.name || S.info.host : S.retrying ? "Reconnecting" : "Not connected"; conn.title = S.connected ? `${S.info.user}@${S.info.host}${S.info.model ? ", " + S.info.model : ""}` : "";
  const d = rosDistro();
  $("#sbDistro").textContent = d ? `ROS 2 ${cap(d)}${S.board?.domain_id ? " · domain " + S.board.domain_id : ""}` : "";
  const running = [...S.jobs.values()].filter((j) => j.status === "running").length;
  $("#sbJobs").innerHTML = running ? `<span class="spinner"></span>${running} running` : "";
  const probs = allProblems(), errs = probs.filter((p) => p.severity === "error").length, warns = probs.length - errs;
  $("#sbProblems").innerHTML = probs.length ? `${errs ? ic("alert", "ic", "color:var(--bad)") + errs : ""} ${warns ? ic("warn", "ic", "color:var(--warn)") + warns : ""} ${probs.length === 1 ? "problem" : "problems"}` : "";
  const st = S.stats;
  if (st && S.connected) {
    $("#sbCpu").textContent = `Load ${st.cpu != null ? Math.round(st.cpu) : "…"} %`;
    const t = st.temp;
    $("#sbTemp").textContent = t != null ? `${t.toFixed(0)} °C` : "";
    $("#sbTemp").className = "sb-item" + (t >= 80 ? " crit" : t >= 70 ? " hot" : "");
    const used = st.mem_total - st.mem_avail;
    $("#sbMem").textContent = `Memory ${(used / 1073741824).toFixed(1)} of ${(st.mem_total / 1073741824).toFixed(1)} GB`;
    $("#sbMem").className = "sb-item" + (pct(used, st.mem_total) > 90 ? " crit" : "");
  } else { $("#sbCpu").innerHTML = ""; $("#sbTemp").innerHTML = ""; $("#sbMem").innerHTML = ""; }
}

/* =====================================================================
   Settings
   ===================================================================== */
async function openSettings() {
  const b = S.board || {}, distros = S.info.ros_distros || [];
  const v = await formModal({
    title: "ROS and code editor", icon: "gear", submitLabel: "Save", wide: true,
    fields: [
      { type: "html", html: `<div class="h-sub">This robot</div>` },
      { key: "name", label: "Name", value: b.name },
      { key: "ros_setup", label: "ROS setup file", value: b.ros_setup, mono: true, list: distros.map((d) => `/opt/ros/${d}/setup.bash`),
        hint: distros.length ? `Found on the robot: ${distros.map((d) => `<code>${esc(d)}</code>`).join(" ")}` : "No ROS found in /opt/ros on the robot." },
      { key: "ws", label: "Workspace folder", value: b.ws, mono: true, hint: "Where your packages live (<code>src/</code>) and colcon builds." },
      { type: "html", html: '<div class="grid-2" id="setGrid"></div>' },
      { key: "colcon_args", label: "Extra colcon build arguments", optional: true, value: b.colcon_args, mono: true, placeholder: "--cmake-args -DCMAKE_BUILD_TYPE=Release" },
      { type: "html", html: `<div class="h-sub" style="margin-top:8px">Editor</div>` },
      { key: "fontSize", label: "Font size", type: "select", options: ["11", "12", "13", "14", "15", "16", "18", "20"], value: String(S.ui.fontSize || 13) },
      { key: "autoSave", label: "Save all files automatically before building", type: "checkbox", value: S.ui.autoSave !== false },
      { key: "wordWrap", label: "Wrap long lines", type: "checkbox", value: !!S.ui.wordWrap },
      { key: "minimap", label: "Show minimap", type: "checkbox", value: !!S.ui.minimap },
    ],
    extra: (form) => {
      $("#setGrid", form).innerHTML = `<label class="fld"><span>Build workers</span><select name="workers">${[1, 2, 3, 4, 6].map((n) => `<option ${+b.workers === n ? "selected" : ""}>${n}</option>`).join("")}</select>
          <div class="hint">Parallel compile jobs. Use 1–2 on the N2 (4 GB RAM).</div></label>
        <label class="fld"><span>ROS_DOMAIN_ID <em>(optional)</em></span><input name="domain_id" value="${esc(b.domain_id || "")}" placeholder="0" inputmode="numeric">
          <div class="hint">Only needed if several robots share your network.</div></label>`;
    },
    onSubmit: async (vals) => {
      const nb = await post("/api/boards", Object.assign({}, b, { name: vals.name, ros_setup: vals.ros_setup, ws: vals.ws, workers: +vals.workers, domain_id: vals.domain_id, colcon_args: vals.colcon_args }));
      const wsChanged = nb.ws !== b.ws;
      S.board = nb;
      S.ui = Object.assign(S.ui, { fontSize: +vals.fontSize, autoSave: vals.autoSave, wordWrap: vals.wordWrap, minimap: vals.minimap });
      await post("/api/ui", S.ui);
      applyEditorPrefs(); updateChip(); updateStatusBar();
      if (wsChanged) { S.root = null; S.packages = null; loadTree(); loadPackages(); }
    },
  });
  return v;
}
function showHelp() {
  modal({ icon: "help", title: "Keys for the tools", wide: true, body: `<div class="shortcuts">${SHORTCUTS.map(([k, d]) => `<div><span>${esc(d)}</span><kbd>${esc(k)}</kbd></div>`).join("")}</div>
    <p class="muted small" style="margin-top:16px">In the desktop window: <kbd>F11</kbd> full screen, <kbd>Ctrl +</kbd>/<kbd>Ctrl -</kbd> zoom.</p>`, actions: [{ label: "Close", primary: true, value: true }] });
}

/* =====================================================================
   Command palette
   ===================================================================== */
function commands() {
  const cur = currentPackage();
  return [
    { label: "Back to the program", icon: "blocks", run: () => showScreen("program") },
    { label: "Start here: guided tour and examples", icon: "school", run: () => openGuide() },
    { label: "Create an example project", icon: "school", run: () => openGuide("examples") },
    { label: "Install ROS 2 on the robot", icon: "download", run: () => installRos() },
    { label: "New launch file", icon: "rocket", run: () => newLaunch() },
    { label: "Build workspace", icon: "hammer", kbd: "Ctrl B", run: buildAll },
    cur && { label: `Build package ${cur.name}`, icon: "hammer", kbd: "Ctrl Shift B", run: () => buildPackages([cur.name]) },
    { label: "Build selected packages", icon: "hammer", run: pickBuildPackages },
    { label: "Run a node or launch file", icon: "play", kbd: "F5", run: runPicker },
    { label: "Stop everything", icon: "stop", kbd: "Shift F5", run: stopAll },
    { label: "Run tests", icon: "flask", run: () => startJob({ kind: "test" }) },
    { label: "Run a shell command", icon: "terminal", run: customCommand },
    { label: "New package", icon: "package", run: newPackage },
    { label: "New node", icon: "sparkle", run: () => newNode() },
    { label: "New file", icon: "filePlus", run: () => newEntry("newfile") },
    { label: "New folder", icon: "folderPlus", run: () => newEntry("mkdir") },
    { label: "Upload files", icon: "upload", run: () => pickUpload() },
    { label: "Save all files", icon: "save", run: () => saveAll() },
    { label: "New terminal", icon: "terminal", run: () => newTerminal() },
    { label: "Publish to a topic", icon: "send", run: () => publishTopic() },
    { label: "Call a service", icon: "send", run: () => callService() },
    { label: "Show running nodes", icon: "graph", run: () => { S.rosKind = "nodes"; syncRosSeg(); showView("ros"); loadRos(); } },
    { label: "Show topics", icon: "topic", run: () => { S.rosKind = "topics"; syncRosSeg(); showView("ros"); loadRos(); } },
    { label: "Find in files", icon: "search", kbd: "Ctrl Shift F", run: () => showView("search") },
    { label: "Install dependencies (rosdep)", icon: "download", run: () => startJob({ kind: "rosdep" }) },
    { label: "Clean workspace", icon: "broom", run: cleanWs },
    { label: "Check ROS setup (ros2 doctor)", icon: "doctor", run: () => startJob({ kind: "doctor" }) },
    !S.info.key_auth && { label: "Set up passwordless login", icon: "key", run: setupKey },
    { label: "Load, temperature, memory", icon: "cpu", run: () => showView("board") },
    { label: "Hardware: devices and sensors", icon: "usb", run: () => showView("hardware") },
    { label: "Check the setup", icon: "wrench", run: () => runBoardCheck({ popup: true, force: true }) },
    { label: "Install micro-ROS on a microcontroller", icon: "cpu", run: () => pickMicrocontroller() },
    { label: "ROS and code editor", icon: "gear", run: openSettings },
    { label: "Show or hide the terminal", icon: "terminal", kbd: "Ctrl `", run: togglePanel },
    { label: "Refresh packages", icon: "refresh", run: () => { S.packages = null; loadPackages(); } },
    { label: "Keys for the tools", icon: "help", run: showHelp },
    { label: "Disconnect", icon: "logout", run: () => disconnect() },
  ].filter(Boolean);
}
async function fileIndex() {
  if (S.fileIndex && Date.now() - S.fileIndex.t < 60000) return S.fileIndex.files;
  const r = await api("/api/fs/find");
  S.fileIndex = { t: Date.now(), files: r.files };
  return r.files;
}
function openPalette(initial = "") {
  if (!S.connected) return;
  let files = null; const filesP = fileIndex().then((f) => (files = f)).catch(() => (files = []));
  const qp = quickPick({
    placeholder: "Type a file name, or > for commands", initial,
    foot: "<span><kbd>↑↓</kbd> move</span><span><kbd>Enter</kbd> open</span><span><kbd>&gt;</kbd> commands</span>",
    getItems: async (q) => {
      if (q.startsWith(">")) return rankItems(commands(), q.slice(1).trim()).map((c) => Object.assign({ group: q.length > 1 ? undefined : "Commands" }, c));
      if (files === null) { await filesP; }
      const recent = [...S.files.keys()].reverse();
      const fitems = (files || []).map((p) => ({ label: relPath(p), path: p, icon: fileIcon(basename(p)).icon, iconColor: fileIcon(basename(p)).color, run: () => openFile(p) }));
      if (!q) {
        const rec = recent.map((p) => ({ label: relPath(p), path: p, icon: fileIcon(basename(p)).icon, iconColor: fileIcon(basename(p)).color, group: "Open files", run: () => activate(p) }));
        const cmds = commands().slice(0, 6).map((c) => Object.assign({ group: "Commands" }, c));
        return rec.concat(cmds, fitems.slice(0, 40).map((x) => Object.assign(x, { group: "Workspace files" })));
      }
      const r = rankItems(fitems, q, (x) => x.label).slice(0, 80);
      r.forEach((x) => { x.detail = ""; });
      return r;
    },
  });
  filesP.then(() => qp.refresh());
}
function syncRosSeg() { $$("#rosSeg button").forEach((b) => b.classList.toggle("on", b.dataset.kind === S.rosKind)); }

/* =====================================================================
   Wiring
   ===================================================================== */
function initIDE() {
  hydrateIcons();
  initSashes();
  initJobs();
  $$("#activity [data-view]").forEach((b) => b.onclick = () => showView(b.dataset.view, true));
  $$(".panel-tabs > button").forEach((b) => b.onclick = () => showPanel(b.dataset.panel));
  $("#panelHide").onclick = togglePanel;
  $("#panelMax").onclick = () => { const c = $("#center"); c.classList.toggle("maxpanel"); $("#panelMax").innerHTML = `<i>${icon(c.classList.contains("maxpanel") ? "minimize" : "maximize")}</i>`; setTimeout(fitAll, 20); };
  $("#termNew").onclick = () => newTerminal();
  // toolbar
  $("#tbBuild").onclick = buildAll;
  $("#tbBuildMenu").onclick = (e) => buildMenu(e.currentTarget);
  $("#tbRun").onclick = runPicker;
  // files
  $("#fNewFile").onclick = () => newEntry("newfile");
  $("#fNewDir").onclick = () => newEntry("mkdir");
  $("#fUpload").onclick = () => pickUpload();
  $("#fRefresh").onclick = () => { S.fileIndex = null; loadTree(); };
  $("#fCollapse").onclick = () => { S.expanded.clear(); saveExpanded(); loadTree(); };
  $("#uploadInput").onchange = (e) => uploadFiles([...e.target.files], uploadDir || targetDir());
  const tree = $("#tree");
  tree.addEventListener("dragover", (e) => { if ([...e.dataTransfer.types].includes("Files")) { e.preventDefault(); tree.classList.add("dragover"); } });
  tree.addEventListener("dragleave", (e) => { if (!tree.contains(e.relatedTarget)) tree.classList.remove("dragover"); });
  tree.addEventListener("drop", (e) => {
    e.preventDefault(); tree.classList.remove("dragover");
    const row = e.target.closest(".node"); const dir = row ? (row.dataset.dir ? row.dataset.path : dirname(row.dataset.path)) : S.root;
    uploadFiles([...e.dataTransfer.files], dir);
  });
  tree.addEventListener("contextmenu", (e) => { if (e.target === tree) { e.preventDefault(); S.selPath = null; showMenu(e.clientX, e.clientY, [
    { label: "New file", icon: "filePlus", action: () => newEntry("newfile", S.root) }, { label: "New folder", icon: "folderPlus", action: () => newEntry("mkdir", S.root) },
    { label: "Upload files", icon: "upload", action: () => pickUpload(S.root) }, { label: "Refresh", icon: "refresh", action: loadTree }]); } });
  // packages
  $("#pRefresh").onclick = () => loadPackages();
  $("#pNewPkg").onclick = newPackage;
  $("#pNewNode").onclick = () => newNode();
  // ros
  $$("#rosSeg button").forEach((b) => b.onclick = () => { S.rosKind = b.dataset.kind; syncRosSeg(); S.rosSel = null; renderRos(); if (!S.ros[S.rosKind]) loadRos(); });
  $("#rosRefresh").onclick = () => loadRos();
  $("#rosFilter").oninput = renderRos;
  $("#rosAuto").onchange = (e) => { clearInterval(rosTimer); if (e.target.checked) { loadRos(); rosTimer = setInterval(() => { if (S.view === "ros" && S.connected && !document.hidden) loadRos(S.rosKind, true); }, 5000); } };
  // search
  $("#grepInput").onkeydown = (e) => { if (e.key === "Enter") grep(); };
  $("#grepCase").onclick = () => { S.grepCase = !S.grepCase; $("#grepCase").classList.toggle("on", S.grepCase); grep(); };
  // board
  $("#bRefresh").onclick = () => pollStats();
  // status bar
  $("#sbJobs").onclick = () => showPanel("output");
  $("#sbProblems").onclick = () => showPanel("problems");
  ["#sbCpu", "#sbTemp", "#sbMem"].forEach((s) => $(s).onclick = () => showView("board"));
  $("#sbConn").onclick = () => showView("board");
  // keep terminals sized
  new ResizeObserver(() => { clearTimeout(fitAll._r); fitAll._r = setTimeout(fitAll, 30); }).observe($("#panel"));
  renderTermTabs(); renderProblems(); updateStatusBar();
}

/** Keys of the Tools screen, called by the key handler in shell.js before the code editor sees them. Returns what to do, or nothing. */
function toolsKey(e, k, ctrl) {
  if (e.key === "F5") return runAgain;
  if (ctrl && !e.altKey && (e.key === "`" || e.code === "Backquote")) return togglePanel;      // AltGr is Ctrl and Alt on Windows
  if (ctrl && !e.altKey && e.shiftKey) return { p: () => openPalette(">"), b: buildCurrent, f: () => showView("search"), e: () => showView("files") }[k];
  if (ctrl && !e.altKey && !e.target.closest?.(".xterm")) return { s: saveActive, p: () => openPalette(""), b: buildAll }[k];
}
window.addEventListener("beforeunload", (e) => { if ([...S.files.values()].some((f) => f.dirty)) { e.preventDefault(); e.returnValue = ""; } });
/* used by the desktop window to warn before quitting */
window.studioQuitInfo = () => (typeof BK !== "undefined" && BK.saveTimer && saveProgram(), [[...S.files.values()].filter((f) => f.dirty).length, [...S.jobs.values()].filter((j) => j.status === "running").length]);

/* =====================================================================
   Boot
   ===================================================================== */
const showNow = () => document.documentElement.classList.remove("boot");
setTimeout(showNow, 400);      // even when the server is slow
(async () => {
  if (document.readyState === "loading") await new Promise((r) => document.addEventListener("DOMContentLoaded", r));
  hydrateIcons(); initShell(); connectEvents();
  try { await loadConfig(); S.ready = true; } catch (e) { toastErr(e); }
  showNow(); showScreen("home");
  if (S.cfg.hint === "xcb_cursor") toast("Running in your web browser", "For the desktop window install one small library, then restart the app:\nsudo apt install libxcb-cursor0", { timeout: 0 });
  if (S.cfg.hint === "no_window") toast("Running in your web browser", "The desktop window is not installed. To add it, run install.ps1 in the folder of the app.", { timeout: 0 });
  if (S.cfg.hint === "old_qt" && !store.get("oldQtHint", false)) {
    store.set("oldQtHint", true);
    toast("Running in your web browser", "This system's built-in window engine is too old for the editor. For the desktop window, run once in a terminal:\nodroid-ros-studio --install-window", { timeout: 0 });
  }
  try { const st = await api("/api/status"); if (!S.connected || st.connected) applyStatus(st); if (S.connected) enterIDE(); } catch (e) {}
  S.booted = true;
  if (evWs?.readyState === 1) started(); else document.addEventListener("studio:events", started, { once: true });      // before that, the results of a search would get lost
})();
