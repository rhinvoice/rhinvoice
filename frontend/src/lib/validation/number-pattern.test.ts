import { describe, expect, it } from "vitest";

import { patternProblem } from "@/lib/validation/number-pattern";

describe("patternProblem", () => {
  it.each([
    "R{YYYY}{NNNN}",
    "RE/{YY}.{MM}-{NNNN}_x",
    "R{YYYY}{MM}{DD}-{NN}",
    "{N}",
    "{YYYY}{YY+1}-{NNN}",
    "R{YYYY+1}/{NN}",
  ])("accepts %s", (pattern) => {
    expect(patternProblem(pattern, pattern.includes("Y"))).toBeNull();
  });

  it.each([
    ["", false, "length"],
    [`{N}${"x".repeat(38)}`, false, "length"],
    ["{D}{NNN}", false, "placeholder"],
    ["{MM+1}{NNN}", false, "placeholder"],
    ["{N+1}", false, "placeholder"],
    ["{YY+2}{NNN}", false, "characters"],
    ["R{YYYY}", false, "counter"],
    ["{NN}{NNN}", false, "counter"],
    ["R {NNN}", false, "characters"],
    ["{YY}-{NNN} x{MM}", false, "characters"],
    ["{NNNN}", true, "year"],
    ["{MM}{NNNN}", true, "year"],
  ] as const)("reports %j (reset %s) as %s", (pattern, reset, problem) => {
    expect(patternProblem(pattern, reset)).toBe(problem);
  });
});

describe("year placeholders", () => {
  it.each(["{YY+1}-{NNN}", "{YYYY+1}{NNN}", "{YY}{NNN}"])(
    "allow a yearly reset in %s",
    (pattern) => {
      expect(patternProblem(pattern, true)).toBeNull();
    },
  );
});
