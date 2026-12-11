// Hub Design: the designer's edit lane. Edits from the canvas carry `lane: <design path>` in /api/send; with hub.json
// design_lane on, the core gives them at once to that design's own executor (a busy one gets them mid-turn) and does not
// wait for the designer's turn. Off, or a hub without lanes - the field is ignored and the edit goes to the designer as before.
// The banner asks once: "Yes" writes design_lane.designer through the settings whitelist; when the hub refuses, the banner shows
// the hub's own words and where to set it by hand (the plugin does not ask a session to edit hub.json around the refusal);
// "No" is remembered in this browser and never asked again.
import { makeT } from "./i18n.js";

export const KEY = "design_lane.designer";
export const KEYS = ["design_lane.ux-ui-designer", KEY];   // the lane is keyed by the designer's session name: the renamed one first (peers.MAIN_DESIGNERS)
export const NAME = "hd-edits";          // the lane sessions: hd-edits, hd-edits-2, ...
export const NO_KEY = "hub-design:lane-no";

export const STR = {
  en: {
    ask: "For the designer to work properly, edits need their own lane: edits from the canvas go at once to a separate executor and do not wait in the queue. Turn it on?",
    yes: "Yes",
    no: "No",
    failed: "The hub did not let the plugin turn it on: {err}. Set it yourself: in hub.json add \"design_lane\": {\"{author}\": \"{name}\"} (Settings key {key}), then press Yes again.",
  },
  ru: {
    ask: "Для нормальной работы дизайнера нужна отдельная линия правок: правки с холста сразу уходят отдельному исполнителю, не ждут очередь. Включить?",
    yes: "Да",
    no: "Нет",
    failed: "Хаб не дал плагину включить это: {err}. Включите сами: в hub.json добавьте \"design_lane\": {\"{author}\": \"{name}\"} (ключ настроек {key}), затем нажмите «Да» ещё раз.",
  },
};
export const t = makeT(STR);

// the settings row of the hub snapshot: null - this hub has no edit lanes (an older core), do not ask
export const row = (snap) => { const rs = (snap && snap.settings) || []; return KEYS.map((k) => rs.find((r) => r.key === k)).find(Boolean) || null; };
const keyOf = (snap) => (row(snap) || {}).key || KEY;
export const isOn = (snap) => !!String((row(snap) || {}).value || "").trim();

// the banner shows when the hub knows lanes, the lane is off and the owner has not said "No" here
export function wanted(snap, store) {
  const r = row(snap);
  if (!r || isOn(snap)) return false;
  try { return store.getItem(NO_KEY) !== "1"; } catch { return true; }
}

// the lane of an edit: the design it is about (pins - their file, canvas edits - the design in focus)
export const laneOf = (path) => (typeof path === "string" && path.trim() ? path : undefined);
export const withLane = (body, path) => (laneOf(path) ? { ...body, lane: path } : body);

// the hub's refusal as a line of words (the answer may carry an object)
const refusal = (e) => String((e && typeof e === "object" ? e.message || e.error || JSON.stringify(e) : e) || "").trim() || "?";

// hub: the Plugin API; store - localStorage
export function createLaneAsk({ hub, store = globalThis.localStorage }) {
  const el = hub.el;
  const S = { busy: false, err: "", key: KEY, on: false, sig: "" };   // err: the hub's refusal in its words (empty - none), key: the setting it was about
  const node = el("div", "hdd-need hd-lane");
  node.hidden = true;

  function paint(snap = hub.snapshot()) {
    const show = !S.on && wanted(snap, store);   // on: written, the next snapshot will say so
    const sig = JSON.stringify([show, S.busy, S.err, S.key, t("ask")]);
    if (sig === S.sig) return;
    S.sig = sig;
    node.hidden = !show;
    if (!show) return node.replaceChildren();
    const r = el("div", "hdd-need-row");
    r.append(el("span", "hdd-need-t", S.err ? t("failed", { err: S.err, name: NAME, key: S.key, author: S.key.slice("design_lane.".length) }) : t("ask")));
    for (const id of ["yes", "no"]) {   // after a refusal "Yes" is the retry
      const b = el("button", "hdd-need-b", t(id));
      b.type = "button";
      b.dataset.lane = id;
      b.disabled = S.busy;
      b.addEventListener("click", () => answer(id));
      r.append(b);
    }
    node.replaceChildren(r);
  }

  async function answer(id) {
    if (S.busy) return;
    if (id === "no") {
      try { store.setItem(NO_KEY, "1"); } catch { /* storage is full: asked again next time */ }
      return paint();
    }
    S.busy = true;
    paint();
    S.key = keyOf(hub.snapshot());
    const r = await hub.post("/api/settings/set", { key: S.key, value: NAME });
    if (!(r && r.error)) { S.on = true; S.err = ""; }
    else S.err = refusal(r.error);   // the whitelist said no (an old core, a locked setting): say it on the page; nobody is asked to go around it
    S.busy = false;
    paint();
  }

  return { node, paint, answer, state: S };
}
