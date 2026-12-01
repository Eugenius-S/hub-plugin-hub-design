"""Designs of the other machines of the same owner: one start screen for several hubs.

Every hub of the owner keeps its own registry of designs (registry.py), so a design made on one machine is not on the start screen of
another. Here the machines meet in a shared folder that something else carries between them (a synced git folder, a cloud folder):
each machine writes <folder>/<its name>/registry.json and a small JPEG shot of every design, and reads the sub-folders of the others.
Only pictures and names travel; the files of the designs stay where they are - the canvas and edits stay on the machine that has them.

The folder: hub.json extensions.<account>:hub-design.peers_dir (the environment variable HUB_DESIGN_PEERS overrides it, "" or false
turns it off). Not set: <hub code>/hub-sync/design, but only when the hub code has a hub-sync/sync.py next to it (a hub that already
syncs itself between machines); otherwise the feature is off and nothing is written anywhere.

<folder>/<machine>/registry.json: {"v": 1, "machine", "os", "hub", "items": [{id, name, file, session, ts, last, stamp, dir, shot}]}; hub - the
name of the hub (hub.json title), dir - the direction the design belongs to (a name, never a path: the start screen of the other machine groups
by it and must not learn the paths of another system); shots are
<folder>/<machine>/shots/<id>.jpg, up to SHOT_WIDTH px wide. A file is rewritten only when its content changed; shots of designs that
are gone are erased."""
import hashlib
import json
import os
import re
import socket
import sys
import time
import unicodedata

FILE = "registry.json"
SHOTS = "shots"
SHOT_WIDTH = 480          # px: a card on the start screen
EXPORT_MAX = 400          # designs exported: the freshest
SHOTS_PER_PASS = 12       # Chrome runs per pass: the first pass over a big registry is spread over several minutes
EVERY = 60                # s between passes
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
SHOT_NAME = re.compile(r"^[0-9a-f]{16}\.jpg$")
DESIGN_TYPES = (".html", ".htm", ".pdf", ".svg")   # what is a design (registry.KINDS): a peer on an older version may still list a text file
PEER_MAX = 2000           # items read from one peer
OS_OF = {"darwin": "mac", "win32": "windows", "cygwin": "windows"}


def this_os():
    return OS_OF.get(sys.platform, "linux" if sys.platform.startswith("linux") else sys.platform)


def machine():
    """The name of this machine as a folder name (the host name; anything odd is replaced)."""
    name = re.sub(r"[^A-Za-z0-9._-]", "-", socket.gethostname()).strip(".-") or "machine"
    return name[:80]


def hub_code():
    """The folder of the hub code (the plugin process runs with it on PYTHONPATH), None without a hub."""
    try:
        import core
        return os.path.dirname(os.path.dirname(os.path.abspath(core.__file__)))
    except Exception:
        return None


def folder(config, code=None):
    """The shared folder, None - the feature is off."""
    env = os.environ.get("HUB_DESIGN_PEERS")
    if env is not None:
        path = env.strip()
    else:
        path = None
        for key, val in ((config or {}).get("extensions") or {}).items():
            if isinstance(val, dict) and str(key).rsplit(":", 1)[-1] == "hub-design" and "peers_dir" in val:
                v = val.get("peers_dir")
                path = str(v).strip() if isinstance(v, str) else ""
                break
        if path is None:   # not set: the folder of a hub that syncs itself between machines
            code = code or hub_code()
            sync = os.path.join(code, "hub-sync") if code else ""
            path = os.path.join(sync, "design") if sync and os.path.isfile(os.path.join(sync, "sync.py")) else ""
    return os.path.realpath(os.path.expanduser(path)) if path else None


def _key(p):
    return str(p or "").replace("\\", "/").rstrip("/")


SHARED = "\0"   # the key of a direction in a folder several directions share: <folder>\0<name> (a folder name cannot hold it)


def root_of(key):
    return key.split(SHARED, 1)[0]


def direction_dirs(sessions, directions):
    """The folders of the directions: [(folder key, label)] - the same rule as directionDirs of lib.js (hub sessions are not directions; several
    directions in one folder - each is a direction of its own with the key <folder>\0<name>). sessions: [{name, cwd, role, kind}]; directions: the names of the directions."""
    by = {}
    for s in sessions or []:
        if not isinstance(s, dict) or not s.get("cwd") or s.get("kind") == "hub":
            continue
        if not (s.get("name") in (directions or ()) or s.get("role") == "worker"):
            continue
        by.setdefault(_key(s["cwd"]), []).append(s.get("name") or "")
    out = []
    for key, names in by.items():
        if len(names) == 1:
            out.append((key, names[0]))
        else:
            out.extend((key + SHARED + n, n) for n in dict.fromkeys(names))
    return out


def direction_names(sessions, directions):
    """{folder key: [session names]} of the direction folders (for project_label)."""
    by = {}
    for s in sessions or []:
        if isinstance(s, dict) and s.get("cwd") and s.get("kind") != "hub" and (s.get("name") in (directions or ()) or s.get("role") == "worker"):
            by.setdefault(_key(s["cwd"]), []).append(s.get("name") or "")
    out = {}
    for key, names in by.items():
        if len(names) == 1:
            out[key] = names
        else:
            out.update({key + SHARED + n: [n] for n in dict.fromkeys(names)})
    return out


def direction_homes(sessions, directions):
    """{session name: label of its direction folder}: a design made by a direction (or asked for by it) lies in its folder wherever the file is."""
    homes = {}
    for s in sessions or []:
        if isinstance(s, dict) and s.get("cwd") and s.get("name") and s.get("kind") != "hub" and (s.get("name") in (directions or ()) or s.get("role") == "worker"):
            homes[s["name"]] = s["name"]   # a direction is labelled by its own name (also in a folder several directions share)
    return homes


def folder_label(path, dirs, who=(), names=None):
    """The label of the deepest direction folder that holds the file, "" - no direction (the same rule as folderOf and memberOf of lib.js). Several
    directions share the folder: the one that made the file or asked for its task (who, in this order), else the one a folder on the way to the file
    is named for; none of them - "" (the other rules go on)."""
    p = _key(path)
    win = len(p) > 1 and p[1] == ":"
    norm = (lambda x: x.lower()) if win else (lambda x: x)
    best, at = "", []
    for key, name in dirs:
        root = root_of(key)
        if not norm(p).startswith(norm(root) + "/") or len(root) < len(best):
            continue
        if len(root) > len(best):
            best, at = root, []
        at.append((key, name))
    if len(at) <= 1:
        return str(at[0][1])[:80] if at else ""
    labels = [name for _, name in at]
    for n in who:
        if n in labels:
            return str(n)[:80]
    for seg in p[len(best) + 1:].split("/")[:-1]:
        hit = nearest_dir(seg, at, names)
        if hit:
            return hit
    return ""


COMMON = {"design", "designs", "template", "templates", "page", "pages", "index", "html", "v1", "v2", "v3", "hub", "icons8"}


def words_of(s):
    """The words of a name (the same rule as wordsOf of lib.js): lower case, letters and digits, three signs and more, without the words every design folder has."""
    return [w for w in re.findall(r"[^\W_]+", unicodedata.normalize("NFC", str(s or "")).lower()) if len(w) > 2 and w not in COMMON]


def project_of(path):
    """The folder right under "design" in <...>/design/<project>/<file> ("" - the file lies right in "design" or outside it)."""
    parts = [x for x in _key(path).split("/") if x]
    i = max((n for n, x in enumerate(parts) if x == "design"), default=-1)
    return parts[i + 1] if 0 <= i < len(parts) - 2 else ""


STEM_MIN = 4
HUBBY = {"hd", "hub"}


def near(a, b):
    """A word of the name against a word of a direction (the same rule as near of lib.js): the same word 100, one begins the other (four signs at least, no digits: icon is not icons8) 60."""
    if a == b:
        return 100
    return 60 if len(a) >= STEM_MIN and len(b) >= STEM_MIN and not re.search(r"\d", a + b) and (a.startswith(b) or b.startswith(a)) else 0


def _raw(s):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", str(s or "")).lower())


def says_hub(s):
    """"hd" or "hub" among the words of a name: the sign of the hub itself."""
    return any(w in HUBBY for w in _raw(s))


def hubby(s):
    """A design name about the hub: the sign and one more word ("hub" alone says nothing)."""
    return says_hub(s) and len(_raw(s)) > 1


def nearest_dir(name, dirs, names=None):
    """The label of the direction a name belongs to (the same rule as nearestDir of lib.js): the words of the name against the words of the direction
    (its label, its folder, its sessions), the same word or its beginning; more shared words win; two directions equally near - "" (no guessing).
    A name with "hd" or "hub" goes to a direction with "hub" in its name only. dirs: [(key, label)], names: {key: [sessions]}."""
    w = list(dict.fromkeys(words_of(name)))
    hub = hubby(name)
    if not w and not hub:
        return ""
    best, tie = None, False
    for key, label in dirs:
        parts = list((names or {}).get(key, [])) + [label] + ([] if SHARED in key else [key.rsplit("/", 1)[-1]])
        if hub and not any(says_hub(x) for x in parts):
            continue
        own = list(dict.fromkeys(x for part in parts for x in words_of(part)))
        points, hit, used = 0, 0, set()
        for x in w:
            top, at = 0, ""
            for o in own:
                n = near(x, o)
                if n > top:
                    top, at = n, o
            if top:
                points, hit = points + top, hit + 1
                used.add(at)
        if not hit and not hub:
            continue
        score = points - (len(own) - len(used)) - (len(w) - hit)
        if best is None or score > best[0]:
            best, tie = (score, key, label), False
        elif score == best[0] and best[1] != key:
            tie = True
    return str(best[2])[:80] if best and not tie else ""


def task_near(name, folders):
    """A name that no direction owns but a task does (the same rule as taskNear of lib.js): the words of the name against the titles of the tasks;
    the direction that asked for the nearest tasks - its label, two directions equally near or nothing in common - "". folders: [(direction label, task title)]."""
    w = list(dict.fromkeys(words_of(name)))
    by = {}
    for label, title in folders or ():
        own = list(dict.fromkeys(words_of(title)))
        points = sum(max([0] + [near(x, o) for o in own]) for x in w)
        if points > by.get(label, 0):
            by[label] = points
    top = max(by.values(), default=0)
    best = [label for label, points in by.items() if points == top]
    return str(best[0]) if top and len(best) == 1 else ""


def project_label(path, title, dirs, names=None, folders=None):
    """The direction of a design that lies in no direction folder and was made by none: the project folder it was saved in (design/<project>/) - by that name
    only, the words of the title are no place on disk; a design in no project folder - by its title, else its file name; no direction owns the name -
    the direction of the task that does (folders: [(direction label, task title)])."""
    project = project_of(path)
    if project:
        return nearest_dir(project, dirs, names) or task_near(project, folders)
    base = os.path.splitext(os.path.basename(_key(path)))[0]
    return nearest_dir(title, dirs, names) or nearest_dir(base, dirs, names) or task_near(title, folders) or task_near(base, folders)


SHORT_MAX = 48
_TAIL = re.compile(r"[:\u2014\u2013]\s*(?:[A-Za-z]:[\\/]|[\\/~])|\s[A-Za-z]:[\\/]|\s/\S")
_END = " \t\n,;:.\u2014\u2013-"


def short_title(title):
    """The name of a task tile (the same rule as shortTitle of lib.js): the title cut where a path or a long tail begins, 48 signs at most."""
    x = re.sub(r"\s+", " ", str(title or "")).strip()
    m = _TAIL.search(x)
    if m and m.start() > 0:
        x = x[:m.start()].strip()
    x = x.rstrip(_END)
    if len(x) <= SHORT_MAX:
        return x
    at = x.rfind(" ", 0, SHORT_MAX + 1)
    return (x[:at] if at > SHORT_MAX / 2 else x[:SHORT_MAX]).rstrip(_END) + "\u2026"


def readable_slug(slug):
    """The folder of a task in a readable form (as readableSlug of lib.js): "poster-bf-sale" -> "Poster bf sale"."""
    x = re.sub(r"\s+", " ", re.sub(r"[-_]+", " ", str(slug or ""))).strip()
    return x[:1].upper() + x[1:]


HEADLINE_WORDS, HEADLINE_MAX = 4, 32
_BRIEF = re.compile(r"^(?:role|trial|task|brief|\u0440\u043e\u043b\u044c|\u0437\u0430\u0434\u0430\u0447\u0430)\s*:", re.I)


_TASK_ID = re.compile(r"\s*\([dmq]\d+\)|(?:^|\s)[dmq]\d{3,}(?=\s|$)", re.I)
_SERVICE = re.compile(r"^(?:задача владельца|задача от(?: .*)?|owner(?:'s)? task|task from(?: .*)?)$", re.I)


def headline_of(title):
    """The title of a task when it reads as a name and not as the start of a brief (as headlineOf of lib.js): a few words, not cut, no "Role:", no path;
    the id of the task ("(d95926)") and the service name of a task of the owner ("Owner task") are no name."""
    x = re.sub(r"\s+", " ", _TASK_ID.sub(" ", str(title or ""))).strip().rstrip(" \t\n,;:.—–-")
    if not x or _SERVICE.match(x) or len(x) > HEADLINE_MAX or "\u2026" in x or x.endswith("...") or _BRIEF.match(x) or short_title(x) != x:
        return ""
    return x if len(x.split(" ")) <= HEADLINE_WORDS else ""


def place_label(path, title="", task_title=""):
    """The tile of a design that no direction owns: named for its own task - the folder of the task (design/<task>/) in a readable form, else the title of the task
    when it is a headline, else the title of the design, else its file name; index.html is named by its folder (the same order as placeNameOf of lib.js)."""
    parts = [x for x in _key(path).split("/") if x]
    base = os.path.splitext(parts.pop() if parts else "")[0]
    if base == "index":
        base = parts.pop() if parts else ""
    return (readable_slug(project_of(path)) or headline_of(task_title) or short_title(title) or readable_slug(base) or "?")[:80]


SERVICE_KEY, DESIGNER_KEY = "service:", "designer:"   # the two common folders go to the other machine as keys: it names them in its own language
SERVICE_WORDS = {"cover", "icon", "icons", "preview", "stage", "test", "tests", "harness", "loader", "check"}
SERVICE_DIRS = {"work-tmp", "hub-plugins", "temp", "tmp"}
_DESIGNER = re.compile(r"^(?:ux-ui-designer|designer|graphic-designer|logo-designer|hd-edits)(?:-\d+)?$", re.I)   # UX/UI, banners and covers, marks
MAIN_DESIGNERS = ("ux-ui-designer", "designer")   # the UX/UI designer under its new name first, then the old one (a hub not yet renamed)


def main_designer(names):
    """The main designer among the hub's live sessions (gets the edits by default, places the designs, its folder is home): ux-ui-designer if the
    hub has it, else designer; neither - None (the same rule as mainDesigner of lib.js)."""
    have = set(names or ())
    return next((n for n in MAIN_DESIGNERS if n in have), None)


def raw_words(s):
    return [w for w in re.findall(r"[^\W_]+", unicodedata.normalize("NFC", str(s or "")).lower())]


def is_service(path):
    """A cover, an icon, a test page: made along the way, not for the owner (the same rule as isService of lib.js)."""
    project = project_of(path)
    if project:
        return any(w in SERVICE_WORDS for w in raw_words(project))
    parts = [x.lower() for x in _key(path).split("/") if x]
    name = parts.pop() if parts else ""
    if re.search(r"\.(?:svg|ico)$", name) or any(x in SERVICE_DIRS for x in parts):
        return True
    return any(w in SERVICE_WORDS for x in (os.path.splitext(name)[0], parts[-1] if parts else "") for w in raw_words(x))


def is_designer(session):
    """The designers' own sessions (ux-ui-designer, designer, graphic-designer, logo-designer) and the lanes of hand edits (the same rule as isDesigner of lib.js)."""
    return bool(_DESIGNER.match(str(session or "")))


def item_id(path):
    return hashlib.sha1(str(path).replace("\\", "/").lower().encode("utf-8")).hexdigest()[:16]


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def write_if_changed(path, text):
    """True if the file was written: the same content is never written again (a synced folder must not churn)."""
    data = text.encode("utf-8")
    try:
        with open(path, "rb") as f:
            if f.read() == data:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return True


EMPTY_PASSES = 3          # passes in a row with no design at all before the export is emptied (a restart of the process sees none for a while)


def export(root, rows, shoot, title=None, stamp=None, me=None, limit=SHOTS_PER_PASS, hub="", allow_empty=True):
    """One pass: rows - the registry listing of this machine (only designs whose file is here and may be shown);
    shoot(real, out) writes a JPEG to out (True - done); title(real) - the name of a design; stamp(real) - the edit time of the design.
    Returns {"written": bool, "shot": n, "left": n} - left: designs still without a fresh shot (the next pass takes them).
    No designs while the last export had some and allow_empty is off: nothing is touched - a process just started sees no files for a while, and an empty
    registry would erase the shots and hide this machine on the start screen of the others. No hub name (hub.json not read yet): the old one stays."""
    me = me or machine()
    mine = os.path.join(root, me)
    shots = os.path.join(mine, SHOTS)
    was = read_json(os.path.join(mine, FILE)) or {}
    old = {it["id"]: it for it in was.get("items", []) if isinstance(it, dict) and it.get("id")}
    if not rows and old and not allow_empty:
        return {"written": False, "shot": 0, "left": 0}
    hub = hub or was.get("hub") or ""
    items, shot, left = [], 0, 0
    for r in rows[:EXPORT_MAX]:
        real = os.path.expanduser(r["path"])
        iid = item_id(real)
        try:
            st = stamp(real) if stamp else os.path.getmtime(real)
        except OSError:
            continue
        prev = old.get(iid) or {}
        name = prev.get("name") if prev.get("stamp") == st else None
        if name is None:
            try:
                name = (title(real) if title else "") or ""
            except Exception:
                name = ""
        it = {"id": iid, "name": name, "file": os.path.basename(real), "session": r.get("session") or "", "ts": r.get("ts") or 0,
              "last": r.get("last") or 0, "stamp": st, "dir": str(r.get("dir") or "")[:80], "kind": os.path.splitext(real)[1].lower().lstrip("."), "shot": ""}
        out = os.path.join(shots, iid + ".jpg")
        fresh = prev.get("stamp") == st and prev.get("shot") and os.path.isfile(out)
        if fresh:
            it["shot"] = iid + ".jpg"
        elif prev.get("failed") == st:   # this version could not be shot: no Chrome run every pass for it
            it["failed"] = st
            if prev.get("shot") and os.path.isfile(out):
                it["shot"] = prev["shot"]
        elif shot < limit:
            shot += 1
            os.makedirs(shots, exist_ok=True)
            try:
                ok = shoot(real, out)
            except Exception as e:
                print(f"hub-design: peers: no shot of {real}: {e}", file=sys.stderr, flush=True)
                ok = False
            if ok and os.path.isfile(out):
                it["shot"] = iid + ".jpg"
            else:
                it["failed"] = st
                if prev.get("shot") and os.path.isfile(out):   # the old shot is better than none
                    it["shot"] = prev["shot"]
        else:
            if prev.get("shot") and os.path.isfile(out):
                it["shot"], it["stamp"] = prev["shot"], prev.get("stamp")
            left += 1
        items.append(it)
    keep = {it["shot"] for it in items if it["shot"]}
    try:
        for n in os.listdir(shots):
            if n not in keep and (SHOT_NAME.match(n) or n.endswith(".tmp")):
                os.remove(os.path.join(shots, n))
    except OSError:
        pass
    doc = {"v": 1, "machine": me, "os": this_os(), "hub": str(hub or "")[:80], "items": items}
    written = write_if_changed(os.path.join(mine, FILE), json.dumps(doc, ensure_ascii=False, indent=0, sort_keys=True))
    return {"written": written, "shot": shot, "left": left}


def peers(root, me=None):
    """The other machines in the folder: [{machine, os, items}] - items newest first, each with its shot file name (or "")."""
    me = me or machine()
    out = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for name in names:
        if name == me or not NAME.match(name):
            continue
        doc = read_json(os.path.join(root, name, FILE))
        if not doc or not isinstance(doc.get("items"), list):
            continue
        items = []
        for it in doc["items"][:PEER_MAX]:
            if not isinstance(it, dict) or not isinstance(it.get("id"), str) or (it.get("file") and not str(it["file"]).lower().endswith(DESIGN_TYPES)):
                continue
            shot = it.get("shot") if isinstance(it.get("shot"), str) and SHOT_NAME.match(it.get("shot") or "") else ""
            if shot and not os.path.isfile(os.path.join(root, name, SHOTS, shot)):
                shot = ""
            items.append({"id": it["id"][:40], "name": str(it.get("name") or "")[:200], "file": str(it.get("file") or "")[:200],
                          "session": str(it.get("session") or "")[:80], "ts": _num(it.get("ts")), "last": _num(it.get("last")),
                          "kind": str(it.get("kind") or "")[:8], "stamp": _num(it.get("stamp")), "dir": str(it.get("dir") or "")[:80], "shot": shot})
        items.sort(key=lambda x: x["last"] or x["ts"], reverse=True)
        out.append({"machine": name, "os": str(doc.get("os") or "")[:20], "hub": str(doc.get("hub") or "")[:80], "items": items})
    return out


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else 0


def shot_path(root, name, shot, me=None):
    """The real path of a shot of another machine, None if the names are not ours to serve."""
    if not root or not NAME.match(name or "") or not SHOT_NAME.match(shot or ""):
        return None
    real = os.path.join(root, name, SHOTS, shot)
    return real if os.path.isfile(real) else None


def run(get_root, listing, shoot, title, stamp, ready=lambda: True, every=EVERY, hub=lambda: ""):
    """The loop of a thread of the process: a pass every `every` seconds, sooner while shots are left."""
    empty = 0
    while True:
        wait = every
        try:
            root = get_root()
            if root and not ready():
                wait = 5   # the journal is still being read: look again soon, not in a minute
            elif root:
                rows = listing()
                empty = 0 if rows else empty + 1
                res = export(root, rows, shoot, title, stamp, hub=hub(), allow_empty=empty >= EMPTY_PASSES)
                if res["left"]:
                    wait = 5
        except Exception as e:
            print(f"hub-design: peers: {e}", file=sys.stderr, flush=True)
        time.sleep(wait)
