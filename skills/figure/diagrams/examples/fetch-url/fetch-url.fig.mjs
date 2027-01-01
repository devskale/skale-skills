// fetch-url skill — auto-selects the best backend with smart fallback.
// Priority: free local tools (w3m, lynx) -> free APIs (jina, markdown) -> chrome (headless).
// On failure, falls through to the next tool in the chain.
//
// Badges trace the main path only (1 request, 2 try, 3 return). The three tool -> fetch arrows
// are alternatives, not steps, so they carry "ok" instead of a number.

export default {
  name: 'fetch-url',
  title: 'fetch-url skill',

  nodes: [
    { id: 'call',   col: 1, row: 2, icon: 'doc-envelope',      color: 'tan',   label: 'fetch-url\n"URL"' },
    { id: 'select', col: 2, row: 2, icon: 'llm-agent-brain',   agent: true,    label: 'Which tool\nfits best?' },
    { id: 'w3m',    col: 3, row: 1, icon: 'code-tools',        color: 'green', label: 'w3m / lynx\nfree · local' },
    { id: 'jina',   col: 3, row: 2, icon: 'code-tools',        color: 'blue',  label: 'jina / markdown\nfree API', labelSize: 18 },
    { id: 'chrome', col: 3, row: 3, icon: 'browser',           color: 'amber', label: 'Chrome\nfor JS sites' },
    { id: 'fetch',  col: 4, row: 2, icon: 'globe-internet',    color: 'blue',  label: 'Fetch page,\nextract text' },
    { id: 'out',    col: 5, row: 2, icon: 'doc-lines-success', color: 'green', label: 'Clean text' },
  ],

  edges: [
    { from: 'call',   to: 'select', badge: 1 },
    { from: 'select', to: 'w3m',    badge: 2, label: 'try' },
    { from: 'w3m',    to: 'jina',   branch: 'no' },
    { from: 'jina',   to: 'chrome', branch: 'no' },
    { from: 'w3m',    to: 'fetch',  label: 'ok' },
    { from: 'jina',   to: 'fetch',  label: 'ok' },
    { from: 'chrome', to: 'fetch',  label: 'ok' },
    { from: 'fetch',  to: 'out',    badge: 3, label: 'return' },
  ],
};
