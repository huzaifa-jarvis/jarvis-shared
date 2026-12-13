"""PM step 4: client PMs and the General PM. Switch state/use.clientpms; a fake client 'acme', fake tmux, never a real PM.

Run: python3 -m unittest tests/test_clientpms.py
"""
import json, os, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOOPS = """# Open items

| # | Project | Item | Done when | Status | Next step | Touched | Owner | Kind | Due | PM |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | - | Boss row | x | waiting | - | 2026-12-13 | - | - | - | - |
| 2 | acme | Acme row | x | waiting | - | 2026-12-13 | - | - | - | acme |
| 3 | zeta | Zeta row | x | asking | - | 2026-12-13 | - | - | - | zeta |
"""
ROLE = """---
name: {name}
folder: {folder}
model: sonnet
effort: medium
work: {work}
---
# {name} PM
Fake role for tests.
"""
FAKE_TMUX = """#!/bin/sh
echo "$@" >> "$FAKE_DIR/tmux.log"
case "$1" in
  has-session) [ -f "$FAKE_DIR/up" ] && exit 0; exit 1 ;;
  new-session) touch "$FAKE_DIR/up"; exit 0 ;;
  list-panes) echo claude; exit 0 ;;
  capture-pane) [ -f "$FAKE_DIR/pane" ] && cat "$FAKE_DIR/pane"; exit 0 ;;
esac
exit 0
"""


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); os.makedirs(self.d + "/state")
        open(self.d + "/loops.md", "w").write(LOOPS)
        open(self.d + "/CLAUDE.md", "w").write("# boss\n\n## New rules\n- 2026: test rule one.\n")
        self.pmdir = self.d + "/pm"
        for tag, name in (("acme", "Acme"), ("zeta", "Zeta")):
            os.makedirs(f"{self.pmdir}/{tag}/work")
            open(f"{self.pmdir}/{tag}/role.md", "w").write(ROLE.format(name=name, folder=f"{self.pmdir}/{tag}/work", work="tests"))
        open(self.pmdir + "/PM.md", "w").write("Shared PM rules for tests.\n")
        tm = self.d + "/faketmux"
        with open(tm, "w") as f: f.write(FAKE_TMUX)
        os.chmod(tm, 0o755)
        self.env = dict(os.environ, PM_HOME=self.d, PM_DIR=self.pmdir, PM_LOOP_SPEAK="0",
                        PM_NO_FACTS="1", PM_TMUX=tm, FAKE_DIR=self.d, PM_CLAUDE="/bin/true", PM_TRUST_WAIT="0",
                        PM_PROOF_SECONDS="3", PM_HOUR="12", PM_STATUS_CLAUDE="/bin/false")
        self.env.pop("PM_TAG", None)

    def on(self): open(self.d + "/state/use.clientpms", "w").close()
    def run_(self, tool, *a, who=None, inp=None):
        env = dict(self.env)
        if who: env["PM_TAG"] = who
        return subprocess.run([sys.executable, f"{ROOT}/bin/{tool}", *a], capture_output=True, text=True, env=env, input=inp)
    def loop(self, *a, who=None): return self.run_("loop", *a, who=who)
    def pm(self, *a, who=None, inp=None): return self.run_("pm", *a, who=who, inp=inp)
    def text(self): return open(self.d + "/loops.md").read()

    # --- switch off: old behaviour ---
    def test_off_client_can_still_write_as_before(self):
        r = self.loop("update", "1", "--status", "doing", who="acme")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("| 1 | - | Boss row | x | doing |", self.text())

    def test_off_pm_start_refused(self):
        r = self.pm("start", "acme")
        self.assertNotEqual(r.returncode, 0); self.assertIn("off", r.stderr)
        self.assertFalse(os.path.exists(self.d + "/tmux.log"))

    # --- ownership in bin/loop ---
    def test_client_cannot_touch_other_rows(self):
        self.on(); before = self.text()
        for args in (("update", "3", "--status", "x"), ("done", "3"), ("update", "1", "--status", "x"), ("touch", "1")):
            r = self.loop(*args, who="acme")
            self.assertNotEqual(r.returncode, 0, args); self.assertIn("Nothing changed", r.stderr + r.stdout)
        self.assertEqual(self.text(), before)

    def test_client_edits_own_row_but_cannot_move_it(self):
        self.on()
        self.assertEqual(self.loop("update", "2", "--status", "doing", who="acme").returncode, 0)
        self.assertIn("| Acme row | x | doing |", self.text())
        r = self.loop("update", "2", "--pm", "zeta", who="acme")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("| acme |", self.text().splitlines()[5])

    def test_client_add_is_tagged_and_cannot_add_for_others(self):
        self.on()
        r = self.loop("add", "Acme new", who="acme"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.text().rstrip().endswith("| acme |"))
        self.assertNotEqual(self.loop("add", "Sneaky", "--pm", "zeta", who="acme").returncode, 0)
        self.assertNotIn("Sneaky", self.text())

    def test_general_reassigns_and_unknown_pm_refused(self):
        self.on()
        self.assertEqual(self.loop("update", "1", "--pm", "zeta").returncode, 0)
        self.assertIn("| Boss row |", self.text()); self.assertTrue(self.text().splitlines()[4].endswith("| zeta |"))
        r = self.loop("update", "2", "--pm", "nobody")
        self.assertNotEqual(r.returncode, 0); self.assertIn("No PM called", r.stderr + r.stdout)

    def test_list_filtered(self):
        self.on()
        o = self.loop("list", who="acme").stdout
        self.assertIn("Acme row", o); self.assertNotIn("Zeta row", o); self.assertNotIn("Boss row", o)
        g = self.loop("list").stdout
        self.assertIn("Zeta row", g); self.assertIn("Boss row", g)
        self.assertIn("Zeta row", self.loop("list", "--pm", "zeta").stdout)
        self.assertNotIn("Acme row", self.loop("list", "--pm", "zeta").stdout)

    # --- bin/pm ---
    def test_list_status_overview(self):
        self.on()
        l = self.pm("list").stdout; self.assertIn("acme: Acme", l); self.assertIn("zeta: Zeta", l)
        self.assertIn("acme", self.pm("status").stdout)
        o = self.pm("overview", "--fast").stdout
        self.assertIn("acme (Acme): 1 open, 1 asking", o); self.assertIn("zeta (Zeta): 1 open, 1 asking", o); self.assertIn("general", o)
        mine = self.pm("overview", "--fast", who="acme").stdout
        self.assertIn("acme", mine); self.assertNotIn("zeta", mine)

    def test_prompt_has_rules(self):
        p = self.pm("prompt", "acme").stdout
        self.assertIn("Shared PM rules", p); self.assertIn("test rule one", p); self.assertIn("Fake role", p)

    def test_dry_run_writes_nothing(self):
        self.on()
        r = self.pm("start", "acme", "--dry-run"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DRY RUN", r.stdout); self.assertIn("PM_TAG=acme", r.stdout); self.assertIn("pm-acme", r.stdout)
        self.assertFalse(os.path.exists(self.d + "/state/pm"))
        self.assertNotIn("new-session", open(self.d + "/tmux.log").read() if os.path.exists(self.d + "/tmux.log") else "")

    def test_start_with_fake_tmux(self):
        self.on()
        r = self.pm("start", "acme"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("STARTED", r.stdout)
        log = open(self.d + "/tmux.log").read()
        self.assertIn("new-session -d -s pm-acme", log); self.assertIn("PM_TAG=acme", log); self.assertIn("--model sonnet", log)
        self.assertEqual(json.load(open(self.d + "/state/pm/acme.json"))["state"], "running")
        self.assertIn("test rule one", open(self.d + "/state/pm/acme.system.md").read())
        r2 = self.pm("start", "acme"); self.assertNotEqual(r2.returncode, 0); self.assertIn("already running", r2.stderr)

    def test_start_refusals(self):
        self.on()
        self.assertIn("Only the General PM", self.pm("start", "zeta", who="acme").stderr)
        open(self.d + "/STOP", "w").close()
        self.assertIn("STOP", self.pm("start", "acme").stderr)
        self.assertNotEqual(self.pm("start", "nobody").returncode, 0)
        self.assertNotIn("new-session", open(self.d + "/tmux.log").read() if os.path.exists(self.d + "/tmux.log") else "")

    # --- status-note and watch ---
    def test_status_note_client_quiet_when_off(self):
        self.assertEqual(self.run_("status-note", "--peek", "--pm-hook", who="acme", inp="{}").stdout.strip(), "")

    def fake_full_client(self):
        """A fake client 'fakeco' started from the REAL pm/PM.md, with a rulebook to inherit and a team, one member missing."""
        for f in ("PM.md", "settings-pm.json"):
            with open(f"{ROOT}/pm/{f}") as src, open(f"{self.pmdir}/{f}", "w") as dst: dst.write(src.read())
        ag = self.d + "/agents"; os.makedirs(ag)
        for n in ("alpha-verifier", "fake-builder"):
            open(f"{ag}/{n}.md", "w").write(f"---\nname: {n}\ndescription: The {n} test agent.\n---\nbody\n")
        open(self.d + "/rulebook.md", "w").write("---\nname: old-boss\nmodel: fable\n---\nOLD BOSS RULE: log every choice in FAKE-DECISIONS.\n")
        os.makedirs(f"{self.pmdir}/fakeco/work/docs")
        open(f"{self.pmdir}/fakeco/work/docs/STATUS.md", "w").write("status\n")
        open(f"{self.pmdir}/fakeco/role.md", "w").write(
            "---\nname: Fakeco\nfolder: " + f"{self.pmdir}/fakeco/work" + "\nwork: tests\n"
            "status: " + f"{self.pmdir}/fakeco/work/docs/STATUS.md" + "\n"
            "decisions: " + f"{self.pmdir}/fakeco/work/docs/FAKE-DECISIONS.md" + "\nids: F\n"
            "inherit: " + self.d + "/rulebook.md\nteam: fake-builder, alpha-verifier, ghost-agent\n---\n# Fakeco PM\nFake role.\n")
        self.env["PM_AGENTS_DIR"] = ag

    def test_assembled_prompt_is_the_full_boss(self):
        self.fake_full_client()
        p = self.pm("prompt", "fakeco").stdout
        for want in ("<Your name> PM, <Weekday D Month YYYY>", "Startup routine", "You decide (inherited from learn-pm)",
                     "Hard stops", "Needs owner", "Audit, do not trust", "alpha-verifier", "T0 Answer", "T1 Single job",
                     "T2 Small team", "T3 Programme", "Loops with an owner", "--owner", "done-guard", "I don't know yet",
                     "Client standing rules", "One PM a day", "Do NOT run `bin/watch`", "Never git push",
                     "Nothing leaves the laptop without the owner's yes", "Never start, stop or type into other Claude sessions",
                     "test rule one", "Fake role.",
                     "`fake-builder`: The fake-builder test agent.", "`ghost-agent`: NOT INSTALLED",
                     "FAKE-DECISIONS.md` (does not exist yet", "docs/STATUS.md`\n", "`F-001`",
                     "Your rulebook (inherited in full", "OLD BOSS RULE", "you launch them yourself"):
            self.assertIn(want, p, want)
        self.assertNotIn("model: fable", p)                       # the rulebook's header is not copied
        self.assertLess(p.index("Hard rules"), p.index("OLD BOSS RULE"))   # safety rules come before the rulebook

    def test_dry_run_of_full_boss_writes_nothing_and_warns(self):
        self.fake_full_client(); self.on()
        r = self.pm("start", "fakeco", "--dry-run"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("team of 3, rulebook from", r.stdout); self.assertIn("not installed: ghost-agent", r.stdout)
        self.assertIn("decisions file", r.stdout); self.assertIn("--settings", r.stdout)
        self.assertFalse(os.path.exists(self.d + "/state/pm"))
        self.assertFalse(os.path.exists(f"{self.pmdir}/fakeco/work/docs/FAKE-DECISIONS.md"))   # the PM creates it, not pm

    def assign(self, *extra, who=None):
        return self.pm("assign", "acme", "Fix the  sign-up\nbutton", "--done", "button works on staging", *extra, who=who)

    def test_assign_creates_loop_and_inbox(self):
        self.on()
        r = self.assign(); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ASSIGNED: item #4 to the Acme PM", r.stdout); self.assertIn("NOT running", r.stdout)
        self.assertIn("bin/pm start acme", r.stdout)
        row = [l for l in self.text().splitlines() if l.startswith("| 4 |")][0]
        self.assertIn("Fix the sign-up button", row); self.assertTrue(row.rstrip().endswith("| acme |")); self.assertIn("| order |", row)
        box = open(self.pmdir + "/acme/inbox.md").read()
        self.assertIn("## #4 | new |", box); self.assertIn("Task: Fix the sign-up button", box)
        self.assertFalse(os.path.exists(self.d + "/tmux.log") and "new-session" in open(self.d + "/tmux.log").read())
        open(self.d + "/up", "w").close()                      # fake tmux: the PM session is up
        r = self.pm("assign", "acme", "Second", "--done", "x"); self.assertIn("is running", r.stdout)
        self.assertEqual(len(__import__("re").findall(r"^## #", open(self.pmdir + "/acme/inbox.md").read(), 8)), 2)
        self.assertIn("inbox: 2 not taken yet", self.pm("overview", "--fast").stdout)

    def test_assign_wakes_idle_beta_only(self):
        self.on(); open(self.d + "/up", "w").close()
        r = self.assign(); self.assertIn("woke it", r.stdout)
        log = open(self.d + "/tmux.log").read(); self.assertIn("send-keys", log); self.assertIn("pm inbox", log)
        r = self.run_("pm", "assign", "acme", "Third", "--done", "x"); self.assertEqual(r.returncode, 0)
        env = dict(self.env, PM_NUDGE="0")
        r = subprocess.run([sys.executable, f"{ROOT}/bin/pm", "assign", "acme", "Fourth", "--done", "x"], capture_output=True, text=True, env=env)
        self.assertIn("Waking is off", r.stdout)

    def test_start_reports_trust_question(self):
        self.on(); self.assign()
        open(self.d + "/pane", "w").write("Quick safety check: Is this a project you trust?\n Yes, I trust this folder\n")
        r = self.pm("start", "acme"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WAITING", r.stdout); self.assertNotIn("STARTED:", r.stdout)
        self.assertEqual(json.load(open(self.d + "/state/pm/acme.json"))["state"], "waiting-trust")

    def test_start_refused_with_no_work(self):
        self.on()
        self.loop("done", "2")                                  # acme's only open loop
        r = self.pm("start", "acme"); self.assertNotEqual(r.returncode, 0); self.assertIn("nothing to do", r.stderr)
        self.assign()
        r = self.pm("start", "acme"); self.assertEqual(r.returncode, 0, r.stderr)

    def test_new_beta(self):
        self.on(); os.makedirs(self.d + "/proj")
        r = self.pm("new", "proj", "--dir", self.d + "/proj", "--name", "Proj"); self.assertEqual(r.returncode, 0, r.stderr)
        role = open(self.pmdir + "/proj/role.md").read(); self.assertIn("active: no", role); self.assertIn("name: Proj", role)
        self.assertIn("proj", self.pm("list").stdout)
        self.assertNotEqual(self.pm("new", "proj", "--dir", self.d + "/proj").returncode, 0)
        self.assertNotEqual(self.pm("new", "x y", "--dir", self.d + "/proj").returncode, 0)
        self.assertNotEqual(self.pm("new", "p2", "--dir", self.d + "/nope").returncode, 0)
        self.assertNotEqual(self.pm("new", "p3", "--dir", self.d + "/proj", who="acme").returncode, 0)

    def test_assign_refusals(self):
        before = self.text()
        r = self.assign(); self.assertNotEqual(r.returncode, 0); self.assertIn("off", r.stderr)
        self.on()
        r = self.assign(who="zeta"); self.assertNotEqual(r.returncode, 0); self.assertIn("Only the General PM", r.stderr)
        open(f"{self.pmdir}/acme/role.md", "w").write(ROLE.format(name="Acme", folder=f"{self.pmdir}/acme/work", work="t").replace("effort: medium", "effort: medium\nactive: no"))
        r = self.assign(); self.assertNotEqual(r.returncode, 0); self.assertIn("not active", r.stderr)
        self.assertNotEqual(self.pm("start", "acme").returncode, 0)
        self.assertNotEqual(self.pm("assign", "zeta", "x").returncode, 0)                 # no --done
        self.assertNotEqual(self.pm("assign", "nobody", "x", "--done", "y").returncode, 0)
        self.assertEqual(self.text(), before); self.assertFalse(os.path.exists(self.pmdir + "/acme/inbox.md"))

    def test_inbox_stop_hook_nudges_once(self):
        self.on(); self.assign()
        self.assertEqual(self.pm("inbox", "--stop-hook", inp="{}").stdout, "")             # the boss: nothing
        self.assertEqual(self.pm("inbox", "--stop-hook", who="acme", inp='{"stop_hook_active": true}').stdout, "")
        out = self.run_("pm", "inbox", "--stop-hook", who="acme", inp="{}").stdout
        d = json.loads(out); self.assertEqual(d["decision"], "block"); self.assertIn("#4", d["reason"])
        self.assertEqual(self.pm("inbox", "--stop-hook", who="acme", inp="{}").stdout, "")  # once per task
        self.assertEqual(self.pm("inbox", "--stop-hook", who="zeta", inp="{}").stdout, "")


if __name__ == "__main__":
    unittest.main()
