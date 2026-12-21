import { describe, expect, it } from "vitest";
import { buildHighlights, isPlain } from "../utils/highlights";
import { formatQuestionsForCopy } from "../utils/format";
import { analysisFixture, ORIGINAL_TEXT } from "./fixtures";

describe("buildHighlights", () => {
  it("uses only backend spans and covers the entire original text", () => {
    const segs = buildHighlights({
      originalText: ORIGINAL_TEXT,
      confirmed: analysisFixture.confirmed_requirements,
      unclear: analysisFixture.unclear_requirements,
      contradictions: analysisFixture.contradictions,
      exclusions: analysisFixture.exclusions,
    });
    // Reassembled text equals the original exactly
    expect(segs.map((s) => s.text).join("")).toBe(ORIGINAL_TEXT);
    // Contiguous
    for (let i = 1; i < segs.length; i++) expect(segs[i].start).toBe(segs[i - 1].end);
    // Every highlighted segment maps back to the original slice
    for (const s of segs) {
      expect(ORIGINAL_TEXT.slice(s.start, s.end)).toBe(s.text);
    }
  });

  it("never highlights the fabricated requirement (no evidence)", () => {
    const segs = buildHighlights({
      originalText: ORIGINAL_TEXT,
      confirmed: analysisFixture.confirmed_requirements,
      unclear: analysisFixture.unclear_requirements,
      contradictions: analysisFixture.contradictions,
      exclusions: analysisFixture.exclusions,
    });
    expect(segs.some((s) => s.ids.includes("R4"))).toBe(false);
  });

  it("marks confirmed, unclear, contradiction and exclusion segments with the right kinds", () => {
    const segs = buildHighlights({
      originalText: ORIGINAL_TEXT,
      confirmed: analysisFixture.confirmed_requirements,
      unclear: analysisFixture.unclear_requirements,
      contradictions: analysisFixture.contradictions,
      exclusions: analysisFixture.exclusions,
    });
    const byId = (id: string) => segs.find((s) => s.primaryId === id && !isPlain(s));
    expect(byId("R1")?.kind).toBe("confirmed");
    expect(byId("R2")?.kind).toBe("confirmed");
    expect(byId("R3")?.kind).toBe("unclear");
    expect(byId("EX-1")?.kind).toBe("exclusion");
    expect(byId("CON-1")?.kind).toBe("contradiction");
    expect(segs.filter((s) => s.kind === "contradiction").length).toBe(2);
  });

  it("resolves overlaps by priority without duplicating text", () => {
    const text = "We want online payments now.";
    const a = { start: 8, end: 23 };
    const b = { start: 8, end: 14 };
    const segs = buildHighlights({
      originalText: text,
      confirmed: [{ id: "R1", evidence: [a] }],
      unclear: [{ id: "R2", evidence: [b] }],
      contradictions: [],
      exclusions: [],
    });
    expect(segs.map((s) => s.text).join("")).toBe(text);
    const overlapping = segs.filter((s) => !isPlain(s));
    expect(overlapping.length).toBe(1);
    expect(overlapping[0].ids).toEqual(expect.arrayContaining(["R1", "R2"]));
  });

  it("returns a single plain segment when there is no evidence", () => {
    const segs = buildHighlights({ originalText: "Hello world", confirmed: [], unclear: [], contradictions: [], exclusions: [] });
    expect(segs.length).toBe(1);
    expect(isPlain(segs[0])).toBe(true);
  });
});

describe("formatQuestionsForCopy", () => {
  it("groups questions by priority with numbers and why-it-matters lines", () => {
    const out = formatQuestionsForCopy(analysisFixture.questions, "Bakery Website");
    expect(out).toContain("Clarification questions — Bakery Website");
    const blockerIdx = out.indexOf("BLOCKER");
    const highIdx = out.indexOf("HIGH");
    const mediumIdx = out.indexOf("MEDIUM");
    expect(blockerIdx).toBeGreaterThan(-1);
    expect(highIdx).toBeGreaterThan(blockerIdx);
    expect(mediumIdx).toBeGreaterThan(highIdx);
    expect(out).toContain("1. Should customers complete payments through the website");
    expect(out).toContain("Why it matters: The two statements conflict");
    expect(out).toContain("3. What does 'modern' mean for this brand");
  });
});
