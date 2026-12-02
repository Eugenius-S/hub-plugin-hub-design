"""A design card in a session chat, in a real headless Chrome: "Hub Design" puts that very design on the canvas (not the start screen,
not a blank view), "Open" opens the design page itself in a new tab, and the canvas loads local designs fast; a frame that cannot load
says so and offers a retry instead of an endless "Loading". Needs the hub code on PYTHONPATH and a Chrome; skipped without them.
HD_E2E_DESIGNS=<folder>;<folder> adds real designs (their folders are copied) to the stand, HD_E2E_SHOTS=<folder> keeps screenshots."""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_edit_e2e as base

HERE = base.HERE
SHOTS = os.environ.get("HD_E2E_SHOTS", "")
SESSION = "ux-ui-designer"

PAGE = """<!doctype html><html><head><meta charset=utf-8><title>%s</title><link rel=stylesheet href="assets/a.css"></head>
<body><h1 id=t>%s</h1><img src="assets/p.svg" alt=""><script src="assets/a.js"></script></body></html>"""


@unittest.skipUnless(base.CORE and base.CHROME and os.path.exists(base.CHROME), "needs the hub code on PYTHONPATH and Chrome")
class CardOpen(base.PageInChrome):
    def js(self, e):
        return self.page({"eval": e})[0].get("eval")

    def shot(self, name):
        if SHOTS:
            os.makedirs(SHOTS, exist_ok=True)
            self.page({"shot": os.path.join(SHOTS, name + ".png")})

    def design(self, name, title, file="index.html"):
        d = os.path.join(self.root, name)
        os.makedirs(os.path.join(d, "assets"))
        with open(os.path.join(d, file), "w", encoding="utf-8") as f:
            f.write(PAGE % (title, title))
        with open(os.path.join(d, "assets", "a.css"), "w") as f:
            f.write("body{margin:0;font:24px system-ui}")
        with open(os.path.join(d, "assets", "a.js"), "w") as f:
            f.write("document.title=document.title")
        with open(os.path.join(d, "assets", "p.svg"), "w") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
        return os.path.join(d, file)

    def setUp(self):
        super().setUp()
        self.root = os.path.join(self.state, "design")
        os.makedirs(self.root)
        # the third has the shape of a real path the hub's Files refused (02.12): "!", spaces, Cyrillic
        self.files = [self.design("media-1b", "Медиа · 1b Лента"), self.design("second", "Second"),
                      self.design(os.path.join("!!Work", "!!! 2M DESIGN", "!Проекты", "Agents Hub", "Ads", "Hub Video v2", "Script"),
                                  "Ролик хаба v2", "scenario-v2-timeline.html")]
        for src in filter(None, os.environ.get("HD_E2E_DESIGNS", "").split(";")):
            dst = os.path.join(self.root, "real-" + os.path.basename(src.rstrip("\\/")))
            shutil.copytree(src, dst)
            self.files.append(os.path.join(dst, "index.html"))
        cfg = os.path.join(self.state, "hub.json")
        with open(cfg, "w") as f:
            json.dump({"projects": {"design": {"path": self.root, "about": "x"}}, "extensions": {"hub-design": {"path": HERE, "web": "main.js"}}, "testchrome": {"path": base.CHROME}}, f)
        self.env = {"HUB_CONFIG": cfg, "HUB_STATE_DIR": self.state, "HUB_WEB_PORT": str(self.port)}
        patch = mock.patch.dict(os.environ, {"HUB_CONFIG": cfg}); patch.start(); self.addCleanup(patch.stop)
        self.start_process()
        self.addCleanup(lambda: self.stop_process())
        self.ev("session.requested", SESSION, session_id="s-u", cwd=self.root, channel="cli", owner=True)
        self.ev("session.started", SESSION, session_id="s-u")
        # as the designer hands a design in: hub send-file, the core keeps a copy in attachments and the design as its source
        for i, p in enumerate(self.files):
            copy = os.path.join(self.state, "attachments", "%012x" % (0xabc000 + i), os.path.basename(p))
            os.makedirs(os.path.dirname(copy))
            shutil.copyfile(p, copy)
            self.ev("owner.file", None, path=copy, caption=None, source=p, channel="session", owner=False, sender=SESSION)
        self.settle()
        time.sleep(1.5)
        self.canvas = f"http://localhost:{self.port + 11}"
        self.page({"go": f"http://localhost:{self.port}/#/s/{SESSION}"}, {"sleep": 2500})
        # the question of the first start is answered: it covers the page otherwise
        self.js(f"fetch('{self.canvas}/__canvas/fetch',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{action:'firstrun',choice:'no'}})}}).then(()=>1)")
        self.page({"until": "document.querySelectorAll('.hdcard').length >= 2", "ms": 15000})

    def start_process(self):
        self.srv = subprocess.Popen([sys.executable, "server.py"], cwd=HERE, env={**os.environ, **self.env, "PYTHONPATH": base.CORE},
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def process_up(self):
        """waits until the restarted process answers: a Retry before that rightly fails again"""
        import urllib.request
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port + 11}/", timeout=1).close()
                return
            except urllib.error.HTTPError:
                return
            except OSError:
                time.sleep(0.1)
        self.fail("the plugin process did not come back")

    def stop_process(self):
        if self.srv:
            self.srv.terminate()
            self.srv.wait(5)
            self.srv = None

    def stand_in(self, mode):
        """the plugin port held by a stand-in: "hang" takes connections and never answers, "500" answers every request with an error"""
        import socket
        import threading
        port = self.port + 11
        for _ in range(50):   # the real process lets the port go
            try:
                s = socket.socket(); s.bind(("127.0.0.1", port)); s.listen(16)
                break
            except OSError:
                s.close(); time.sleep(0.1)
        held, stop = [], threading.Event()
        def run():
            s.settimeout(0.2)
            while not stop.is_set():
                try:
                    c, _ = s.accept()
                except OSError:
                    continue
                held.append(c)
                if mode == "500":
                    threading.Thread(target=answer, args=(c,), daemon=True).start()
        def answer(c):
            # Chrome opens spare connections ahead: one left open would answer 500 to the Retry after the stand-in is gone
            try:
                if c.recv(65536):
                    c.sendall(b"HTTP/1.1 500 Internal Server Error\r\nContent-Type: text/plain\r\nContent-Length: 5\r\nConnection: close\r\n\r\nerror")
            except OSError:
                pass
            c.close()
        th = threading.Thread(target=run, daemon=True); th.start()
        def close():
            # as a process that stops: every connection it held goes down with it
            stop.set(); th.join(2)
            for c in held:
                try:
                    c.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                c.close()
            s.close()
        return close

    def failed(self, ms):
        """the text of the frame's failure once it shows (within ms), or None"""
        self.page({"until": "!!document.querySelector('.hdc-frame .hdc-fail')", "ms": ms})
        return self.js("(document.querySelector('.hdc-frame .hdc-fail')||{}).textContent||null")

    def card(self, path, sel):
        return f"[...document.querySelectorAll('.hdcard')].find(c=>c.dataset.hdPath==={json.dumps(path)}).querySelector({json.dumps(sel)})"

    def press(self, path, sel=".hdcard-open"):
        """a click on a card button; the time of the click is kept for loaded()"""
        self.js(f"(window.__clickAt=performance.now(), {self.card(path, sel)}.click(), 1)")

    def loaded(self, ms=15000):
        """the time from the last press() until the design frame of the canvas shows its document; None - still not there
        after ms (cdp.mjs does not wait for promises: the page writes the answer into window.__took, "until" waits for it)"""
        self.js(f"""(window.__took=undefined, (()=>{{const t0=window.__clickAt||performance.now();(function tick(){{
            // the frame is on another port (the plugin process): its document is closed to the page, its "load" removes the wait line
            const f=[...document.querySelectorAll('.hdc-frame')].find(x=>x.offsetParent&&x.querySelector('.hdc-iframe'));
            if(f&&!f.querySelector('.hdc-wait, .hdc-fail'))return void(window.__took=Math.round(performance.now()-t0));
            if(performance.now()-t0>{ms})return void(window.__took=null);setTimeout(tick,50);}})();}})(), 1)""")
        self.page({"until": "window.__took !== undefined", "ms": ms + 3000})
        return self.js("window.__took")

    def test_hub_design_on_a_card_puts_that_design_on_the_canvas(self):
        self.shot("card-before-click")
        self.press(self.files[0])
        took = self.loaded()
        self.shot("hub-design-after-click")
        self.assertIsNotNone(took, "the design did not show on the canvas after a click on Hub Design")
        st = self.js("JSON.stringify({hash:location.hash,frames:window.__hubDesign().frames.map(f=>f.path),home:window.__hubDesign().home})")
        st = json.loads(st)
        self.assertTrue(st["hash"].startswith("#/x/hub-design"), st)
        self.assertEqual([os.path.normcase(p) for p in st["frames"]], [os.path.normcase(self.files[0])], st)
        self.assertFalse(st["home"], st)
        print(f"\n  card -> canvas: {took} ms", file=sys.stderr)

    def test_hub_design_on_a_second_card_after_going_back_to_the_chat(self):
        self.press(self.files[0])
        self.assertIsNotNone(self.loaded())
        self.page({"hash": f"#/s/{SESSION}"}, {"until": "document.querySelectorAll('.hdcard').length >= 2", "ms": 8000})
        self.press(self.files[1])
        self.assertIsNotNone(self.loaded(), "the second design did not show")
        frames = json.loads(self.js("JSON.stringify(window.__hubDesign().frames.map(f=>f.path))"))
        self.assertEqual([os.path.normcase(p) for p in frames], [os.path.normcase(self.files[1])])

    def test_open_on_a_card_opens_the_design_page_in_a_new_tab(self):
        self.js("window.__opened=[];window.open=(u,t,f)=>{window.__opened.push([String(u),t,f||'']);return null}")
        self.press(self.files[0], ".hdcard-file")
        got = json.loads(self.js("JSON.stringify(window.__opened)"))
        self.assertEqual(len(got), 1, got)
        url, target = got[0][0], got[0][1]
        self.assertEqual(target, "_blank")
        self.assertTrue(url.startswith(self.canvas + "/f/"), url)
        self.assertNotIn("/open?path=", url, "the hub's Files, not the page itself")
        self.assertIn("raw=1", url)
        # the address is the page: it answers with the design html as on disk
        import urllib.request
        body = urllib.request.urlopen(urllib.request.Request(url, headers={"Host": f"localhost:{self.port + 11}"}), timeout=10).read().decode()
        self.assertIn("Медиа · 1b Лента", body)
        self.assertNotIn("/__canvas/agent.js", body)

    def test_open_takes_a_path_with_marks_spaces_and_cyrillic(self):
        self.page({"until": "document.querySelectorAll('.hdcard').length >= 3", "ms": 8000})
        self.js("window.__opened=[];window.open=(u,t,f)=>{window.__opened.push([String(u),t,f||'']);return null}")
        self.press(self.files[2], ".hdcard-file")
        url = json.loads(self.js("JSON.stringify(window.__opened)"))[0][0]
        self.assertTrue(url.startswith(self.canvas + "/f/"), url)
        import urllib.request
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"Host": f"localhost:{self.port + 11}"}), timeout=10)
        self.assertEqual(r.status, 200)
        self.assertIn("Ролик хаба v2", r.read().decode())

    def test_a_click_on_the_card_itself_opens_the_page_too(self):
        self.js("window.__opened=[];window.open=(u,t,f)=>{window.__opened.push([String(u),t,f||'']);return null}")
        self.press(self.files[0], ".hdcard-title")
        got = json.loads(self.js("JSON.stringify(window.__opened)"))
        self.assertEqual(len(got), 1, got)
        self.assertTrue(got[0][0].startswith(self.canvas + "/f/"), got)

    def test_a_process_that_does_not_answer_gives_a_failure_with_retry(self):
        self.stop_process()
        close = self.stand_in("hang")
        try:
            self.press(self.files[0])
            text = self.failed(25000)
            self.shot("fail-slow")
        finally:
            close()
        self.assertTrue(text and "15" in text, text)
        self.assertFalse(self.js("!!document.querySelector('.hdc-frame .hdc-wait')"), "the endless loading line is still there")
        self.start_process()
        self.process_up()
        self.js("(window.__clickAt=performance.now(), document.querySelector('.hdc-frame .hdc-fail button').click(), 1)")
        self.assertIsNotNone(self.loaded(), "Retry did not load the design once the process was back")

    def test_an_error_reply_instead_of_the_page_gives_a_failure(self):
        self.stop_process()
        close = self.stand_in("500")
        try:
            self.press(self.files[0])
            text = self.failed(15000)
            self.shot("fail-500")
        finally:
            close()
        self.assertTrue(text, "an error page in the frame passed for the design")
        self.start_process()
        self.process_up()
        self.js("(window.__clickAt=performance.now(), document.querySelector('.hdc-frame .hdc-fail button').click(), 1)")
        self.assertIsNotNone(self.loaded())
        time.sleep(6)   # the design said "ready": no late failure over it
        self.assertFalse(self.js("!!document.querySelector('.hdc-frame .hdc-fail')"),
                         self.js("JSON.stringify([document.querySelector('.hdc-frame .hdc-fail').textContent, document.querySelectorAll('.hdc-frame iframe').length, [...document.querySelectorAll('.hdc-frame iframe')].map(i=>i.src)])"))

    def test_the_design_is_back_after_a_reload(self):
        self.press(self.files[0])
        self.assertIsNotNone(self.loaded())
        self.page({"eval": "setTimeout(()=>location.reload(),50),1"}, {"sleep": 2500})
        self.page({"until": "!!document.querySelector('.hdc-frame')", "ms": 10000})
        self.js("window.__clickAt=performance.now()")
        self.assertIsNotNone(self.loaded(), "the canvas lost the design after a reload")
        time.sleep(6)
        self.assertFalse(self.js("!!document.querySelector('.hdc-frame .hdc-fail')"), "a failure over a design that loaded")

    def test_every_design_of_the_reply_loads_on_the_canvas(self):
        times = []
        for p in self.files:
            self.page({"hash": f"#/s/{SESSION}"}, {"until": "document.querySelectorAll('.hdcard').length >= 2", "ms": 8000})
            self.press(p)
            took = self.loaded(20000)
            times.append((os.path.basename(os.path.dirname(p)), took))
            self.shot("load-" + os.path.basename(os.path.dirname(p)))
        print("\n  " + ", ".join(f"{n}: {t} ms" for n, t in times), file=sys.stderr)
        self.assertTrue(all(t is not None for _, t in times), times)


if __name__ == "__main__":
    unittest.main()
