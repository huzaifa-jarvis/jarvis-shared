"""Judge an open loop whose Owner is a Claude session (PM step 3, 13 Dec 2026).
A loops.md row can name its owner as "<session id> <title>". This module says what that session is doing:
  finished (idle, last words are not a question), asking (idle/blocked, last words end in "?"),
  stuck (busy but its transcript is silent for STUCK_MIN minutes), gone (its process or background job is over).
Unknown or unreadable = None (never a guess, never an error). It only READS: `claude agents --json --all` output that the
caller passes in, the session's transcript file, and /proc (the same process check bin/finish-alert uses).
Switch: state/loopwatch-off turns it off in bin/watch and bin/status-note."""
import os, re, json, time, glob

STUCK_MIN = float(os.environ.get("PM_STUCK_MINUTES", "25"))


def off(home):
    return os.path.exists(os.path.join(home, "state", "loopwatch-off"))


def owned_loops(home):
    """[(n, title, owner_id, owner_text)] for open rows whose Owner starts with something id-like (hex id, uuid or local_...)."""
    out = []
    try:
        for line in open(os.path.join(home, "loops.md"), encoding="utf-8").read().splitlines():
            if not re.match(r"^\|\s*\d+\s*\|", line):
                continue
            c = [x.strip() for x in line.strip().strip("|").split("|")]
            if len(c) < 8 or c[4].upper().startswith("DONE") or c[7] in ("", "-"):
                continue
            tok = c[7].split()[0]
            if re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})?|local_[0-9a-f-]{8,}", tok):
                out.append((c[0], c[2], tok, c[7]))
    except Exception:
        pass
    return out


def find_session(sessions, owner_id):
    for s in sessions:
        sid, uid = str(s.get("id") or ""), str(s.get("sessionId") or "")
        if owner_id in (sid, uid) or (len(owner_id) >= 8 and uid.startswith(owner_id)):
            return s
    return None


def proc_is_claude(pid):
    """Same test as bin/finish-alert: the pid is alive and its program is `claude`."""
    try:
        a = open(f"/proc/{int(pid)}/cmdline", "rb").read().split(b"\0")
        return os.path.basename(a[0].decode("utf-8", "replace")) == "claude"
    except Exception:
        return False


def transcript(s, projects=None):
    slug = re.sub(r"[^A-Za-z0-9]", "-", s.get("cwd") or "")
    return os.path.join(projects or os.path.expanduser("~/.claude/projects"), slug, f"{s.get('sessionId', '')}.jsonl")


def last_words(path):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2); f.seek(max(0, f.tell() - 400_000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except Exception:
        return None
    for l in reversed(lines):
        try:
            d = json.loads(l)
        except Exception:
            continue
        if d.get("type") != "assistant":
            continue
        c = d.get("message", {}).get("content")
        t = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text") if isinstance(c, list) else str(c or "")
        if t.strip():
            return t.strip()
    return ""


def find_transcript(owner_id, projects=None):
    """~/.claude/projects/*/<uuid>.jsonl for a session that `claude agents` does not list (desktop-app sessions never
    are). A short 8-hex id matches the newest <id>*.jsonl. None when there is no such file."""
    if not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})?", owner_id):
        return None
    root = projects or os.path.expanduser("~/.claude/projects")
    hits = glob.glob(os.path.join(root, "*", f"{owner_id}.jsonl")) or glob.glob(os.path.join(root, "*", f"{owner_id}*.jsonl"))
    try:
        return max(hits, key=os.path.getmtime) if hits else None
    except Exception:
        return None


def mid_turn(path):
    """True only when the transcript plainly stops mid-turn: the last user/assistant record is his message or a tool
    result still waiting for Claude, or Claude's own tool call. A finished turn ends with Claude's text (end_turn)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2); f.seek(max(0, f.tell() - 400_000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except Exception:
        return False
    for l in reversed(lines):
        try:
            d = json.loads(l)
        except Exception:
            continue
        if d.get("type") == "user":
            return True
        if d.get("type") == "assistant":
            m = d.get("message") or {}
            c = m.get("content")
            tool = isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_use" for b in c)
            return tool or m.get("stop_reason") == "tool_use"
    return False


def judge_unlisted(owner_id, projects=None, now=None):
    """A session missing from `claude agents` (desktop app, or a CLI chat that closed): judged from its transcript.
    No transcript at all = DIED (gone)."""
    path = find_transcript(owner_id, projects)
    if not path:
        return "DIED", "its session is not listed and has no transcript (gone)", "gone"
    try:
        mt = os.path.getmtime(path)
    except Exception:
        return None
    sig = f"transcript:{int(mt)}"
    silent = ((now or time.time()) - mt) / 60
    if mid_turn(path):
        if silent >= STUCK_MIN:
            return "STUCK", f"its transcript stops mid-turn and is silent for {int(silent)} minutes", sig
        return None                          # still working
    if silent < 1:
        return None                          # written in the last minute: may still be mid-answer
    words = last_words(path)
    quote = (words or "")[-200:].replace("\n", " ")
    if words and words.rstrip().endswith("?"):
        return "ASKING", f"it stopped on a question: \"{quote}\"", sig
    return "FINISHED", f"it is idle and its last words are not a question: \"{quote[:120]}\"", sig


def judge(owner_id, sessions, projects=None, alive=proc_is_claude, now=None):
    """-> (event, detail, signature) with event in FINISHED/ASKING/STUCK/DIED(=gone), or None when working or unknown.
    `sessions` is the parsed list from `claude agents --json --all`, or None when it could not be read (-> None)."""
    if sessions is None:
        return None
    s = find_session(sessions, owner_id)
    if not s:
        if owner_id.startswith("local_"):
            return None                      # a desktop-app session: not in `claude agents`, cannot tell
        return judge_unlisted(owner_id, projects, now)   # desktop-app uuids are never listed: read the transcript
    path = transcript(s, projects)
    try:
        mt = os.path.getmtime(path)
    except Exception:
        mt = 0
    sig = f"{s.get('state') or s.get('status')}:{int(mt)}"
    words = last_words(path)
    asks = bool(words) and words.rstrip().endswith("?")
    quote = (words or "")[-200:].replace("\n", " ")
    if s.get("kind") == "interactive":
        if not alive(s.get("pid")):
            return "DIED", "its Claude process is gone", sig + ":gone"
        busy = s.get("status") == "busy"
    else:
        st = s.get("state")
        if st == "stopped":
            return "DIED", "the session was stopped", sig
        if st == "blocked":
            return "ASKING", f"it is blocked, last words: \"{quote}\"", sig
        busy = st not in ("done",)
    if busy:
        silent = ((now or time.time()) - mt) / 60 if mt else 0
        if silent >= STUCK_MIN:
            return "STUCK", f"busy but silent for {int(silent)} minutes", sig
        return None
    if asks:
        return "ASKING", f"it stopped on a question: \"{quote}\"", sig
    return "FINISHED", f"it is idle and its last words are not a question: \"{quote[:120]}\"", sig


def judge_all(home, sessions, **kw):
    """[(n, title, owner_text, event, detail, signature)] for every owned open loop. Never raises."""
    out = []
    if off(home):
        return out
    for n, title, oid, otext in owned_loops(home):
        try:
            v = judge(oid, sessions, **kw)
        except Exception:
            v = None
        if v:
            out.append((n, title, otext, v[0], v[1], v[2]))
    return out
