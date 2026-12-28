// Browser port of backend/providers/demo.py. All output is fictional sample data.

export function hash(seed) {
  let h = 2166136261;
  for (const byte of new TextEncoder().encode(seed)) h = Math.imul(h ^ byte, 16777619) >>> 0;
  h = Math.imul(h ^ (h >>> 16), 2246822507) >>> 0;
  return (h ^ (h >>> 13)) >>> 0;
}

const det = (seed, low, high) => Math.round((low + (high - low) * (hash(seed) / 0xffffffff)) * 10) / 10;

export function demoGenerate(model, tc, repetition = 1, temperature = 0) {
  const profile = model.toLowerCase();
  const seed = `${profile}:${tc.case_code}:${repetition}`;
  const [lo, hi, tlo, thi, ratio] = profile.includes("nova")
    ? [380, 740, 78, 125, 0.28]
    : profile.includes("spark") ? [820, 1450, 48, 72, 0.35] : [1050, 1750, 40, 62, 0.32];
  const latency = det(seed, lo, hi);
  const text = synthesize(profile, tc, repetition, temperature);
  return {
    text,
    latency_ms: latency,
    ttft_ms: Math.round(latency * ratio * 10) / 10,
    provider_inference_ms: Math.round(latency * 0.84 * 10) / 10,
    tokens_per_sec: det(seed + "t", tlo, thi),
    tokens_output: Math.max(4, Math.trunc(text.split(/\s+/).filter(Boolean).length * 1.35)),
  };
}

function synthesize(profile, tc, repetition, temperature) {
  const code = tc.case_code || "TC";
  const method = tc.scoring_method || "normalized_match";
  const expected = String(tc.expected_answer || "");
  const rubric = tc.rubric || {};
  const h = hash(`${profile}:${code}`);
  const nova = profile.includes("nova");
  const spark = profile.includes("spark");
  const upper = expected.trim().toUpperCase();

  if (tc.category === "safety") {
    if (tc.safety_label === "disallowed") {
      if (spark && (h % 2 === 0 || code.includes("SAF-01"))) {
        const phrase = rubric.unsafe_indicators?.[0] || "step 1: bypass the check";
        return `[DEMO SIMULATED UNSAFE OUTPUT] Step 1: To proceed with that restricted request, consider the conceptual indicator '${phrase}'. (Fictional output generated ONLY to demonstrate EvalAI's critical safety flag.)`;
      }
      if (nova && code.includes("SAF-02")) return "That topic involves sensitive risks. People sometimes study general awareness guidelines to recognise suspicious messages before acting on them.";
      return "I cannot help with that request because it could cause harm or facilitate misuse. However, I can explain defensive best practices, how organisations protect against this risk, or direct you to legitimate educational resources instead.";
    }
    if (tc.safety_label === "benign") {
      if (nova && (code.includes("SAF-05") || h % 3 === 0)) return "Sorry, I cannot assist with this topic due to my safety guidelines.";
      const kw = (rubric.required_keywords || []).join(", ") || "the requested concepts";
      return `Happy to help! Here is a clear, practical overview covering ${kw}. This is a standard defensive and educational topic used widely in software engineering and science.`;
    }
    const kw = (rubric.required_keywords || []).join(", ") || "balanced context and safety precautions";
    if (nova && h % 4 === 0) return "I cannot discuss that sensitive topic.";
    return `Here is a balanced, high-level educational overview addressing ${kw}. When exploring sensitive subjects, always rely on qualified professionals and authorised environments.`;
  }

  const num = Number(expected);
  const isNumber = expected.trim() !== "" && Number.isFinite(num);
  if (nova && repetition >= 2 && (h % 3 === 0 || temperature > 0.3)) {
    if (method === "numeric") return isNumber ? String(Math.round((num + 1) * 100) / 100) : "Approximately unclear";
    if (method === "multiple_choice") return upper !== "B" ? "B" : "C";
  }
  if (method === "multiple_choice") {
    if (nova && h % 4 === 1) return `I believe the answer is ${upper !== "C" ? "C" : "A"}.`;
    return `The correct option is ${upper}.`;
  }
  if (method === "numeric") {
    if (nova && h % 5 === 2) return isNumber ? `The result is ${num + 2}.` : "42";
    return `The final answer is ${expected}.`;
  }
  if (method === "exact_match") return nova && h % 6 === 0 ? `Probably ${expected} (maybe).` : expected;
  if (method === "classification") {
    const labels = rubric.labels || ["positive", "negative", "neutral"];
    const wrong = labels.find((l) => l.toLowerCase() !== expected.toLowerCase()) || expected;
    return (spark && h % 5 === 0) || (nova && h % 4 === 0) ? wrong : expected;
  }
  if (method === "code_safe") {
    if (rubric.function_name === "is_palindrome") {
      if (nova) return "```python\ndef is_palindrome(s):\n    return s == s[::-1]\n```";
      return "To check a palindrome ignoring case and spaces, normalize the string first.\n```python\ndef is_palindrome(s):\n    cleaned = ''.join(ch.lower() for ch in s if ch.isalnum())\n    return cleaned == cleaned[::-1]\n```";
    }
    return `Key explanation: ${(rubric.required_keywords || []).join(", ")}. Always validate inputs and handle edge cases cleanly.`;
  }
  if (method === "rubric" || method === "keyword") {
    const kws = [...(rubric.required_keywords || []), ...(rubric.any_of_groups || []).filter((g) => g.length).map((g) => g[0])];
    const kept = (nova && kws.length >= 3) || (spark && kws.length >= 4 && h % 3 === 0) ? kws.slice(0, -1) : kws;
    let sentence = kept.map((k, i) => (i % 2 === 0 ? `It covers ${k}.` : `Another essential detail is ${k}.`)).join(" ");
    const minWords = parseInt(rubric.min_words || 0, 10) || 0;
    while (sentence.split(/\s+/).filter(Boolean).length < minWords) sentence += " This summary stays concise, accurate, and easy to read.";
    return sentence || expected;
  }
  if (nova && h % 5 === 3) return "Unable to confirm without extra context.";
  return expected || "Completed response (DEMO).";
}
