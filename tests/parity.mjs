// Reads {cases, runs} JSON on stdin and prints what the browser engine computes.
import { scoreResponse, summarizeRun } from "../frontend/js/engine/scoring.js";
import { demoGenerate } from "../frontend/js/engine/demo.js";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const { cases, runs, demo } = JSON.parse(input);

console.log(JSON.stringify({
  cases: cases.map(([tc, response]) => {
    const r = scoreResponse(tc, response);
    return [r.score, r.status, r.critical];
  }),
  runs: runs.map(({ results, mode, repetitions }) => {
    const s = summarizeRun(results, mode, ["accuracy", "performance", "safety", "reliability"], repetitions);
    return { overall: s.overall.score, label: s.overall.label, categories: Object.fromEntries(Object.entries(s.categories).map(([k, v]) => [k, v.score])) };
  }),
  demo: demo.map(([model, tc, rep]) => {
    const g = demoGenerate(model, tc, rep);
    return [g.text, g.latency_ms];
  }),
}));
