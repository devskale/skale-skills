// P1 — ReAct, DETAILED variant (Option A: fixed control flow, explicit steps).
// The reasoning step is the decision point: after reasoning over the evidence so
// far, the agent either FINISHES (enough) or issues another ACTION (retrieve more).
// The observation ALWAYS loops back into reasoning — it is not itself a branch.
// Interleaved reason/act (Yao et al. 2023).
// Build:  node build/build_figures.mjs diagrams/architectures/react-agent/react-agent.fig.mjs

export default {
  name: 'react-agent',
  title: 'ReAct Agent',

  nodes: [
    { id: 'answer', col: 2, row: 1, icon: 'doc-lines-success', color: 'green', label: 'Answer\n+ citations' },

    { id: 'query',  col: 1, row: 2, icon: 'doc-envelope',      color: 'tan',   label: 'Query\n(criterion)' },
    { id: 'think',  col: 2, row: 2, icon: 'llm-agent-brain',   agent: true,    label: 'Thought:\nenough\nevidence?', labelSize: 17 },
    { id: 'act',    col: 3, row: 2, icon: 'llm-agent-brain',   agent: true,    label: 'Action:\ncall retrieval\ntool', labelSize: 17 },
    { id: 'rtool',  col: 4, row: 2, icon: 'code-tools',        color: 'green', label: 'Retrieval\ntool' },

    { id: 'obs',    col: 3, row: 3, icon: 'doc-lines',         color: 'lilac', label: 'Observation:\nretrieved\npassages', labelSize: 17 },
  ],

  edges: [
    { from: 'query', to: 'think', badge: 1 },

    // reasoning decides: NO -> act again (retrieve more);  YES -> finish (answer)
    { from: 'think', to: 'act',    badge: 2, branch: 'no' },
    { from: 'think', to: 'answer', branch: 'yes' },

    { from: 'act',   to: 'rtool',  badge: 3, label: 'call' },
    { from: 'rtool', to: 'obs',    badge: 4, label: 'passages' },

    // observation ALWAYS feeds back into reasoning (unconditional — not a branch)
    { from: 'obs', to: 'think',    badge: 5, label: 'observe' },
  ],
};
