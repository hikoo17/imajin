<script setup>
import { onMounted, ref, watch } from 'vue'
import { AlertCircle, ChevronDown, ChevronLeft, ChevronRight, LoaderCircle, Search } from '@lucide/vue'
import { getSecurityLogs } from '../services/api'

const props = defineProps({
  refreshKey: { type: Number, default: 0 },
  preset: { type: Object, default: null },
})

const items = ref([])
const total = ref(0)
const pages = ref(1)
const page = ref(1)
const pageSize = 25
const loading = ref(true)
const error = ref('')
const search = ref(props.preset?.search || '')
const severity = ref('')
const source = ref(props.preset?.source || '')
const eventType = ref(props.preset?.eventType || '')
const startDate = ref('')
const endDate = ref('')
const expanded = ref(new Set())

async function load({ quiet = false } = {}) {
  if (!quiet) loading.value = true
  error.value = ''
  try {
    const data = await getSecurityLogs({
      page: page.value,
      page_size: pageSize,
      ...(search.value.trim() ? { search: search.value.trim() } : {}),
      ...(severity.value ? { severity: severity.value } : {}),
      ...(source.value.trim() ? { source: source.value.trim() } : {}),
      ...(eventType.value.trim() ? { event_type: eventType.value.trim() } : {}),
      ...(startDate.value ? { start_at: `${startDate.value}T00:00:00Z` } : {}),
      ...(endDate.value ? { end_at: `${endDate.value}T23:59:59Z` } : {}),
    })
    items.value = data.items
    total.value = data.total
    pages.value = data.pages
    expanded.value = new Set()
  } catch (requestError) {
    error.value = requestError.message
  } finally {
    loading.value = false
  }
}

function applyFilters() {
  page.value = 1
  load()
}

function applyPreset(preset) {
  search.value = preset?.search || ''
  severity.value = ''
  source.value = preset?.source || ''
  eventType.value = preset?.eventType || ''
  startDate.value = ''
  endDate.value = ''
  page.value = 1
  load()
}

function changePage(value) {
  if (value < 1 || value > pages.value || value === page.value) return
  page.value = value
  load()
}

function toggleRaw(id) {
  const next = new Set(expanded.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expanded.value = next
}

function formatDate(value) {
  if (!value) return 'Unknown'
  const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  return Number.isNaN(date.getTime())
    ? 'Unknown'
    : new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium', timeStyle: 'medium' }).format(date)
}

function severityClass(value) {
  return {
    critical: 'bg-red-100 text-red-800 dark:bg-red-950/50 dark:text-red-300',
    high: 'bg-orange-100 text-orange-800 dark:bg-orange-950/50 dark:text-orange-300',
    medium: 'bg-amber-100 text-amber-800 dark:bg-amber-950/50 dark:text-amber-300',
    low: 'bg-blue-100 text-blue-800 dark:bg-blue-950/50 dark:text-blue-300',
    info: 'bg-canvas text-muted dark:bg-[#571820] dark:text-[#dfc7ca]',
  }[value]
}

watch(() => props.refreshKey, () => load({ quiet: true }))
watch(() => props.preset?.key, () => applyPreset(props.preset))
onMounted(load)
</script>

<template>
  <div>
    <form class="dashboard-card grid gap-2 p-3 sm:grid-cols-2 lg:grid-cols-4" @submit.prevent="applyFilters">
      <label class="relative lg:col-span-2"><span class="sr-only">Search logs</span><Search :size="14" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" /><input v-model="search" type="search" maxlength="120" placeholder="Search logs" class="h-9 w-full rounded-lg border border-line bg-white pl-9 pr-3 text-[10px] outline-none focus:border-brand-600 dark:border-[#83343e] dark:bg-[#51171d]" /></label>
      <select v-model="severity" class="h-9 rounded-lg border border-line bg-white px-3 text-[10px] outline-none focus:border-brand-600 dark:border-[#83343e] dark:bg-[#51171d]"><option value="">All severities</option><option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option><option value="info">Info</option></select>
      <input v-model="source" maxlength="64" placeholder="Source (e.g. ssh-journal)" class="h-9 rounded-lg border border-line bg-white px-3 text-[10px] outline-none focus:border-brand-600 dark:border-[#83343e] dark:bg-[#51171d]" />
      <input v-model="eventType" maxlength="64" placeholder="Event type" class="h-9 rounded-lg border border-line bg-white px-3 text-[10px] outline-none focus:border-brand-600 dark:border-[#83343e] dark:bg-[#51171d]" />
      <label class="flex items-center gap-2 rounded-lg border border-line bg-white px-3 text-[9px] text-muted dark:border-[#83343e] dark:bg-[#51171d]"><span>From</span><input v-model="startDate" type="date" class="min-w-0 flex-1 bg-transparent text-[10px] text-copy outline-none dark:text-[#fff7f7]" /></label>
      <label class="flex items-center gap-2 rounded-lg border border-line bg-white px-3 text-[9px] text-muted dark:border-[#83343e] dark:bg-[#51171d]"><span>To</span><input v-model="endDate" type="date" class="min-w-0 flex-1 bg-transparent text-[10px] text-copy outline-none dark:text-[#fff7f7]" /></label>
      <button type="submit" class="inline-flex h-9 items-center justify-center gap-1.5 rounded-lg bg-brand-700 px-4 text-[10px] font-semibold text-white hover:bg-[#6e1823]"><Search :size="13" /> Filter</button>
    </form>

    <div v-if="error" class="mt-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/25 dark:text-red-300" role="alert"><AlertCircle :size="15" class="mt-0.5 shrink-0" />{{ error }}</div>

    <section class="dashboard-card mt-4 overflow-hidden" aria-label="Collected security logs">
      <div v-if="loading" class="flex min-h-48 items-center justify-center"><LoaderCircle :size="20" class="animate-spin text-brand-600" /></div>
      <template v-else>
        <div class="divide-y divide-line dark:divide-[#6f2932]">
          <article v-for="event in items" :key="event.id" class="px-4 py-3">
            <div class="grid gap-2 lg:grid-cols-[10rem_10rem_11rem_minmax(0,1fr)_auto] lg:items-center">
              <time class="text-[9px] text-muted dark:text-[#d8bfc2]" :datetime="event.observed_at">{{ formatDate(event.observed_at) }}</time>
              <div class="min-w-0"><p class="truncate text-[10px] font-semibold">{{ event.source }}</p><p class="mt-0.5 truncate text-[8px] uppercase tracking-wide text-muted">{{ event.collector_id }} · {{ event.classification }}</p></div>
              <div class="min-w-0"><p class="truncate text-[10px] font-medium">{{ event.event_type }}</p><p class="mt-0.5 truncate font-mono text-[9px] text-muted">{{ event.source_ip || event.target_service || 'local' }}<span v-if="event.destination_port">:{{ event.destination_port }}</span></p></div>
              <p class="text-[10px] leading-4 text-[#745c60] dark:text-[#e6d0d3]">{{ event.description }}</p>
              <div class="flex items-center gap-2"><span class="rounded-full px-2 py-1 text-[8px] font-bold uppercase" :class="severityClass(event.severity)">{{ event.severity }}</span><button v-if="event.raw_event" type="button" class="inline-flex h-7 items-center gap-1 rounded-lg border border-line px-2 text-[8px] font-semibold text-muted hover:text-copy dark:border-[#83343e]" @click="toggleRaw(event.id)">Raw <ChevronDown :size="10" class="transition" :class="expanded.has(event.id) ? 'rotate-180' : ''" /></button></div>
            </div>
            <pre v-if="event.raw_event && expanded.has(event.id)" class="mt-3 overflow-x-auto rounded-xl bg-[#0d1117] p-3 text-[9px] leading-4 text-[#c9d1d9]">{{ event.raw_event }}</pre>
          </article>
          <div v-if="!items.length" class="flex min-h-40 items-center justify-center px-4 text-center text-xs text-muted dark:text-[#d8bfc2]">No security logs match the current filters.</div>
        </div>
        <footer class="flex items-center justify-between border-t border-line px-4 py-3 text-[9px] text-muted dark:border-[#6f2932] dark:text-[#d8bfc2]"><span>{{ total }} normalized events</span><div class="flex items-center gap-2"><button type="button" :disabled="page <= 1" class="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line disabled:opacity-40 dark:border-[#83343e]" @click="changePage(page - 1)"><ChevronLeft :size="13" /></button><span>Page {{ page }} / {{ pages }}</span><button type="button" :disabled="page >= pages" class="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line disabled:opacity-40 dark:border-[#83343e]" @click="changePage(page + 1)"><ChevronRight :size="13" /></button></div></footer>
      </template>
    </section>
    <p class="mt-3 text-[9px] leading-4 text-muted dark:text-[#d8bfc2]">Raw excerpts are redacted by both the collector and API, are visible only to administrators, and are removed according to the configured short retention period.</p>
  </div>
</template>
