# Verify — screenshots + axe-core

> Load at workflow step 5. Nothing is "done" until verified.

## Screenshot loop (rodney — headless Chrome)

```bash
export RODNEY_SESSION=improve-ux-<project>      # own browser; `stop` never closes someone else's
rodney start
rodney open file:///abs/path/to/page.html      # or http://localhost:3000/page
rodney waitstable
rodney screenshot -w 1280 -h 900 before.png
# ...apply the change...
rodney reload --hard && rodney waitstable
rodney screenshot -w 1280 -h 900 after.png
improve-ux axe                                  # before stopping, see below
rodney stop                                     # ALWAYS stop when done
```

View both screenshots — the intended change should be visible and **nothing
else should have moved**.

## axe-core (a11y gate)

```bash
improve-ux axe      # checks the page open in rodney (same RODNEY_SESSION)
```

Lists every violation with its place; exit 1 when one is `serious` or
`critical`. Works on pages that forbid foreign scripts, too. Needs network once,
then axe-core comes from the cache.

**Gate:** zero violations with `impact` `serious`/`critical` before a pass is
done. Record remaining `moderate`/`minor` items in the findings ledger.

## No rodney available?

Ask the user to eyeball the before/after, or use any headless browser — but
never skip the axe check silently; say so and mark the pass unverified in the
ledger.
