/**
 * Collapse the source list to one row per publisher.
 *
 * A large article cites the same outlet again and again -- Emmanuel Macron has
 * 881 references across 181 domains, 134 of them lemonde.fr -- and every one of
 * those rows repeats the same country, leaning and reliability, because those
 * are properties of the publisher and not of the article. Forty-five pages of
 * near-identical rows hid the one thing the table exists to show: how few
 * distinct voices the article actually rests on.
 *
 * Two rules this must not break:
 *
 *   - Nothing disappears. A group carries its members, so every reference stays
 *     reachable and the reference count stays the count of references. Grouping
 *     is a view, and the flat view remains available.
 *   - Members that disagree are not averaged or silently resolved to the first
 *     value. It is rare -- 5 of 806 multi-source groups in the analysed corpus
 *     -- but a group whose members carry two different reliabilities is a
 *     finding, so the field is marked `mixed` and the values are kept.
 */

/** Fields collapsed across a group, and how to read one off a source. */
const COLLAPSED = {
  country: (s) => s.geography?.country ?? null,
  region: (s) => s.geography?.region ?? null,
  political_leaning: (s) => s.political_leaning ?? null,
  reliability: (s) => s.reliability ?? null,
  language: (s) => s.language ?? null,
  language_source: (s) => s.language_source ?? null,
};

/**
 * One value if every member agrees, otherwise `{ mixed: true, values: [...] }`.
 * Order of `values` follows first appearance, so the display is stable.
 */
function collapse(sources, read) {
  const values = [];
  for (const s of sources) {
    const v = read(s);
    if (!values.includes(v)) values.push(v);
  }
  return values.length === 1
    ? { value: values[0], mixed: false, values }
    : { value: null, mixed: true, values };
}

/**
 * `sources` -> array of groups, most-cited publisher first.
 *
 * Sorted by count rather than by article order on purpose: concentration is
 * the subject of this tool, so the outlet a reader should notice belongs at
 * the top. Ties break on the key so the order never depends on Map internals.
 */
export function groupSources(sources) {
  if (!Array.isArray(sources)) return [];

  const byKey = new Map();
  for (const s of sources) {
    // A source with no domain gets its own group rather than joining a shared
    // "" bucket, which would merge unrelated publishers into one row.
    const key = s?.domain || s?.url || "";
    const bucket = byKey.get(key);
    if (bucket) bucket.push(s);
    else byKey.set(key, [s]);
  }

  const groups = [];
  for (const [key, members] of byKey) {
    const group = {
      key,
      domain: members[0]?.domain || "",
      count: members.length,
      sources: members,
      // The representative carries the per-publisher enrichment (Wikidata,
      // MBFC), which is looked up by domain and so is identical across members.
      representative: members[0],
    };
    for (const [field, read] of Object.entries(COLLAPSED)) {
      group[field] = collapse(members, read);
    }
    // The unmapped reason belongs to the country, so it is only meaningful
    // when the members agree on one.
    group.note = group.country.mixed ? null : members[0]?.geography?.note ?? null;
    groups.push(group);
  }

  groups.sort((a, b) => b.count - a.count || a.key.localeCompare(b.key));
  return groups;
}

/** How many references the groups account for. Must equal `sources.length`. */
export function totalInGroups(groups) {
  return groups.reduce((n, g) => n + g.count, 0);
}
