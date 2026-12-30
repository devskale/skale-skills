# Site Compatibility

Tested tool rankings for popular sites.

## Summary

| Site | Best Tool | Fallback | Notes |
|------|-----------|----------|-------|
| Reddit | w3m | lynx, markdown | jina blocked |
| StackOverflow | markdown | jina | 403 for local readers, third party needed |
| Hacker News | w3m | lynx | w3m cleanest |
| GitHub | defuddle | render | defuddle: local, README-only, no rate limits |
| Python Docs | defuddle | render | defuddle: content-only markdown |
| Wikipedia | defuddle | render, w3m | local, same text as jina (2026-12: 4136 vs 4150 words) |
| Medium | defuddle | render, jina | full article locally (2026-12) |
| MDN | defuddle | render | defuddle: content-only, half the size |

## Tool Ranking

Order of the automatic choice. 16 pages compared 2026-12: defuddle returned about
the same text as jina on most, in 1–2 s, without showing the URL to anyone.

| Rank | Tool | Best For |
|------|------|----------|
| 1 | defuddle | Articles, docs, GitHub, Wikipedia (local) |
| 2 | w3m, lynx | Reddit, HN, text sites (local) |
| 3 | render | Pages that need JavaScript (local Chrome + defuddle, 3–5 s); then directly after defuddle |
| 4 | jina, markdown | Sites that block local readers, public PDFs (third party) |
| 5 | chawan | Visual debugging only |

## Site-Specific Notes

### Reddit
- **jina**: ❌ Blocked ("You've been blocked by network security")
- **markdown**: ⚠️ Partial content
- **w3m**: ✅ Best - clean, readable
- **lynx**: ✅ Good alternative

### StackOverflow
- **jina**: ⚠️ Navigation only, misses code
- **markdown**: ✅ Works, shows question title
- **chawan**: ⚠️ Shows layout but cluttered

### Hacker News
- **jina**: ✅ Good
- **markdown**: ❌ Table rendering broken
- **w3m**: ✅ **Best** - clean formatting

### GitHub
- **defuddle**: ✅ **Best** - local, free, README-only output (13KB vs 20KB w3m nav chrome)
- **jina**: ✅ Clean, but anonymous access gets per-domain abuse blocks (403 for days)
- **markdown**: ✅ Clean
- **w3m**: ❌ Gunzip errors + nav chrome on some pages

### Documentation Sites (Python, MDN, etc.)
- **defuddle**: ✅ **Best** - local, content-only markdown (MDN: 3.9KB vs 7.2KB w3m)
- **jina**: ✅ Good
- **markdown**: ✅ Good
- **w3m**: ⚠️ Navigation-heavy output

### Defuddle notes (added 2026-10, benchmark `dev/inspirations.md`)
- Local main-content extraction (Obsidian Web Clipper engine), installed once into
  `~/.cache/skale-skills` (`npx` on every call took twice as long), fetched with curl_cffi (Chrome TLS impersonation). Needs Node.js.
- JS-built pages are recognised from the HTML (`needs_browser`: hardly any text, empty
  framework container, "enable JavaScript"), so `render` takes over on JS sites.
- Front pages and listings: defuddle keeps 13–59 % of the text there. `overview.py` notices
  and returns all headings, entries and links instead. HN stays on w3m.

## Blocked Sites

Sites known to block jina API:
- reddit.com
- twitter.com (use peep skill)
- youtube.com (use video-transcript skill)

## Chawan

Chawan is a modern text browser with CSS/JS support, but output includes box artifacts:

```
┌─────┐
│ Nav │
└─────┘
```

**Use chawan for:**
- Debugging page layout
- Visual structure inspection

**Don't use for:**
- Content extraction (use jina/w3m instead)
