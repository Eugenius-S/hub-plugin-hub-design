// The UX/UI designer renamed to ux-ui-designer: it is the main designer when the hub has it, the old designer otherwise (the same rule as peers.main_designer)
import { test } from "node:test";
import assert from "node:assert/strict";
import { MAIN_DESIGNERS, isDesigner, lacking, mainDesigner } from "../lib.js";
import { KEY, NAME, createLaneAsk, row } from "../lane.js";

test("mainDesigner: ux-ui-designer if the hub has it, else designer, else none", () => {
  assert.deepEqual(MAIN_DESIGNERS, ["ux-ui-designer", "designer"]);
  assert.equal(mainDesigner(["writer", "designer", "ux-ui-designer"]), "ux-ui-designer");
  assert.equal(mainDesigner(new Set(["designer", "graphic-designer"])), "designer");
  assert.equal(mainDesigner(["graphic-designer", "ux-ui-designer-2"]), null);
  assert.equal(mainDesigner(undefined), null);
});

test("isDesigner: ux-ui-designer and its lanes are the designer", () => {
  for (const s of ["ux-ui-designer", "ux-ui-designer-2", "UX-UI-Designer"]) assert.ok(isDesigner({ path: "/a/x.html", session: s }), s);
  assert.ok(!isDesigner({ path: "/a/x.html", session: "ux-ui-designers" }));
});

test("lacking: the renamed designer counts as the designer", () => {
  assert.deepEqual(lacking([{ name: "ux-ui-designer" }, { name: "writer" }]), []);
  assert.deepEqual(lacking([{ name: "ux-ui-designer", kind: "hub" }, { name: "writer" }]).map((n) => n.name), ["designer"]);
});

test("lane: the ux-ui-designer key wins when the hub offers it, the designer key otherwise", async () => {
  const UX = "design_lane.ux-ui-designer";
  assert.equal(row({ settings: [{ key: KEY, value: "" }, { key: UX, value: "" }] }).key, UX);
  assert.equal(row({ settings: [{ key: KEY, value: "" }] }).key, KEY);
  const posts = [];
  const node = () => ({ children: [], dataset: {}, listeners: {}, append() {}, replaceChildren() {}, addEventListener(e, f) { this.listeners[e] = f; } });
  const hub = {
    el: () => node(), snapshot: () => ({ settings: [{ key: KEY, value: "" }, { key: UX, value: "" }] }),
    post: async (path, body) => { posts.push([path, body]); return { error: "no" }; },
  };
  const m = new Map();
  const a = createLaneAsk({ hub, store: { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) } });
  await a.answer("yes");
  assert.deepEqual(posts[0], ["/api/settings/set", { key: UX, value: NAME }]);
  assert.equal(posts.length, 1);   // the refusal goes to the page, not to a session
  assert.equal(a.state.key, UX);
  assert.equal(a.state.err, "no");
});
