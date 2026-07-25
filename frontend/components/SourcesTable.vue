<template>
  <section class="sources-table wsi-panel">
    <header class="sources-table__head">
      <div class="wsi-section-title">
        <span class="wsi-section-num">05</span>
        <h2>{{ t("sourcesTable.title") }}</h2>
      </div>
      <div class="sources-table__meta">
        <span class="sources-table__count">
          {{
            grouped
              ? t("sourcesTable.grouped", { publishers: groups.length, count: analysis.sources.length })
              : t("sourcesTable.count", { count: analysis.sources.length })
          }}
        </span>
        <!-- Grouping is a view, never a filter: the reference count above is
             always the number of references, and every member stays reachable
             inside its group. The toggle exists so the flat list is one click
             away rather than gone. -->
        <label class="sources-table__toggle">
          <input v-model="grouped" type="checkbox" />
          {{ t("sourcesTable.groupToggle") }}
        </label>
      </div>
    </header>
    <div class="sources-table__scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">{{ t("sourcesTable.columnSource") }}</th>
            <th scope="col">{{ t("sourcesTable.columnCountry") }}</th>
            <th scope="col">{{ t("sourcesTable.columnLanguage") }}</th>
            <th scope="col">{{ t("sourcesTable.columnLean") }}</th>
            <th scope="col">{{ t("sourcesTable.columnReliability") }}</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="(row, i) in paginated" :key="row.key">
            <tr
              class="sources-table__row"
              :class="{ 'sources-table__row--open': expanded === i }"
              :aria-expanded="expanded === i"
              @click="toggle(i)"
            >
              <td class="sources-table__src">
                <!-- The reference itself was previously unreachable: the URL
                     was rendered as plain text, so a reader could see a source
                     but not check it. Checking a source is the whole point.
                     @click.stop keeps the link from also toggling the row.
                     rel="noreferrer" matters here: Toolforge's terms forbid
                     leaking our readers to third parties. -->
                <a
                  v-if="row.representative.url"
                  class="sources-table__domain sources-table__link"
                  :href="row.representative.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  :title="t('sourcesTable.visitSource', { url: row.representative.url })"
                  @click.stop
                >
                  {{ row.domain || truncate(row.representative.url, 28) }}
                  <CdxIcon :icon="cdxIconLinkExternal" size="x-small" aria-hidden="true" />
                </a>
                <span v-else class="sources-table__domain">{{ row.domain || "—" }}</span>
                <span v-if="row.count > 1" class="sources-table__badge-count">
                  {{ t("sourcesTable.groupCount", { count: row.count }) }}
                </span>
                <span v-else class="sources-table__url">{{ truncate(row.representative.url, 52) }}</span>
              </td>
              <td :data-label="t('sourcesTable.columnCountry')">
                <Collapsed :field="row.country" :render="(v) => countryLabel(v, t)" />
                <!-- Explains WHY a source is unmapped; without it an unmapped
                     row is indistinguishable from a bug. The backend sends a
                     reason code, the sentence is built from the locale file. -->
                <abbr
                  v-if="geographyNote(row.note, t)"
                  class="sources-table__note"
                  :title="geographyNote(row.note, t)"
                  >&#9432;</abbr
                >
              </td>
              <td :data-label="t('sourcesTable.columnLanguage')">
                <Collapsed
                  :field="row.language"
                  :render="(v) => languageLabel(v, t)"
                  :muted="assumedLanguage(row)"
                />
                <!-- An assumed language must not read like a detected one:
                     English is what a .com with no signal falls back to. -->
                <abbr
                  v-if="languageNote(row.language_source.value, t) && !row.language_source.mixed"
                  class="sources-table__note"
                  :title="languageNote(row.language_source.value, t)"
                  >&#9432;</abbr
                >
              </td>
              <td :data-label="t('sourcesTable.columnLean')">
                <Collapsed :field="row.political_leaning" :badge="leanBadge" />
              </td>
              <td :data-label="t('sourcesTable.columnReliability')">
                <Collapsed :field="row.reliability" :badge="reliabilityBadge" />
              </td>
            </tr>
            <tr v-if="expanded === i" class="sources-table__detail">
              <td colspan="5">
                <dl class="sources-table__detail-grid">
                  <!-- Grouping must not swallow the references it folded up:
                       every URL stays listed and clickable here. -->
                  <div v-if="row.count > 1" class="sources-table__refs">
                    <dt>{{ t("sourcesTable.groupReferences") }}</dt>
                    <dd>
                      <ol class="sources-table__ref-list">
                        <li v-for="(member, j) in row.sources" :key="j">
                          <a :href="member.url" target="_blank" rel="noopener noreferrer">
                            {{ truncate(member.url, 88) }}
                          </a>
                        </li>
                      </ol>
                    </dd>
                  </div>
                  <div v-if="hasDetail(row.representative.wikidata_publisher)">
                    <dt>{{ t("sourcesTable.wikidataPublisher") }}</dt>
                    <dd><pre>{{ fmt(row.representative.wikidata_publisher) }}</pre></dd>
                  </div>
                  <div v-if="hasDetail(row.representative.mbfc)">
                    <dt>{{ t("sourcesTable.mbfc") }}</dt>
                    <dd><pre>{{ fmt(row.representative.mbfc) }}</pre></dd>
                  </div>
                  <div v-if="hasDetail(row.representative.language_bias)">
                    <dt>{{ t("sourcesTable.languageBias") }}</dt>
                    <dd><pre>{{ fmt(row.representative.language_bias) }}</pre></dd>
                  </div>
                  <div v-if="row.representative.author_profiles && row.representative.author_profiles.length">
                    <dt>{{ t("sourcesTable.authors") }}</dt>
                    <dd><pre>{{ fmt(row.representative.author_profiles) }}</pre></dd>
                  </div>
                  <div class="sources-table__contest">
                    <dt>{{ t("sourcesTable.contest") }}</dt>
                    <dd>
                      <!-- Wikidata first: a wrong country there is wrong for
                           everyone, and anyone can fix it. Filing an issue
                           against this tool only helps this tool. -->
                      <a
                        v-if="row.representative.wikidata_publisher?.wikidata_id"
                        :href="`https://www.wikidata.org/wiki/${row.representative.wikidata_publisher.wikidata_id}`"
                        target="_blank"
                        rel="noopener"
                      >{{ t("sourcesTable.fixOnWikidata", { id: row.representative.wikidata_publisher.wikidata_id }) }}</a>
                      <span v-else>{{ t("sourcesTable.noWikidataItem") }}</span>
                      <span aria-hidden="true"> · </span>
                      <a :href="contestUrl(row.representative)" target="_blank" rel="noopener">
                        {{ t("sourcesTable.reportHere") }}
                      </a>
                    </dd>
                  </div>
                  <div v-if="!hasAnyDetail(row.representative) && row.count === 1">
                    <dt>{{ t("sourcesTable.enrichedDetails") }}</dt>
                    <dd><p class="sources-table__nodetail">{{ t("sourcesTable.noDetails") }}</p></dd>
                  </div>
                </dl>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
    <div class="sources-table__pager">
      <CdxButton weight="quiet" :disabled="page === 0" @click="prev">
        <CdxIcon :icon="cdxIconPrevious" size="small" /> {{ t("sourcesTable.previous") }}
      </CdxButton>
      <span class="sources-table__pager-info">{{ t("sourcesTable.pageInfo", { page: page + 1, total: totalPages }) }}</span>
      <CdxButton weight="quiet" :disabled="page >= totalPages - 1" @click="next">
        {{ t("sourcesTable.next") }} <CdxIcon :icon="cdxIconNext" size="small" />
      </CdxButton>
    </div>
  </section>
</template>

<script setup>
import { ref, computed, watch, h } from "vue";
import { CdxButton, CdxIcon } from "@wikimedia/codex";
import { cdxIconNext, cdxIconPrevious, cdxIconLinkExternal } from "@wikimedia/codex-icons";
import {
  countryLabel,
  geographyNote,
  isAssumedLanguage,
  languageLabel,
  languageNote,
  leanBadge,
  reliabilityBadge,
} from "~/utils/labels.js";
import { groupSources } from "~/utils/groupSources.js";

const { t } = useI18n();
const props = defineProps({ analysis: { type: Object, required: true } });

const PAGE_SIZE = 20;
const page = ref(0);
const expanded = ref(null);
// Grouped by default: on a long article the flat list is 45 pages of the same
// handful of outlets, which buries the concentration instead of showing it.
const grouped = ref(true);

const groups = computed(() => groupSources(props.analysis.sources));

// One row shape for both modes, so the template never branches on `grouped`.
// Ungrouped rows are groups of one -- the collapsed fields then hold a single
// value and nothing is ever marked mixed.
const rows = computed(() => (grouped.value ? groups.value : singletons.value));
const singletons = computed(() =>
  props.analysis.sources.map((s, i) => ({
    key: `${s.url || s.domain || ""}#${i}`,
    domain: s.domain || "",
    count: 1,
    sources: [s],
    representative: s,
    country: single(s.geography?.country),
    region: single(s.geography?.region),
    political_leaning: single(s.political_leaning),
    reliability: single(s.reliability),
    language: single(s.language),
    language_source: single(s.language_source),
    note: s.geography?.note ?? null,
  })),
);

function single(value) {
  return { value: value ?? null, mixed: false, values: [value ?? null] };
}

function assumedLanguage(row) {
  return !row.language_source.mixed && isAssumedLanguage(row.language_source.value);
}

const totalPages = computed(() => Math.max(1, Math.ceil(rows.value.length / PAGE_SIZE)));
const paginated = computed(() =>
  rows.value.slice(page.value * PAGE_SIZE, (page.value + 1) * PAGE_SIZE),
);

// Switching mode renumbers every row, so a retained page or open row would
// point at something else entirely.
watch(grouped, () => {
  page.value = 0;
  expanded.value = null;
});

function toggle(i) {
  expanded.value = expanded.value === i ? null : i;
}
function prev() {
  page.value = Math.max(0, page.value - 1);
  expanded.value = null;
}
function next() {
  page.value = Math.min(totalPages.value - 1, page.value + 1);
  expanded.value = null;
}
function truncate(s, n) {
  if (!s) return "";
  return s.length > n ? s.slice(0, n) + "…" : s;
}
function hasDetail(d) {
  return d && typeof d === "object" && Object.keys(d).length > 0;
}
function hasAnyDetail(s) {
  return hasDetail(s.wikidata_publisher) || hasDetail(s.mbfc) || hasDetail(s.language_bias) || (s.author_profiles && s.author_profiles.length);
}
function fmt(o) {
  return JSON.stringify(o, null, 2);
}

// Pre-fills an issue with what the tool concluded and where, so a disagreement
// arrives with its evidence attached rather than as "this looks wrong".
function contestUrl(s) {
  const repo = "https://github.com/Superraptor/Wikipedia-Source-Bias";
  const title = `Source classification: ${s.domain || s.url}`;
  const body = [
    `**Article:** ${props.analysis.page_url || "?"}`,
    `**Revision:** ${props.analysis.revision_id || "unknown"}`,
    `**Method version:** ${props.analysis.method_version || "unknown"}`,
    "",
    `**Source:** ${s.url || s.domain}`,
    `**Country reported:** ${s.geography?.country ?? "?"}`,
    `**Region reported:** ${s.geography?.region ?? "?"}`,
    `**Political leaning reported:** ${s.political_leaning ?? "?"}`,
    `**Reliability reported:** ${s.reliability ?? "?"}`,
    s.wikidata_publisher?.wikidata_id
      ? `**Wikidata item used:** ${s.wikidata_publisher.wikidata_id}`
      : "**Wikidata item used:** none matched",
    "",
    "**What is wrong, and what the correct value should be:**",
    "",
  ].join("\n");
  return `${repo}/issues/new?title=${encodeURIComponent(title)}&body=${encodeURIComponent(body)}`;
}

// The value -> badge mapping lives in ~/utils/labels.js so it can be unit
// tested against both catalogues without mounting this table.
const LeanBadge = (badgeProps) => {
  const m = leanBadge(badgeProps.lean, t);
  return h("span", { class: `badge ${m.cls}` }, m.label);
};
LeanBadge.props = ["lean"];

const ReliabilityBadge = (badgeProps) => {
  const m = reliabilityBadge(badgeProps.level, t);
  return h("span", { class: `badge ${m.cls}` }, m.label);
};
ReliabilityBadge.props = ["level"];

/**
 * One collapsed field of a row.
 *
 * When a publisher's references disagree — rare, but it happens — the cell
 * says so and lists the values on hover instead of quietly showing whichever
 * one came first. Resolving a disagreement by picking one is how a table
 * starts lying.
 */
const Collapsed = (p) => {
  const { field, render, badge, muted } = p;
  if (field.mixed) {
    const shown = field.values.map((v) => (badge ? badge(v, t).label : render(v)));
    return h(
      "abbr",
      {
        class: "sources-table__mixed",
        title: t("sourcesTable.mixedValues", { values: shown.join(" · ") }),
      },
      t("sourcesTable.mixed"),
    );
  }
  if (badge) {
    const m = badge(field.value, t);
    return h("span", { class: `badge ${m.cls}` }, m.label);
  }
  return h("span", { class: muted ? "sources-table__assumed" : null }, render(field.value));
};
Collapsed.props = ["field", "render", "badge", "muted"];
</script>

<style scoped>
/* Below 640px the columns cannot coexist: the table became a horizontal
   scroller whose country / language / leaning / reliability columns sat
   off-screen, so the values that matter were invisible unless you thought to
   swipe. Each row becomes a card with labelled fields instead. */
@media (max-width: 640px) {
  .sources-table__scroll {
    overflow-x: visible;
  }
  .sources-table thead {
    /* Visually hidden, still announced to screen readers. */
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0 0 0 0);
    white-space: nowrap;
  }
  .sources-table table,
  .sources-table tbody,
  .sources-table tr,
  .sources-table td {
    display: block;
    width: 100%;
  }
  .sources-table__row {
    border: 1px solid var(--wsi-line-soft);
    border-radius: 4px;
    padding: var(--space-2);
    margin-bottom: var(--space-2);
  }
  .sources-table__row td {
    border-bottom: 0;
    padding: 2px 0;
  }
  .sources-table__row td[data-label]::before {
    content: attr(data-label) " ";
    font-family: var(--font-mono);
    font-size: 0.68rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--wsi-ink-faint);
    margin-right: 0.4em;
  }
  .sources-table__src {
    min-width: 0;
  }
  .sources-table__url {
    word-break: break-all;
  }
  .sources-table__detail td {
    padding: var(--space-2) 0;
  }
  .sources-table__detail pre {
    white-space: pre-wrap;
    word-break: break-word;
  }
}
.sources-table {
  padding: var(--space-5);
}
.sources-table__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}
.sources-table__count {
  font-family: var(--font-mono);
  font-size: 0.8rem;
  color: var(--wsi-ink-faint);
}
.sources-table__scroll {
  overflow-x: auto;
}
.sources-table table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9rem;
}
.sources-table th {
  text-align: left;
  padding: var(--space-2) var(--space-3);
  font-family: var(--font-mono);
  font-size: 0.7rem;
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--wsi-ink-faint);
  border-bottom: 1px solid var(--wsi-line);
  white-space: nowrap;
}
.sources-table td {
  padding: var(--space-3);
  border-bottom: 1px solid var(--wsi-line-soft);
  vertical-align: top;
  color: var(--wsi-ink);
}
.sources-table__row {
  cursor: pointer;
  transition: background 0.15s ease;
}
.sources-table__row:hover { background: var(--wsi-surface-raised); }
.sources-table__row--open { background: var(--wsi-blue-050); }
/* 220px here plus a fifth column overflowed the panel, so the reliability
   badge sat off-screen behind a horizontal scrollbar. Grouped rows show a
   compact count instead of the full URL, so the column no longer needs it. */
.sources-table__src {
  min-width: 160px;
}
.sources-table td,
.sources-table th {
  padding-left: var(--space-2);
  padding-right: var(--space-2);
}
.sources-table__domain {
  display: block;
  font-weight: 600;
  color: var(--wsi-ink);
}
.sources-table__link {
  color: var(--wsi-blue);
  text-decoration: none;
  display: inline-flex;
  align-items: center;
  gap: 0.3em;
}
.sources-table__link:hover {
  text-decoration: underline;
}
.sources-table__link:focus-visible {
  outline: 2px solid var(--wsi-blue);
  outline-offset: 2px;
  border-radius: 2px;
}
.sources-table__url {
  display: block;
  font-family: var(--font-mono);
  font-size: 0.76rem;
  color: var(--wsi-ink-faint);
  margin-top: 2px;
  word-break: break-all;
}
.sources-table__detail td {
  background: var(--wsi-surface-raised);
  padding: var(--space-4) var(--space-5);
}
.sources-table__detail-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: var(--space-4);
  margin: 0;
}
.sources-table__detail-grid dt {
  font-family: var(--font-mono);
  font-size: 0.7rem;
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--wsi-ink-faint);
  margin-bottom: var(--space-2);
}
.sources-table__detail-grid dd {
  margin: 0;
}
.sources-table__detail-grid pre {
  white-space: pre-wrap;
  word-break: break-word;
  font-family: var(--font-mono);
  font-size: 0.78rem;
  color: var(--wsi-ink-soft);
  margin: 0;
  line-height: 1.5;
}
.sources-table__nodetail {
  font-size: 0.85rem;
  color: var(--wsi-ink-soft);
  font-style: italic;
}
.sources-table__pager {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin-top: var(--space-4);
}
.sources-table__pager-info {
  font-family: var(--font-mono);
  font-size: 0.82rem;
  color: var(--wsi-ink-soft);
}

:deep(.badge) {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 500;
  line-height: 1.5;
  border: 1px solid transparent;
  /* Wikidata alignment labels run long ("social liberalism, centre-left").
     Held on one line they set the column's width and pushed reliability out
     of the panel, so they wrap rather than the table overflowing. */
  white-space: normal;
  text-wrap: balance;
}
:deep(.lean--left) { background: var(--background-color-progressive-subtle); color: var(--color-progressive--hover); border-color: #c8ddf3; }
:deep(.lean--right) { background: var(--background-color-destructive-subtle); color: var(--color-destructive); border-color: #f6b5b3; }
:deep(.lean--center) { background: var(--background-color-progressive-subtle); color: var(--color-progressive--hover); border-color: #cfe0f5; }
:deep(.lean--neutral) { background: var(--background-color-success-subtle); color: var(--color-success); border-color: #c6e3d8; }
:deep(.lean--unknown) { background: var(--background-color-neutral-subtle); color: var(--color-subtle); border-color: var(--border-color-subtle); }
:deep(.rel--academic) { background: var(--background-color-progressive-subtle); color: var(--color-progressive--hover); border-color: #c8ddf3; }
:deep(.rel--high) { background: var(--background-color-success-subtle); color: var(--color-success); border-color: #c6e3d8; }
:deep(.rel--medium) { background: var(--background-color-warning-subtle); color: var(--color-warning); border-color: #f0d878; }
:deep(.rel--low) { background: var(--background-color-destructive-subtle); color: var(--color-destructive); border-color: #f6b5b3; }
:deep(.rel--unknown) { background: var(--background-color-neutral-subtle); color: var(--color-subtle); border-color: var(--border-color-subtle); }

.sources-table__note {
  margin-left: 0.35em;
  cursor: help;
  border: 0;
  text-decoration: none;
  color: var(--wsi-ink-faint);
  font-size: 0.9em;
}
.sources-table__meta {
  display: flex;
  align-items: baseline;
  gap: var(--space-3);
}
.sources-table__toggle {
  display: inline-flex;
  align-items: center;
  gap: 0.4em;
  font-size: 0.82rem;
  color: var(--wsi-ink-soft);
  cursor: pointer;
  white-space: nowrap;
}
.sources-table__badge-count {
  display: inline-block;
  margin-top: 3px;
  padding: 0 7px;
  border-radius: 999px;
  background: var(--background-color-neutral-subtle);
  border: 1px solid var(--border-color-subtle);
  font-family: var(--font-mono);
  font-size: 0.72rem;
  color: var(--wsi-ink-soft);
}
/* An assumed value must not read with the same authority as a measured one. */
.sources-table__assumed {
  color: var(--wsi-ink-faint);
  font-style: italic;
}
.sources-table__mixed {
  cursor: help;
  border: 0;
  text-decoration: underline dotted;
  font-family: var(--font-mono);
  font-size: 0.78rem;
  color: var(--wsi-ink-soft);
}
.sources-table__ref-list {
  margin: 0;
  padding-left: 1.2em;
  max-height: 16rem;
  overflow-y: auto;
  font-family: var(--font-mono);
  font-size: 0.76rem;
  line-height: 1.7;
}
.sources-table__ref-list a {
  word-break: break-all;
}
/* The reference list is the widest thing in the panel; let it take the row. */
.sources-table__refs {
  grid-column: 1 / -1;
}

@media (max-width: 640px) {
  /* Title and subtitle stop competing for a ~200px row. */
  .sources-table__head {
    flex-direction: column;
    align-items: flex-start;
    gap: var(--space-1);
  }
}
</style>
