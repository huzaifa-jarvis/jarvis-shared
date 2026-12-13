"""Client PMs and the General PM (PM step 4, 2026).

A client PM is defined by ONE file, pm/<tag>/role.md: a small header block (name, folder, model, effort, work)
between two '---' lines, then the role and standing rules in plain words. The folder name IS the tag used in the
PM column of loops.md, so renaming a client = renaming its folder (and re-tagging its rows with bin/loop).
The General PM is the existing Alpha (tmux `alpha`); its tag is `general` and it is never a folder here.

Who is asking: the environment variable PM_TAG (set by `bin/pm start` inside a client PM session). Not set =
the boss or the owner's own terminal = the General PM.

Switch: state/use.clientpms. Absent = off: nothing here restricts or regroups anything (everything behaves as before).
Pure helpers: they never raise on a bad config (an unreadable role file is just left out)."""
import os, re, glob

GENERAL = "general"
TAG_RE = re.compile(r"^[a-z][a-z0-9-]{1,23}$")
DEFAULTS = {"model": "sonnet", "effort": "medium"}


def on(home):
    return os.path.exists(os.path.join(home, "state", "use.clientpms"))


def pm_dir(home):
    return os.environ.get("PM_DIR") or os.path.join(home, "pm")


def parse_role(path):
    """-> dict with header keys plus 'body' (the role text). None if unreadable or no header."""
    try:
        text = open(path, encoding="utf-8").read()
    except Exception:
        return None
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if not m:
        return None
    d = dict(DEFAULTS)
    for line in m.group(1).splitlines():
        if ":" in line and not line.strip().startswith("#"):
            k, v = line.split(":", 1)
            d[k.strip().lower()] = v.strip()
    d["body"] = m.group(2).strip()
    return d


def clients(home):
    """{tag: config} for every pm/<tag>/role.md whose folder name is a valid tag (not 'general')."""
    out = {}
    for path in sorted(glob.glob(os.path.join(pm_dir(home), "*", "role.md"))):
        tag = os.path.basename(os.path.dirname(path))
        if tag == GENERAL or not TAG_RE.match(tag):
            continue
        d = parse_role(path)
        if d is None:
            continue
        d["tag"] = tag
        d["role_file"] = path
        d.setdefault("name", tag.capitalize())
        d["folder"] = os.path.expanduser(d.get("folder") or os.path.dirname(path))
        out[tag] = d
    return out


def actor():
    """The PM tag of whoever runs this command: PM_TAG, else the General PM."""
    a = (os.environ.get("PM_TAG") or "").strip().lower()
    return a or GENERAL


def row_pm(cell):
    """A row's PM cell -> tag. Empty or '-' means the General PM's row."""
    c = (cell or "").strip().lower()
    return c if c and c != "-" else GENERAL


def may_change(who, row_tag):
    """The rule, in one place: the General PM may change every row; a client PM only rows tagged with its own tag."""
    return who == GENERAL or who == row_tag


def may_set_pm(who, row_tag, new_tag):
    """Changing a row's PM tag (passing it to another PM) is the General PM's job. A client PM may only 'set' its own tag."""
    if who == GENERAL:
        return True
    return new_tag == who and row_tag == who


def counts(rows, sessions_verdicts=None):
    """rows: loops.md rows (lists, v2 width). -> {tag: {'open','asking','stuck','overdue','items'}} for open rows.
    sessions_verdicts: optional {item number: event} from lib/jsessionloop (ASKING/STUCK/DIED/FINISHED)."""
    import datetime
    out = {}
    today = datetime.date.today()
    for r in rows:
        if len(r) < 5 or r[4].upper().startswith("DONE"):
            continue
        tag = row_pm(r[10] if len(r) > 10 else "")
        c = out.setdefault(tag, {"open": 0, "asking": 0, "stuck": 0, "overdue": 0, "items": []})
        c["open"] += 1
        c["items"].append(r[0])
        st = r[4]
        ev = (sessions_verdicts or {}).get(r[0])
        if re.search(r"ask|question|need|wait", st, re.I) or ev == "ASKING":
            c["asking"] += 1
        if re.search(r"stuck|blocked|died", st, re.I) or ev in ("STUCK", "DIED"):
            c["stuck"] += 1
        try:
            if len(r) > 9 and r[9] not in ("", "-") and datetime.date.fromisoformat(r[9]) < today:
                c["overdue"] += 1
        except ValueError:
            pass
    return out


def overview_lines(rows, cfg, running=None, sessions_verdicts=None):
    """One line per client PM (configured ones first, then any unknown tag found in the file), then the General PM.
    running: {tag: text} about each PM session (e.g. 'session up since 09:10'), optional."""
    c = counts(rows, sessions_verdicts)
    lines = []
    empty = {"open": 0, "asking": 0, "stuck": 0, "overdue": 0, "items": []}
    tags = list(cfg) + sorted(t for t in c if t not in cfg and t != GENERAL)
    for tag in tags + [GENERAL]:
        x = c.get(tag, empty)
        name = cfg[tag].get("name", tag) if tag in cfg else ("Alpha" if tag == GENERAL else "not configured")
        bits = [f"{x['open']} open", f"{x['asking']} asking", f"{x['stuck']} stuck"]
        if x["overdue"]:
            bits.append(f"{x['overdue']} overdue")
        sess = (running or {}).get(tag, "")
        items = (" (#" + ", #".join(x["items"][:8]) + (" ..." if len(x["items"]) > 8 else "") + ")") if x["items"] else ""
        lines.append(f"{tag} ({name}): " + ", ".join(bits) + items + (f"; {sess}" if sess else ""))
    return lines


# --- The inbox: how the General PM hands a task down without typing into another window (2026) ---
# pm/<tag>/inbox.md, written only by `bin/pm assign`; the client PM marks an entry taken with `bin/pm inbox --take <item>`.
# Each entry starts with a line '## #<item> | new|taken | <stamp>'.
INBOX_RE = re.compile(r"^## #(\d+) \| (new|taken) \| (.*)$", re.M)


def active(c):
    """A client is active unless its role file says 'active: no'."""
    return (c.get("active") or "yes").strip().lower() not in ("no", "false", "off", "0")


def inbox_path(home, tag):
    return os.path.join(pm_dir(home), tag, "inbox.md")


def inbox(home, tag):
    """[{'item','state','stamp','task'}] in file order. [] when there is no inbox. Never raises."""
    try:
        text = open(inbox_path(home, tag), encoding="utf-8").read()
    except Exception:
        return []
    out = []
    ms = list(INBOX_RE.finditer(text))
    for i, m in enumerate(ms):
        body = text[m.end(): ms[i + 1].start() if i + 1 < len(ms) else len(text)]
        t = re.search(r"^Task: (.*)$", body, re.M)
        out.append({"item": m.group(1), "state": m.group(2), "stamp": m.group(3).strip(), "task": t.group(1).strip() if t else ""})
    return out
