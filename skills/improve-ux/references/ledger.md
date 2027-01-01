# Findings ledger — progressive passes per target

> The memory that makes improvement *progressive*: each target keeps a ledger
> of found issues, severities and statuses. Re-invocations continue the last
> pass instead of restarting from zero.

Path: `~/.local/share/skale-skills/improve-ux/targets/<name>.json`. Without
`--target`, the ledger of the current project is used: the one started in this
folder (or a parent, up to the git root), else one named after it. `add` starts
one named after the project if there is none. Every command prints the ledger it
wrote to.

```bash
improve-ux ledger init "Checkout page" --stack "React + Tailwind"
improve-ux ledger add "submit button 32×20px" --severity blocker --topic a11y --citation "WCAG 2.5.5"
improve-ux ledger set F1 fixed --fix "padded to 44×44"   # several ids at once: set F1 F2 fixed
improve-ux ledger set F1 open                            # a regression reopens it
improve-ux ledger show                                   # open items first, blockers on top
```

## Schema

```json
{
  "target": "klark0 checkout page",
  "stack": "React + Tailwind + shadcn",
  "dir": "/Users/me/code/klark0",
  "passes": [
    {
      "date": "2026-09-12",
      "scope": "checkout form",
      "findings": [
        { "id": "F1", "severity": "blocker", "topic": "a11y",
          "issue": "submit button 32×20px", "fix": "padded to 44×44",
          "citation": "WCAG 2.5.5", "status": "fixed" },
        { "id": "F2", "severity": "minor", "topic": "motion",
          "issue": "drawer 400ms linear", "fix": null,
          "citation": "sota/motion.md", "status": "open" }
      ]
    }
  ]
}
```

## Protocol

1. **Read the ledger first.** A target with a ledger continues its last pass —
   open items come before new discovery.
2. **Verify claimed `fixed` items still hold** (spot-check + axe); regressions
   reopen the finding (`ledger set F1 open`).
3. New findings get ids `F<n>` (per target, monotonic — never reuse).
4. Severity ladder: **blocker** (a11y fail / unusable) > **major**
   (hierarchy or interaction broken) > **minor** (polish).
5. Deferred work stays `open` — the next pass starts exactly there.
6. Append passes; never rewrite history.
7. The cap of ~7 counts **kept** changes (`fixed`) per pass. Open findings may be
   more. Over the cap: stop, or start the next pass with `--scope "<area>"`.
