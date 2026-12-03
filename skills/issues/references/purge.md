# Purge: snapshots, recovery, background

`purge` deletes the live file everywhere — but snapshots each doomed file
first: ONE manual git commit right before deletion, single-writer. The
2026-10-21 autocommit ban stays intact; that ban is about hourly TIMERS
racing the synced `.git`, not about hand-commits.

## Recovery

```bash
git -C ~/code/skaleshare/works log --grep=purge-snapshot
git -C ~/code/skaleshare/works checkout <hash> -- <file>
```

No git repo above the board → purge warns and stays final.

## Background

`~/configs/machines/skaleshare-works-no-autocommit.md`
