// skillbert recommend curate — decision-model curation of the recommended list.
// Run via codemode. Uses the decision-classifier (unii-decision / hab@LiquidAI/d1-2B)
// to judge each candidate skill against a project context, per the Decision
// Hierarchy rule (CODING_RULES.md: Structure > Model > Heuristic — this is the
// Model tier: semantic relevance is a judgment call, not a path match).
//
// Usage (codemode):
//   const r = await tools.runScript("skillbert-curate", { candidates, projectContext });
// Or inline: adapt candidates/projectContext below.

const CANDIDATES = [
  { name: "kicad-pcb", desc: "KiCad PCB design via MCP server — schematics, routing, DRC, Gerber" },
  { name: "matt-pocock", desc: "34 TypeScript/teaching/writing skills from Matt Pocock (tdd, teach, writing-*)" },
  { name: "ui-jakubkrehel", desc: "14 UI polish skills: accessibility, colors, typography, layout, variants" },
  { name: "security-audit", desc: "Security guidance and vulnerability review for codebases, APIs, services" },
  { name: "scan-zusammenfassung", desc: "Gescannte PDFs in auswendig-lernoptimiertes Markdown" },
  { name: "wizard", desc: "Interactive bash wizard for steps only a human can perform" },
  { name: "diagnosing-bugs", desc: "Diagnosis loop for hard bugs and performance regressions" },
];

const PROJECT_CONTEXT = "embedded-durables — hardware development repo: PCB design (solar chargers), firmware, CAD casing, research-first workflow (datasheets, ADRs, verify gates)";

const m = await models.getModelOfType("classifier", "unii-decision", "hab@LiquidAI/d1-2B");
const results = [];
for (const c of CANDIDATES) {
  const r = await models.classify(m, {
    state: { skill: `${c.name} — ${c.desc}`, project: PROJECT_CONTEXT },
    questions: {
      relevant: {
        type: "bool",
        instructions: "Should this skill stay on the recommended list for this project?",
        criteria: { true: "skill matches the project domain", false: "skill is unrelated to the project" },
      },
    },
  });
  const a = r.answers.relevant;
  results.push({ name: c.name, relevant: a.probability > 0.5, confidence: a.confidence });
}
return JSON.stringify(results, null, 1);
