// Step-by-step views: which nodes, edges and groups are visible once step k has been reached.
//
// The badges give the order. An edge appears with its badge and brings both ends along. An
// edge without a badge appears once both its ends are there; whatever no step has shown by
// the end comes with the last one. `step: n` on a node or edge overrides this. Nodes without
// any edge (headings, legends) are there from the start.

export function stepsOf(spec) {
  const nodes = spec.nodes ?? [], edges = spec.edges ?? [], groups = spec.groups ?? [];
  const keys = [...new Set([...edges.map((e) => e.step ?? e.badge), ...nodes.map((n) => n.step)].filter((k) => k != null))];
  if (!keys.length) return [];
  if (keys.every((k) => Number.isFinite(Number(k)))) keys.sort((a, b) => a - b);

  const last = keys.length - 1;
  const at = (key) => keys.findIndex((k) => String(k) === String(key));
  const membersOf = (id) => groups.find((g) => g.id != null && g.id === id)?.nodes ?? [id];
  const nodeAt = new Map(nodes.filter((n) => n.step != null).map((n) => [n.id, at(n.step)]));
  const fixed = new Set(nodeAt.keys());

  const edgeAt = edges.map((e) => (e.step ?? e.badge) != null ? at(e.step ?? e.badge) : null);
  const ends = (e) => [e.from, e.to].filter((id) => id != null).flatMap(membersOf);
  edges.forEach((e, i) => {
    if (edgeAt[i] == null) return;
    for (const id of ends(e)) if (!fixed.has(id)) nodeAt.set(id, Math.min(nodeAt.get(id) ?? last, edgeAt[i]));
  });
  const connected = new Set(edges.flatMap(ends));
  for (const n of nodes) if (!nodeAt.has(n.id)) nodeAt.set(n.id, connected.has(n.id) ? last : 0);
  // an arrow never shows up before the boxes it connects
  edges.forEach((e, i) => { edgeAt[i] = Math.max(edgeAt[i] ?? 0, ...ends(e).map((id) => nodeAt.get(id))); });

  return keys.map((key, k) => ({
    key,
    nodes: new Set(nodes.filter((n) => nodeAt.get(n.id) <= k).map((n) => n.id)),
    edges: new Set([...edges.keys()].filter((i) => edgeAt[i] <= k)),
    groups: new Set([...groups.keys()].filter((i) => groups[i].nodes.some((id) => nodeAt.get(id) <= k))),
  }));
}
