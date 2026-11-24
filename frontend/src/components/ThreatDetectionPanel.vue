<script setup>
import { reactive, watch } from 'vue'
import { CheckCircle2, Clock3, LoaderCircle, Save, ShieldAlert, WifiOff } from '@lucide/vue'

const props = defineProps({
  rules: { type: Array, default: () => [] },
  savingRuleId: { type: String, default: null },
})

const emit = defineEmits(['save'])
const drafts = reactive({})

watch(
  () => props.rules,
  (rules) => {
    for (const rule of rules) {
      drafts[rule.id] = {
        threshold: rule.threshold,
        time_window_seconds: rule.time_window_seconds,
        sustained_seconds: rule.sustained_seconds,
        severity: rule.severity,
      }
    }
  },
  { immediate: true, deep: true },
)

function formatDuration(seconds) {
  if (!seconds) return '—'
  if (seconds % 60 === 0) return `${seconds / 60} min`
  return `${seconds} sec`
}

function formatDate(value) {
  if (!value) return 'Never triggered'
  const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  if (Number.isNaN(date.getTime())) return 'Unknown time'
  return new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

function toggleRule(rule) {
  emit('save', { ruleId: rule.id, payload: { enabled: !rule.enabled } })
}

function saveRule(rule) {
  const draft = drafts[rule.id]
  if (!draft) return
  const payload = {
    threshold: Number(draft.threshold),
    time_window_seconds: Number(draft.time_window_seconds),
    severity: draft.severity,
  }
  if (rule.sustained_seconds !== null) payload.sustained_seconds = Number(draft.sustained_seconds)
  emit('save', { ruleId: rule.id, payload })
}
</script>

<template>
  <div>
    <div v-if="rules.length" class="grid gap-4 xl:grid-cols-2">
      <article v-for="rule in rules" :key="rule.id" class="overflow-hidden rounded-[18px] border border-line bg-white shadow-panel dark:border-[#356845] dark:bg-[#1d4436]">
        <header class="flex items-start justify-between gap-4 border-b border-line px-4 py-3.5 dark:border-[#356845]">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <h3 class="text-sm font-semibold text-copy dark:text-[#f2f5ea]">{{ rule.rule_name }}</h3>
              <span class="rounded-full px-2 py-1 text-[8px] font-bold uppercase tracking-wide" :class="rule.enabled ? 'bg-brand-50 text-brand-700 dark:bg-brand-600/10 dark:text-[#c1d78a]' : 'bg-canvas text-muted dark:bg-[#245845] dark:text-[#acb9a4]'">
                {{ rule.enabled ? 'Enabled' : 'Disabled' }}
              </span>
            </div>
            <p class="mt-1 text-[10px] leading-4 text-muted dark:text-[#acb9a4]">{{ rule.description }}</p>
          </div>
          <button
            type="button"
            role="switch"
            :aria-checked="rule.enabled"
            :disabled="Boolean(savingRuleId)"
            class="relative mt-0.5 h-6 w-11 shrink-0 rounded-full transition focus:outline-none focus:ring-2 focus:ring-brand-600/30 disabled:opacity-50"
            :class="rule.enabled ? 'bg-brand-600' : 'bg-[#cfdbc6] dark:bg-[#4b6855]'"
            @click="toggleRule(rule)"
          >
            <span class="absolute left-1 top-1 flex h-4 w-4 items-center justify-center rounded-full bg-white shadow-sm transition" :class="rule.enabled ? 'translate-x-5' : ''">
              <LoaderCircle v-if="savingRuleId === rule.id" :size="10" class="animate-spin text-brand-700" />
            </span>
          </button>
        </header>

        <div class="p-4">
          <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <label class="text-[9px] font-semibold uppercase tracking-[0.1em] text-muted dark:text-[#acb9a4]">
              Threshold
              <input v-model.number="drafts[rule.id].threshold" type="number" min="1" max="100000" class="mt-1 h-9 w-full rounded-lg border border-line bg-white px-2 text-xs font-medium text-copy outline-none focus:border-brand-600 focus:ring-2 focus:ring-brand-600/10 dark:border-[#426f4f] dark:bg-[#214e3d] dark:text-[#f2f5ea]" />
            </label>
            <label class="text-[9px] font-semibold uppercase tracking-[0.1em] text-muted dark:text-[#acb9a4]">
              Window (sec)
              <input v-model.number="drafts[rule.id].time_window_seconds" type="number" min="10" max="86400" class="mt-1 h-9 w-full rounded-lg border border-line bg-white px-2 text-xs font-medium text-copy outline-none focus:border-brand-600 focus:ring-2 focus:ring-brand-600/10 dark:border-[#426f4f] dark:bg-[#214e3d] dark:text-[#f2f5ea]" />
            </label>
            <label v-if="rule.sustained_seconds !== null" class="text-[9px] font-semibold uppercase tracking-[0.1em] text-muted dark:text-[#acb9a4]">
              Sustained (sec)
              <input v-model.number="drafts[rule.id].sustained_seconds" type="number" min="10" max="86400" class="mt-1 h-9 w-full rounded-lg border border-line bg-white px-2 text-xs font-medium text-copy outline-none focus:border-brand-600 focus:ring-2 focus:ring-brand-600/10 dark:border-[#426f4f] dark:bg-[#214e3d] dark:text-[#f2f5ea]" />
            </label>
            <label class="text-[9px] font-semibold uppercase tracking-[0.1em] text-muted dark:text-[#acb9a4]">
              Severity
              <select v-model="drafts[rule.id].severity" class="mt-1 h-9 w-full rounded-lg border border-line bg-white px-2 text-xs font-medium text-copy outline-none focus:border-brand-600 focus:ring-2 focus:ring-brand-600/10 dark:border-[#426f4f] dark:bg-[#214e3d] dark:text-[#f2f5ea]">
                <option value="info">Info</option>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="critical">Critical</option>
              </select>
            </label>
          </div>

          <div class="mt-4 grid gap-2 rounded-xl bg-canvas p-3 text-[9px] text-muted dark:bg-[#214e3d] dark:text-[#acb9a4] sm:grid-cols-3">
            <span class="inline-flex items-center gap-1.5"><ShieldAlert :size="12" /> {{ rule.triggered_count }} triggers</span>
            <span class="inline-flex items-center gap-1.5"><Clock3 :size="12" /> {{ formatDate(rule.last_detected_at) }}</span>
            <span class="inline-flex items-center gap-1.5" :class="rule.sync_status === 'synced' ? 'text-brand-700 dark:text-[#c1d78a]' : rule.sync_status === 'error' ? 'text-red-700 dark:text-red-300' : ''">
              <CheckCircle2 v-if="rule.sync_status === 'synced'" :size="12" />
              <WifiOff v-else :size="12" />
              Collector {{ rule.sync_status }}
            </span>
          </div>

          <div class="mt-3 flex items-center justify-between gap-3">
            <p class="text-[9px] text-muted dark:text-[#acb9a4]">
              {{ rule.threshold }} events / {{ formatDuration(rule.time_window_seconds) }}
              <span v-if="rule.sustained_seconds"> · sustained {{ formatDuration(rule.sustained_seconds) }}</span>
            </p>
            <button type="button" :disabled="Boolean(savingRuleId)" class="inline-flex h-8 items-center gap-1.5 rounded-lg bg-brand-700 px-3 text-[9px] font-semibold text-white transition hover:bg-[#315c31] disabled:opacity-50" @click="saveRule(rule)">
              <LoaderCircle v-if="savingRuleId === rule.id" :size="12" class="animate-spin" />
              <Save v-else :size="12" /> Save
            </button>
          </div>
        </div>
      </article>
    </div>
    <div v-else class="flex min-h-48 items-center justify-center rounded-[18px] border border-line bg-white px-5 text-center text-xs text-muted shadow-panel dark:border-[#356845] dark:bg-[#1d4436] dark:text-[#acb9a4]">
      No detection rules are available.
    </div>
  </div>
</template>
