// Example figure spec — an Agentic-RAG flow assembled from the CC0 icon set.
// Build:  node build/build_figures.mjs diagrams/agentic-rag.fig.mjs
// Edit the numbers, rebuild, and the SVG + PNG regenerate identically every time.

export default {
  name: 'agentic-rag',
  title: 'Agentic RAG',

  nodes: [
    // top row: the query-refinement loop
    { id: 'query',   col: 1, row: 1, icon: 'doc-envelope',    color: 'tan',   label: 'Query' },
    { id: 'rewrite', col: 2, row: 1, icon: 'llm-agent-brain', agent: true,    label: 'Rewrite the\ninitial query' },
    { id: 'updated', col: 3, row: 1, icon: 'doc-envelope',    color: 'lilac', label: 'Updated query' },
    { id: 'need',    col: 4, row: 1, icon: 'llm-agent-brain', agent: true,    label: 'Need more\ndetails?' },
    { id: 'which',   col: 5, row: 1, icon: 'llm-agent-brain', agent: true,    label: 'Which source\nwill help?' },

    // sources
    { id: 'db',    col: 5, row: 2, icon: 'vector-db-cylinder', color: 'tan',   label: 'Vector DB' },
    { id: 'tools', col: 5, row: 3, icon: 'code-tools',         color: 'green', label: 'Tools & APIs' },
    { id: 'web',   col: 4, row: 3, icon: 'globe-internet',     color: 'blue',  label: 'Internet' },

    // generation path (right to left)
    { id: 'ctx',  col: 3, row: 2, icon: 'doc-lines',         color: 'lilac', label: 'Retrieved\ncontext' },
    { id: 'llm',  col: 2, row: 2, icon: 'llm-brain',         color: 'amber', label: 'LLM' },
    { id: 'resp', col: 1, row: 2, icon: 'doc-lines-success', color: 'green', label: 'Final\nresponse' },
  ],

  edges: [
    { from: 'query',   to: 'rewrite', badge: 1 },
    { from: 'rewrite', to: 'updated', badge: 2 },
    { from: 'updated', to: 'need',    badge: 3 },
    { from: 'need',    to: 'which',   badge: 4, branch: 'yes' },
    { from: 'which',   to: 'db',      badge: 5 },
    { from: 'db',      to: 'ctx',     badge: 6 },
    { from: 'which',   to: 'tools',   badge: 7 },
    { from: 'tools',   to: 'web',     badge: 8 },
    { from: 'web',     to: 'ctx',     badge: 9 },
    { from: 'ctx',     to: 'llm',     badge: 10, label: 'Prompt' },
    { from: 'llm',     to: 'resp',    badge: 11 },
    // enough is known already: answer straight away
    { from: 'need',    to: 'llm',     badge: 12, branch: 'no', label: 'Prompt' },
  ],
};
