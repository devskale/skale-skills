/* mindmap — a tree to fold, zoom and drag (drawn by markmap, loaded from a CDN).
 *
 * { "markdown": "# 16 skills\n## Find\n### web-search\n### youtube\n## Draw\n### figure", "open": 3 }
 * markdown: headings are branches, lists become leaves. open: how many levels start unfolded (default 3).
 */
VIEWS.mindmap = {
  check: (data) => (/^#\s/m.test(data.markdown || '') ? [] : ['"markdown" needs a first line like "# Root"']),
  async mount({ section, make }, data) {
    const panel = make('div', 'panel'), svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    panel.append(svg);
    section.append(panel);
    const [{ Transformer }, { Markmap, deriveOptions }] = await Promise.all([import('https://esm.sh/markmap-lib@0.18'), import('https://esm.sh/markmap-view@0.18')]);
    const css = getComputedStyle(section), color = ['blue', 'teal', 'orange', 'pink', 'green'].map((c) => css.getPropertyValue(`--${c}`).trim());
    const { root } = new Transformer().transform(data.markdown);
    // not 0: markmap places the map with a transition, and skips it when that has no length
    const duration = matchMedia('(prefers-reduced-motion: reduce)').matches ? 1 : 400;
    const map = Markmap.create(svg, { ...deriveOptions({ color, colorFreezeLevel: 2, initialExpandLevel: data.open || 3, maxWidth: 260, spacingHorizontal: 70, spacingVertical: 12 }), lineWidth: () => 2.5, duration }, root);
    let width = panel.clientWidth;
    new ResizeObserver(() => { if (panel.clientWidth && panel.clientWidth !== width) { width = panel.clientWidth; map.fit(); } }).observe(panel);
  },
};
