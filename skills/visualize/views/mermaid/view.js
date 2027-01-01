/* mermaid — any Mermaid text in the page's own colours (drawn by pele, loaded from a CDN).
 *
 * { "code": "sequenceDiagram\n  You->>throway: upload\n  throway-->>You: link" }
 * Good for conversations, git history, schedules and shares. For steps use "flow", it is nicer.
 */
VIEWS.mermaid = {
  check: (data) => ((data.code || '').trim() ? [] : ['"code" is empty']),
  async mount({ section, make }, data) {
    const panel = make('div', 'panel');
    section.append(panel);
    const { render, PeleError } = await import('https://cdn.jsdelivr.net/npm/pele@1/+esm');
    VIEWS.mermaid.count = (VIEWS.mermaid.count || 0) + 1;
    try { panel.innerHTML = render(data.code, { idPrefix: `mermaid-${VIEWS.mermaid.count}-` }).svg; } catch (error) {
      if (!(error instanceof PeleError)) throw error;
      panel.textContent = error.message;
      console.error(`mermaid: ${error.message}`);
    }
  },
};
