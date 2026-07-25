import { describe, it, expect, vi } from "vitest";
import { mount } from "@vue/test-utils";
import { createI18n } from "vue-i18n";
import fr from "../i18n/locales/fr.json";
import en from "../i18n/locales/en.json";
import SourcesTable from "../components/SourcesTable.vue";
import { languageLabel, languageNote, isAssumedLanguage } from "../utils/labels.js";

const i18n = createI18n({ legacy: false, locale: "fr", fallbackLocale: "fr", messages: { fr, en } });
const t = i18n.global.t;

// `useI18n` reaches the component through Nuxt's auto-imports, which vitest
// does not run. Standing it up as a global is what lets this file mount the
// real component against the real catalogues instead of a stub.
vi.stubGlobal("useI18n", () => i18n.global);

function src(domain, over = {}) {
  return {
    url: `https://${domain}/${over.slug || "a"}`,
    domain,
    geography: { country: over.country ?? "France", region: "Europe", note: null },
    political_leaning: "center",
    reliability: over.reliability ?? "high",
    language: over.language ?? "French",
    language_source: over.language_source ?? "tld",
    wikidata_publisher: {},
    mbfc: {},
    language_bias: {},
    author_profiles: [],
  };
}

function render(sources) {
  return mount(SourcesTable, {
    props: { analysis: { sources, page_url: "https://fr.wikipedia.org/wiki/X" } },
    global: {
      plugins: [i18n],
      // The component calls the auto-imported useI18n(); tests get it explicitly.
      mocks: { useI18n: () => i18n.global },
      stubs: { CdxButton: true, CdxIcon: true },
    },
  });
}

describe("language labels", () => {
  it("translates the analyzer's English language names", () => {
    expect(languageLabel("French", t)).toBe("Français");
    expect(languageLabel("Chinese", t)).toBe("Chinois");
  });

  // vue-i18n returns the key on a miss, so a blind lookup would print
  // "language.Swedish" on screen.
  it("falls back to the backend's own name for an unknown language", () => {
    expect(languageLabel("Swedish", t)).toBe("Swedish");
  });

  it("reports a missing language as undetermined", () => {
    expect(languageLabel(null, t)).toBe(t("language.unknown"));
    expect(languageLabel("unknown", t)).toBe(t("language.unknown"));
  });

  // The point of the whole language_source field: a value nothing indicated
  // must not read like a value something did.
  it("marks a defaulted language as an assumption and explains it", () => {
    expect(isAssumedLanguage("default")).toBe(true);
    expect(languageNote("default", t)).not.toBe("");
    expect(isAssumedLanguage("tld")).toBe(false);
    expect(languageNote("tld", t)).toBe("");
  });

  it("treats a pre-provenance analysis as an assumption too", () => {
    expect(isAssumedLanguage(undefined)).toBe(true);
    expect(languageNote("unknown", t)).not.toBe("");
  });
});

describe("SourcesTable", () => {
  it("shows a language column", () => {
    const wrapper = render([src("lemonde.fr")]);
    const headers = wrapper.findAll("th").map((th) => th.text());
    expect(headers).toContain(t("sourcesTable.columnLanguage"));
    expect(wrapper.text()).toContain("Français");
  });

  it("groups repeated publishers into one row by default", () => {
    const wrapper = render([
      src("lemonde.fr", { slug: "1" }),
      src("lemonde.fr", { slug: "2" }),
      src("lemonde.fr", { slug: "3" }),
      src("lefigaro.fr"),
    ]);
    expect(wrapper.findAll("tbody tr.sources-table__row")).toHaveLength(2);
    // The reference count stays the count of references, not of rows.
    expect(wrapper.text()).toContain("4 références");
    expect(wrapper.text()).toContain("2 éditeurs");
  });

  it("lists every folded reference when a group is opened", async () => {
    const wrapper = render([
      src("lemonde.fr", { slug: "one" }),
      src("lemonde.fr", { slug: "two" }),
    ]);
    await wrapper.find("tbody tr.sources-table__row").trigger("click");
    const links = wrapper.findAll(".sources-table__ref-list a").map((a) => a.attributes("href"));
    expect(links).toEqual(["https://lemonde.fr/one", "https://lemonde.fr/two"]);
  });

  it("ungroups back to one row per reference", async () => {
    const wrapper = render([
      src("lemonde.fr", { slug: "1" }),
      src("lemonde.fr", { slug: "2" }),
      src("lefigaro.fr"),
    ]);
    await wrapper.find(".sources-table__toggle input").setValue(false);
    expect(wrapper.findAll("tbody tr.sources-table__row")).toHaveLength(3);
  });

  it("says so when a publisher's references disagree, instead of picking one", () => {
    const wrapper = render([
      src("lemonde.fr", { slug: "1", reliability: "high" }),
      src("lemonde.fr", { slug: "2", reliability: "medium" }),
    ]);
    const mixed = wrapper.find(".sources-table__mixed");
    expect(mixed.exists()).toBe(true);
    expect(mixed.attributes("title")).toContain(t("reliability.high"));
    expect(mixed.attributes("title")).toContain(t("reliability.medium"));
  });

  it("renders an assumed language differently from a detected one", () => {
    const assumed = render([src("example.com", { language: "unknown", language_source: "default" })]);
    expect(assumed.find(".sources-table__assumed").exists()).toBe(true);

    const detected = render([src("lemonde.fr")]);
    expect(detected.find(".sources-table__assumed").exists()).toBe(false);
  });
});
