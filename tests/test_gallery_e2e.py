"""The start screen of Hub Design (the gallery), in a real headless Chrome: the folders stand as rows, each with a strip of
previews in the design's own format, whole (not cropped); inside a folder the designs stand in rows of one height, each as
wide as its format; the breadcrumbs lead back; "Exit Hub Design" is the first item of the chat header and leads out; the
chat asks "what do you need". Failures: a plugin process that does not answer or answers 500 (the previews come once it is
back), an empty folder, a reload. Needs the hub code on PYTHONPATH and a Chrome; skipped without them.
HD_E2E_GALLERY=<folder> - the designs of the stand (subfolders copied as they are; none - small made-up ones of every format),
HD_E2E_SHOTS=<folder> keeps screenshots, HD_E2E_TAG=<word> puts a word in front of their names (before / after)."""
import json
import os
import shutil
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_card_open_e2e as cardbase
import test_edit_e2e as base

SHOTS = os.environ.get("HD_E2E_SHOTS", "")
TAG = os.environ.get("HD_E2E_TAG", "")
REAL = os.environ.get("HD_E2E_GALLERY", "")

# the folders of the stand: direction -> designs (a folder under REAL and its file); the formats differ inside a folder
STAND = {
    "apps": [("faceswapper-2a", "index.html"), ("passport-A-2a", "index.html")],
    "smm": [("fluff-post", "fluff-post-1a.html"), ("crumb-story", "crumb-story-1a.html"), ("tally-slide", "tally-slide-1a.html")],
    "site": [("pulse-landing", "b08-landing.html"), ("media-1b", "index.html"), ("principles-1a", "index.html"), ("clean-mascot-1a", "index.html")],
}
EMPTY = "drafts"   # a direction with no designs yet
# made-up designs of every format, when no real ones are given: (folder, file) -> frame
MADE = {"faceswapper-2a": "1242x2688", "passport-A-2a": "1284x2778", "fluff-post": "1080x1080", "crumb-story": "1080x1920",
        "tally-slide": "1920x1080", "pulse-landing": "1440x900", "media-1b": "", "principles-1a": "", "clean-mascot-1a": "1019x1440"}


@unittest.skipUnless(base.CORE and base.CHROME and os.path.exists(base.CHROME), "needs the hub code on PYTHONPATH and Chrome")
class Gallery(cardbase.CardOpen):
    # the card tests of the parent do not run here: the stand is another one
    for _n in [n for n in dir(cardbase.CardOpen) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def no_styles_question(self):
        """the first-run question about the style library comes up over the gallery on a fresh stand: answered "no", as the owner would"""
        if self.js("(b=>b?(b.click(),1):0)(document.querySelector('.hdq [data-choice=\"no\"]:not([disabled])'))"):
            self.page({"until": "!document.querySelector('.hdq:not([hidden])')", "ms": 8000})

    def shot(self, name, w=1440, h=900):
        self.no_styles_question()
        if SHOTS:
            os.makedirs(SHOTS, exist_ok=True)
            self.page({"shot": os.path.join(SHOTS, (TAG + "-" if TAG else "") + name + ".png"), "width": w, "height": h})
        else:
            self.size(w, h)

    def size(self, w=1440, h=900):
        """the window of that size (the shot step sets it): what is measured after it is laid out for it"""
        self.page({"shot": os.path.join(self.state, "size.png"), "width": w, "height": h}, {"sleep": 400})

    def setUp(self):
        base.PageInChrome.setUp(self)
        self.root = os.path.join(self.state, "work")
        self.files = {}
        for d, items in STAND.items():
            cwd = os.path.join(self.root, d)
            os.makedirs(cwd)
            for folder, file in items:
                dst = os.path.join(cwd, "design", folder)
                src = os.path.join(REAL, folder) if REAL else ""
                if src and os.path.isdir(src):
                    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.r[0-9]*.html", "_archive", "cand"))
                else:
                    os.makedirs(dst)
                    frame = MADE[folder]
                    meta = f'<meta name="hub-frame" content="{frame}">' if frame else ""
                    with open(os.path.join(dst, file), "w", encoding="utf-8") as f:
                        f.write(f"<!doctype html><html><head><meta charset=utf-8>{meta}<title>{folder}</title></head>"
                                f"<body style='margin:0;background:linear-gradient(135deg,#8ad,#fc8);font:64px system-ui'><h1>{folder}</h1></body></html>")
                self.files.setdefault(d, []).append(os.path.join(dst, file))
        os.makedirs(os.path.join(self.root, EMPTY))
        cfg = os.path.join(self.state, "hub.json")
        with open(cfg, "w") as f:
            json.dump({"language": "ru", "projects": {"work": {"path": self.root, "about": "x"}},
                       "extensions": {"hub-design": {"path": cardbase.HERE, "web": "main.js"}}, "testchrome": {"path": base.CHROME}}, f)
        self.env = {"HUB_CONFIG": cfg, "HUB_STATE_DIR": self.state, "HUB_WEB_PORT": str(self.port)}
        from unittest import mock
        patch = mock.patch.dict(os.environ, {"HUB_CONFIG": cfg}); patch.start(); self.addCleanup(patch.stop)
        self.srv = None
        self.start_process()
        self.addCleanup(lambda: self.stop_process())
        for i, d in enumerate([*STAND, EMPTY]):
            self.ev("session.requested", d, session_id="s-" + d, cwd=os.path.join(self.root, d), channel="cli", owner=True)
            self.ev("session.started", d, session_id="s-" + d)
        n = 0
        for d, paths in self.files.items():
            for p in paths:
                copy = os.path.join(self.state, "attachments", "%012x" % (0xabc000 + n), os.path.basename(p))
                n += 1
                os.makedirs(os.path.dirname(copy))
                shutil.copyfile(p, copy)
                self.ev("owner.file", None, path=copy, caption=None, source=p, channel="session", owner=False, sender=d)
        self.settle()
        time.sleep(1.5)
        self.canvas = f"http://localhost:{self.port + 11}"
        self.page({"go": f"http://localhost:{self.port}/#/x/hub-design"}, {"sleep": 2500})
        self.js(f"fetch('{self.canvas}/__canvas/fetch',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{action:'firstrun',choice:'no'}})}}).then(()=>1)")
        self.page({"until": "document.querySelectorAll('.hdd-folder:not(.hdd-ptile)').length >= 3", "ms": 20000})
        self.page({"sleep": 1500})
        self.no_styles_question()

    # --- what is on the screen
    def previews(self, ms=60000, sel=".hdd-folder .hdd-img"):
        """waits until every preview in view has its picture (or ms pass); returns how many are in view and how many loaded"""
        cond = f"[...document.querySelectorAll({json.dumps(sel)})].filter(i=>i.offsetParent&&i.getBoundingClientRect().top<innerHeight)"
        self.page({"until": f"(a=>a.length&&a.every(i=>i.complete&&i.naturalWidth&&i.closest('[data-live]')))({cond})", "ms": ms})
        return json.loads(self.js(f"JSON.stringify((a=>[a.length,a.filter(i=>i.complete&&i.naturalWidth&&i.closest('[data-live]')).length])({cond}))"))

    def cropped(self, sel):
        """the previews whose picture is not shown whole: its box is not the picture's own proportion, or the box sticks out
        of its row (a strip shows only the previews that fit whole)"""
        return json.loads(self.js(f"""JSON.stringify([...document.querySelectorAll({json.dumps(sel)})].filter(i=>i.offsetParent&&i.naturalWidth).map(i=>{{
            const r=i.getBoundingClientRect(), shot=i.closest('.hdd-shot').getBoundingClientRect(), row=(i.closest('.hdd-fshots')||i.closest('.hdd-files')).getBoundingClientRect();
            const want=i.naturalWidth/i.naturalHeight, box=shot.width/shot.height, fit=getComputedStyle(i).objectFit;
            const off=Math.abs(box/want-1)>0.03 && fit!=='contain';
            const out=shot.right>row.right+1||shot.left<row.left-1||shot.bottom>row.bottom+1;
            return (off||out)?{{src:i.src.slice(-60),want:+want.toFixed(3),box:+box.toFixed(3),fit,out}}:null}}).filter(Boolean))"""))

    def open_folder(self, d):
        self.js(f"(document.querySelector('.hdd-folder[data-folder$=\"/{d}\"]')||[...document.querySelectorAll('.hdd-folder')].find(x=>x.textContent.includes({json.dumps(d)}))).click(),1")
        self.page({"until": "document.querySelectorAll('.hdd-files .hdd-card').length >= 1", "ms": 8000})

    # --- the tests
    def test_screens(self):
        """the screens of the mockup, for the eye (HD_E2E_SHOTS): the gallery, a folder, an empty folder; wide and on a phone"""
        for w, h in ((1440, 900), (390, 844)):
            self.size(w, h)
            self.previews()
            self.shot(f"gallery-{w}", w, h)
            self.open_folder("apps")
            self.previews(sel=".hdd-files .hdd-img")
            self.shot(f"folder-{w}", w, h)
            self.open_folder_back()
            self.open_folder("site")
            self.previews(sel=".hdd-files .hdd-img")
            self.shot(f"folder-site-{w}", w, h)
            self.open_folder_back()
        self.page({"hash": f"#/s/{EMPTY}"}, {"sleep": 800}, {"hash": "#/x/hub-design"})
        self.page({"until": "!!document.querySelector('.hdd-empty:not([hidden])')", "ms": 8000})
        self.shot("empty-1440")

    def open_folder_back(self):
        """up to all the folders: the crumb, else the old back button"""
        self.js("(document.querySelector('.hdd-crumbs button')||document.querySelector('.hdd-back')).click(),1")
        self.page({"until": "document.querySelectorAll('.hdd-folder:not(.hdd-ptile)').length >= 3", "ms": 5000})

    def test_the_folders_are_rows_with_whole_previews(self):
        self.size(1440, 900)
        shown, loaded = self.previews()
        self.assertEqual(shown, loaded, "previews in view never loaded")
        self.shot("gallery-1440")
        rows = json.loads(self.js("JSON.stringify([...document.querySelectorAll('.hdd-folder:not(.hdd-ptile)')].map(f=>{const r=f.getBoundingClientRect();return [r.width,r.height]}))"))
        names = json.loads(self.js("JSON.stringify([...document.querySelectorAll('.hdd-folder:not(.hdd-ptile) .hdd-fname')].map(x=>x.textContent))"))
        self.assertEqual(sorted(names), sorted(STAND), names)
        counts = json.loads(self.js("JSON.stringify(Object.fromEntries([...document.querySelectorAll('.hdd-folder:not(.hdd-ptile)')].map(f=>[f.querySelector('.hdd-fname').textContent,f.querySelector('.hdd-fcount').textContent])))"))
        self.assertEqual(counts, {"apps": "2 макета", "smm": "3 макета", "site": "4 макета"})
        width = self.js("document.querySelector('.hdd-folders').getBoundingClientRect().width")
        for w, h in rows:
            self.assertGreater(w, width * 0.95, "a folder is a row across the gallery, not a tile")
        self.assertEqual(self.cropped(".hdd-folder .hdd-img"), [])
        # every format keeps its proportion: a phone is tall, a slide is wide
        ratios = json.loads(self.js("JSON.stringify([...document.querySelectorAll('.hdd-folder .hdd-shot')].filter(s=>s.offsetParent&&s.dataset.live!==undefined).map(s=>{const r=s.getBoundingClientRect();return +(r.width/r.height).toFixed(2)}))"))
        self.assertTrue(any(r < 0.6 for r in ratios) and any(r > 1.5 for r in ratios), ratios)
        self.assertEqual(len(set(json.loads(self.js("JSON.stringify([...document.querySelectorAll('.hdd-folder .hdd-shot')].filter(s=>s.offsetParent).map(s=>Math.round(s.getBoundingClientRect().height)))")))), 1,
                         "the previews of the strips are of one height")
        self.size(390, 844)
        self.previews()
        self.shot("gallery-390", 390, 844)
        self.assertEqual(self.cropped(".hdd-folder .hdd-img"), [])
        self.assertFalse(self.js("document.querySelector('.hdd').scrollWidth > document.querySelector('.hdd').clientWidth + 1"), "the gallery scrolls sideways on a phone")

    def test_inside_a_folder_the_designs_stand_in_rows_in_their_format(self):
        self.size(1440, 900)
        self.open_folder("smm")
        self.previews(sel=".hdd-files .hdd-img")
        self.shot("folder-1440")
        self.assertEqual(self.cropped(".hdd-files .hdd-img"), [])
        # justified rows: the designs of one row are of one height, and every row but the last spans the folder from edge to edge
        boxes = json.loads(self.js("JSON.stringify([...document.querySelectorAll('.hdd-files .hdd-shot')].filter(s=>s.offsetParent).map(s=>{const r=s.getBoundingClientRect();return [Math.round(r.top),Math.round(r.height),r.left,r.right]}))"))
        inner = json.loads(self.js("(g=>{const r=g.getBoundingClientRect(),c=getComputedStyle(g);return JSON.stringify([r.left+parseFloat(c.paddingLeft),r.right-parseFloat(c.paddingRight)])})(document.querySelector('.hdd-files'))"))
        rows = {}
        for top, h, left, right in boxes:
            rows.setdefault(top, []).append((h, left, right))
        self.assertGreaterEqual(len(boxes), 3, boxes)
        for i, top in enumerate(sorted(rows)):
            row = rows[top]
            self.assertEqual(len({h for h, _, _ in row}), 1, f"one row is one height: {boxes}")
            if i < len(rows) - 1:
                self.assertLessEqual(abs(min(l for _, l, _ in row) - inner[0]), 2, f"a full row starts at the edge: {boxes} {inner}")
                self.assertLessEqual(abs(max(r for _, _, r in row) - inner[1]), 2, f"a full row ends at the edge: {boxes} {inner}")
        self.size(390, 844)
        self.previews(sel=".hdd-files .hdd-img")
        self.shot("folder-390", 390, 844)
        self.assertEqual(self.cropped(".hdd-files .hdd-img"), [])
        self.assertFalse(self.js("document.querySelector('.hdd').scrollWidth > document.querySelector('.hdd').clientWidth + 1"), "the folder scrolls sideways on a phone")

    def test_the_breadcrumbs_say_where_and_lead_back(self):
        self.size(1440, 900)
        top = json.loads(self.js("JSON.stringify([...document.querySelectorAll('.hdd-crumbs > *')].map(x=>[x.tagName,x.textContent]))"))
        self.assertEqual(top, [["H1", "Hub Design"]])
        self.open_folder("apps")
        got = json.loads(self.js("JSON.stringify([...document.querySelectorAll('.hdd-crumbs > *')].map(x=>[x.tagName,x.textContent]))"))
        self.assertEqual([t for t, _ in got], ["BUTTON", "SPAN", "H1"], got)
        self.assertEqual(got[0][1], "Hub Design")
        self.assertEqual(got[2][1], "apps")
        self.assertEqual(self.js("document.querySelector('.hdd-crumbs').getAttribute('aria-label')"), "Путь")
        self.js("document.querySelector('.hdd-crumbs button').click(),1")
        self.page({"until": "document.querySelectorAll('.hdd-folder:not(.hdd-ptile)').length >= 3", "ms": 5000})
        self.assertEqual(json.loads(self.js("JSON.stringify([...document.querySelectorAll('.hdd-crumbs > *')].map(x=>x.textContent))")), ["Hub Design"])

    def test_exit_is_the_first_item_of_the_chat_header_and_leads_out(self):
        self.size(1440, 900)
        first = json.loads(self.js("JSON.stringify((b=>b&&[b.className,b.textContent.trim(),!!b.offsetParent])([...document.querySelector('.hd-top').children].find(x=>x.offsetParent)))"))
        self.assertIn("hd-exit", first[0])
        self.assertEqual(first[1], "Выйти из Hub Design")
        self.assertEqual(self.js("document.querySelectorAll('.hd-exit').length"), 1, "a second Exit elsewhere on the screen")
        ph = self.js("(document.querySelector('.hd-chat textarea, .hd textarea')||{}).placeholder")
        self.assertEqual(ph, "Напиши, что нужно")
        self.js("document.querySelector('.hd-exit').click(),1")
        self.page({"until": "!location.hash.startsWith('#/x/hub-design')", "ms": 5000})
        self.assertFalse(self.js("location.hash.startsWith('#/x/hub-design')"), "Exit did not leave Hub Design")

    def test_an_empty_folder_says_what_to_do(self):
        self.page({"hash": f"#/s/{EMPTY}"}, {"sleep": 800}, {"hash": "#/x/hub-design"})
        self.page({"until": "!!document.querySelector('.hdd-empty:not([hidden])')", "ms": 8000})
        self.shot("empty-1440")
        text = self.js("document.querySelector('.hdd-empty').textContent")
        self.assertEqual(text, "Напиши в чат, что нужно, и макет появится здесь")
        got = json.loads(self.js("JSON.stringify([...document.querySelectorAll('.hdd-crumbs > *')].map(x=>x.textContent))"))
        self.assertEqual(got, ["Hub Design", "/", EMPTY])

    ROWS_SEEN = "[...document.querySelectorAll('.hdd-folder:not(.hdd-ptile)')].filter(f=>f.offsetParent).length"
    FAIL = "(f=>f&&f.offsetParent?[f.querySelector('.hdd-fail-t').textContent,[...f.querySelectorAll('button')].map(b=>b.textContent)]:null)(document.querySelector('.hdd-fail'))"
    SLOW = "(s=>s&&s.offsetParent?[s.textContent,s.querySelectorAll('button').length]:null)(document.querySelector('.hdd-slow'))"

    def failure(self, mode, name, text):
        self.js("localStorage.removeItem('hub-design:shots'),1")
        self.stop_process()
        close = self.stand_in(mode)
        try:
            self.page({"eval": "setTimeout(()=>location.reload(),50),1"}, {"sleep": 400})
            if mode == "hang":
                # still waiting, longer than usual: the placeholders stay, a line over them, no button
                self.page({"until": f"!!{self.SLOW}", "ms": 8000})
                self.shot(name + "-wait")
                self.assertEqual(json.loads(self.js(f"JSON.stringify({self.SLOW})")), ["Хаб отвечает дольше обычного", 0])
                self.assertGreater(self.js(self.ROWS_SEEN), 0, "the placeholders stay while it waits")
            # gave up: in place of the gallery a line and Retry, the grey placeholders are gone; no command for a person anywhere
            self.page({"until": f"!!{self.FAIL}", "ms": 20000})
            self.shot(name)
            self.assertEqual(json.loads(self.js(f"JSON.stringify({self.FAIL})")), [text, ["Повторить"]])
            self.assertEqual(self.js(self.ROWS_SEEN), 0, "grey placeholders under the error")
            self.assertEqual(self.js(f"JSON.stringify({self.SLOW})"), "null")
            self.assertNotIn("hub restart", self.js("document.body.innerText"))
        finally:
            close()
        self.start_process()
        self.process_up()
        # Retry asks again at once (the look by itself comes only every 10 s by now)
        self.js("document.querySelector('.hdd-fail button').click(),1")
        self.page({"until": f"!{self.FAIL} && {self.ROWS_SEEN} >= 3", "ms": 6000})
        self.assertEqual(self.js(f"JSON.stringify({self.FAIL})"), "null", "Retry did not bring the gallery back")
        shown, loaded = self.previews(45000)
        if shown != loaded:
            why = self.js("""JSON.stringify([...document.querySelectorAll('.hdd-folder .hdd-img')].filter(i=>i.offsetParent).slice(0,3).map(i=>({src:i.getAttribute('src'),done:i.complete,w:i.naturalWidth,ds:{...i.closest('.hdd-shot').dataset}})))""")
            self.fail(f"the previews did not come once the process was back: {shown} in view, {loaded} loaded; {why}")

    def test_previews_come_after_a_process_that_does_not_answer(self):
        self.failure("hang", "fail-slow", "Хаб не ответил")

    def test_previews_come_after_an_error_reply(self):
        self.failure("500", "fail-500", "Макеты не загрузились")

    def test_on_a_phone_the_search_is_a_line_and_the_chat_a_strip_on_top(self):
        for where in ("gallery", "folder"):
            if where == "folder":
                self.open_folder("apps")
            self.size(390, 844)
            sel = ".hdd-folder .hdd-img" if where == "gallery" else ".hdd-files .hdd-img"
            self.previews(sel=sel)
            self.shot(f"{where}-390", 390, 844)
            # the search is its own line across the page, not squeezed by the tools
            sbox, head = json.loads(self.js("JSON.stringify([document.querySelector('.hdd-sbox'),document.querySelector('.hdd-whead')].map(x=>x.getBoundingClientRect().width))"))
            self.assertGreaterEqual(sbox, head - 2, f"the search is {sbox} of {head}")
            # the chat is a strip "Exit Hub Design" on top; a design is on the first screen
            top, height = json.loads(self.js("JSON.stringify((r=>[r.top,r.height])(document.querySelector('.hd-left').getBoundingClientRect()))"))
            self.assertLess(top, 20, "the chat strip is on top")
            self.assertLess(height, 72, "the chat is folded to a strip")
            first = self.js("([...document.querySelector('.hd-top').children].find(x=>x.offsetParent)||{}).className")
            self.assertIn("hd-exit", first)
            shot = ".hdd-folder .hdd-shot" if where == "gallery" else ".hdd-files .hdd-shot"
            self.assertGreater(self.js(f"[...document.querySelectorAll('{shot}')].filter(s=>s.offsetParent&&s.getBoundingClientRect().bottom<=innerHeight).length"), 0,
                               "not a single design on the first screen")
        # a tap on the strip opens the chat, the next one folds it back
        self.js("document.querySelector('.hd-fold').click(),1")
        self.page({"sleep": 400})
        self.assertGreater(self.js("document.querySelector('.hd-left').getBoundingClientRect().height"), 300)
        self.assertTrue(self.js("!!document.querySelector('.hd-left textarea').offsetParent"), "the field of the chat is not there")
        self.shot("folder-390-chat", 390, 844)
        self.js("document.querySelector('.hd-fold').click(),1")
        self.page({"sleep": 400})
        self.assertLess(self.js("document.querySelector('.hd-left').getBoundingClientRect().height"), 72)
        # wide: the chat is a column on the left as before, with no fold button
        self.size(1440, 900)
        self.assertGreater(self.js("document.querySelector('.hd-left').getBoundingClientRect().height"), 600)
        self.assertFalse(self.js("!!document.querySelector('.hd-fold').offsetParent"))

    def test_the_gallery_is_back_after_a_reload(self):
        self.size(1440, 900)
        self.previews()
        self.page({"eval": "setTimeout(()=>location.reload(),50),1"}, {"sleep": 2500})
        self.page({"until": "document.querySelectorAll('.hdd-folder:not(.hdd-ptile)').length >= 3", "ms": 15000})
        shown, loaded = self.previews(20000)
        self.assertEqual(shown, loaded)
        self.assertEqual(self.cropped(".hdd-folder .hdd-img"), [])


if __name__ == "__main__":
    unittest.main()
