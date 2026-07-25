import { describe, it, expect } from "vitest";
import { groupSources, totalInGroups } from "../utils/groupSources.js";

function src(domain, over = {}) {
  return {
    url: `https://${domain}/${over.slug || "a"}`,
    domain,
    geography: { country: over.country ?? "France", region: "Europe", note: over.note ?? null },
    political_leaning: over.lean ?? "center",
    reliability: over.reliability ?? "high",
    language: over.language ?? "French",
    language_source: over.language_source ?? "tld",
    ...(over.extra || {}),
  };
}

describe("groupSources", () => {
  it("collapses one row per publisher", () => {
    const groups = groupSources([
      src("lemonde.fr", { slug: "1" }),
      src("lemonde.fr", { slug: "2" }),
      src("lefigaro.fr"),
    ]);
    expect(groups).toHaveLength(2);
    expect(groups[0].domain).toBe("lemonde.fr");
    expect(groups[0].count).toBe(2);
  });

  // The reference count is the headline number of this table. Grouping is a
  // view; if it could change that number it would be a filter.
  it("loses no reference", () => {
    const sources = [
      src("a.fr", { slug: "1" }),
      src("a.fr", { slug: "2" }),
      src("a.fr", { slug: "3" }),
      src("b.de", { country: "Germany" }),
    ];
    const groups = groupSources(sources);
    expect(totalInGroups(groups)).toBe(sources.length);
    expect(groups.flatMap((g) => g.sources)).toHaveLength(sources.length);
  });

  it("keeps every member reachable by URL", () => {
    const groups = groupSources([
      src("lemonde.fr", { slug: "one" }),
      src("lemonde.fr", { slug: "two" }),
    ]);
    expect(groups[0].sources.map((s) => s.url)).toEqual([
      "https://lemonde.fr/one",
      "https://lemonde.fr/two",
    ]);
  });

  it("orders by citation count, most-cited first", () => {
    const groups = groupSources([
      src("rare.fr"),
      src("often.fr", { slug: "1" }),
      src("often.fr", { slug: "2" }),
      src("often.fr", { slug: "3" }),
    ]);
    expect(groups.map((g) => g.domain)).toEqual(["often.fr", "rare.fr"]);
  });

  it("breaks count ties on the key, so the order never depends on Map internals", () => {
    const groups = groupSources([src("zzz.fr"), src("aaa.fr")]);
    expect(groups.map((g) => g.domain)).toEqual(["aaa.fr", "zzz.fr"]);
  });

  describe("fields the members agree on", () => {
    it("collapses to the single value", () => {
      const g = groupSources([src("a.fr"), src("a.fr", { slug: "2" })])[0];
      expect(g.country).toMatchObject({ value: "France", mixed: false });
      expect(g.reliability).toMatchObject({ value: "high", mixed: false });
      expect(g.language).toMatchObject({ value: "French", mixed: false });
    });
  });

  describe("fields the members disagree on", () => {
    // Rare -- 5 of 806 multi-source groups in the analysed corpus -- but
    // resolving it by silently taking the first value is how a table lies.
    it("is marked mixed rather than resolved to the first value", () => {
      const g = groupSources([
        src("a.fr", { reliability: "high" }),
        src("a.fr", { slug: "2", reliability: "medium" }),
      ])[0];
      expect(g.reliability.mixed).toBe(true);
      expect(g.reliability.value).toBeNull();
      expect(g.reliability.values).toEqual(["high", "medium"]);
    });

    it("keeps the values in first-appearance order", () => {
      const g = groupSources([
        src("a.fr", { language: "French" }),
        src("a.fr", { slug: "2", language: "English" }),
        src("a.fr", { slug: "3", language: "French" }),
      ])[0];
      expect(g.language.values).toEqual(["French", "English"]);
    });

    // The note explains why ONE country is unmapped; against two different
    // countries it has nothing to describe.
    it("drops the geography note when the countries differ", () => {
      const note = { code: "generic_tld", params: { tld: ".com" } };
      const g = groupSources([
        src("a.com", { country: "unmapped", note }),
        src("a.com", { slug: "2", country: "France" }),
      ])[0];
      expect(g.note).toBeNull();
    });

    it("keeps the note when they agree", () => {
      const note = { code: "generic_tld", params: { tld: ".com" } };
      const g = groupSources([
        src("a.com", { country: "unmapped", note }),
        src("a.com", { slug: "2", country: "unmapped", note }),
      ])[0];
      expect(g.note).toEqual(note);
    });
  });

  describe("sources without a domain", () => {
    it("stay separate instead of merging into one empty bucket", () => {
      const groups = groupSources([
        { url: "https://one.example/x", domain: "" },
        { url: "https://two.example/y", domain: "" },
      ]);
      expect(groups).toHaveLength(2);
    });
  });

  it("survives a missing or malformed source list", () => {
    expect(groupSources([])).toEqual([]);
    expect(groupSources(undefined)).toEqual([]);
    expect(groupSources(null)).toEqual([]);
  });

  it("exposes a representative carrying the per-publisher enrichment", () => {
    const wd = { wikidata_id: "Q12345" };
    const g = groupSources([
      src("a.fr", { extra: { wikidata_publisher: wd } }),
      src("a.fr", { slug: "2", extra: { wikidata_publisher: wd } }),
    ])[0];
    expect(g.representative.wikidata_publisher).toBe(wd);
  });
});
