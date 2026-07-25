<template>
  <div class="partial" role="status" aria-live="polite">
    <span class="partial__spinner" aria-hidden="true"></span>
    <div class="partial__body">
      <p class="partial__headline">{{ headline }}</p>
      <p class="partial__sub">{{ t("partial.caveat") }}</p>
    </div>
    <div v-if="progress?.pct !== null && progress?.pct !== undefined" class="partial__meter">
      <div class="partial__bar"><span :style="{ width: progress.pct + '%' }"></span></div>
      <span class="partial__pct">{{ progress.pct }}%</span>
    </div>
  </div>
</template>

<script setup>
/**
 * Banner shown above a dashboard whose analysis is still running.
 *
 * Every reference is analysed, so a large article takes minutes. Results are
 * published as they accumulate -- which is only honest if the reader is told
 * the figures are provisional and will move.
 */
import { computed } from "vue";

const props = defineProps({ progress: { type: Object, default: null } });
const { t } = useI18n();

const headline = computed(() => {
  const p = props.progress;
  if (p?.done != null && p?.total != null) {
    return t("partial.headlineCounted", { done: p.done, total: p.total });
  }
  return t("partial.headline");
});
</script>

<style scoped>
.partial {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  margin-bottom: var(--space-4);
  border: 1px solid var(--wsi-blue);
  border-radius: 4px;
  background: var(--wsi-blue-050, rgba(51, 102, 204, 0.06));
}
.partial__spinner {
  width: 16px;
  height: 16px;
  flex: none;
  border-radius: 50%;
  border: 2px solid var(--wsi-line-soft);
  border-top-color: var(--wsi-blue);
  animation: wsi-spin 0.8s linear infinite;
}
@media (prefers-reduced-motion: reduce) {
  .partial__spinner { animation: none; }
}
.partial__body { flex: 1; min-width: 0; }
.partial__headline {
  margin: 0;
  font-weight: 600;
  color: var(--wsi-ink);
}
.partial__sub {
  margin: 2px 0 0;
  font-size: 0.85rem;
  color: var(--wsi-ink-soft);
}
.partial__meter {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex: none;
}
.partial__bar {
  width: 6rem;
  height: 6px;
  border-radius: 3px;
  background: var(--wsi-line);
  overflow: hidden;
}
.partial__bar span {
  display: block;
  height: 100%;
  background: var(--wsi-blue);
  transition: width 0.4s ease;
}
.partial__pct {
  font-variant-numeric: tabular-nums;
  font-size: 0.85rem;
  color: var(--wsi-ink-soft);
}
@media (max-width: 640px) {
  .partial { flex-wrap: wrap; }
  .partial__meter { width: 100%; }
  .partial__bar { flex: 1; width: auto; }
}
</style>
