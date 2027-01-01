// web-search skill — which backend answers, and what happens when it has nothing.
//
// Web, news and operator queries start at the own Duck API, images and videos at the private
// SearXNG. Both are self-hosted. If they fail or find nothing, services with an API key are
// next, then public SearXNG instances. (Among the keyed services only Brave does images and
// videos.) Source: skills/web-search/SKILL.md, "Auto-detected backends".
//
// Placed on the grid; arrows, labels and canvas size are automatic.

export default {
  name: 'web-search',
  title: 'web-search skill',

  nodes: [
    { id: 'call',    col: 1, row: 1.5, icon: 'doc-envelope', color: 'tan', label: 'web-search\n"query"' },
    { id: 'select',  col: 2, row: 1.5, icon: 'llm-agent-brain', agent: true, label: 'Which\nbackend?' },
    { id: 'duck',    col: 3, row: 1, icon: 'server', color: 'green', label: 'Duck API' },
    { id: 'searx',   col: 3, row: 2, icon: 'server', color: 'green', label: 'Private\nSearXNG' },
    { id: 'keyed',   col: 4, row: 1, icon: 'code-tools', color: 'amber', label: 'Exa · Brave\nTavily' },
    { id: 'public',  col: 4, row: 2, icon: 'globe-internet', color: 'blue', label: 'Public\nSearXNG' },
    { id: 'results', col: 5, row: 1.5, icon: 'doc-lines-success', color: 'green', label: 'Results' },
  ],

  groups: [
    { id: 'own',  label: 'Own services', nodes: ['duck', 'searx'], color: 'green' },
    { id: 'else', label: 'Fallback', nodes: ['keyed', 'public'], color: 'amber' },
  ],

  edges: [
    { from: 'call',   to: 'select', badge: 1 },
    { from: 'select', to: 'duck',   badge: 2, label: 'web · news' },
    { from: 'select', to: 'searx',  badge: 2, label: 'images · videos' },
    { from: 'duck',   to: 'searx',  label: 'no hit' },
    { from: 'own',    to: 'else',   label: 'no hit' },
    { from: 'keyed',  to: 'public', label: 'no hit' },
    { from: 'own',    to: 'results', badge: 3, label: 'found', fromSide: 'bottom', toSide: 'bottom' },
    { from: 'else',   to: 'results', badge: 3 },
  ],
};
