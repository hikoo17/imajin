<script setup>
import { onMounted, ref, watch } from 'vue'
import { AlertCircle, ChevronLeft, ChevronRight, Eye, LoaderCircle, Search, X } from '@lucide/vue'
import { getSecurityIncident, getSecurityIncidents, updateSecurityIncident } from '../services/api'

const props = defineProps({
  refreshKey: { type: Number, default: 0 },
})

const items = ref([])
const total = ref(0)
const pages = ref(1)
const page = ref(1)
const pageSize = 25
const loading = ref(true)
const error = ref('')
const search = ref('')
const severity = ref('')
const status = ref('')
const category = ref('')
const startDate = ref('')
const endDate = ref('')
const detail = ref(null)
const detailLoading = ref(false)
const savingStatus = ref(false)
const nextStatus = ref('new')

async function load({ quiet = false } = {}) {
  if (!quiet) loading.value = true
  error.value = ''
  try {
    const data = await getSecurityIncidents({
      page: page.value,
      page_size: pageSize,
      ...(search.value.trim() ? { search: search.value.trim() } : {}),
      ...(severity.value ? { severity: severity.value } : {}),
      ...(status.value ? { status: status.value } : {}),
      ...(category.value.trim() ? { category: category.value.trim() } : {}),
      ...(startDate.value ? { start_at: `${startDate.value}T00:00:00Z` } : {}),
      ...(endDate.value ? { end_at: `${endDate.value}T23:59:59Z` } : {}),
    })
    items.value = data.items
    total.value = data.total
    pages.value = data.pages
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

async function openDetail(incident) {
  detailLoading.value = true
  detail.value = null
  error.value = ''
  try {
    detail.value = await getSecurityIncident(incident.id)
    nextStatus.value = detail.value.status
  } catch (requestError) {
    error.value = requestError.message
  } finally {
    detailLoading.value = false
  }
}

async function saveStatus() {
  if (!detail.value || savingStatus.value || nextStatus.value === detail.value.status) return
  savingStatus.value = true
  error.value = ''
  try {
    detail.value = await updateSecurityIncident(detail.value.id, { status: nextStatus.value })
    const index = items.value.findIndex((item) => item.id === detail.value.id)
    if (index >= 0) items.value.splice(index, 1, { ...items.value[index], status: detail.value.status })
  } catch (requestError) {
    error.value = requestError.message
  } finally {
    savingStatus.value = false
  }
}

function changePage(value) {
  if (value < 1 || value > pages.value || value === page.value) return
  page.value = value
  load()
}

function parseDate(value) {
  if (!value) return null
  const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? null : date
}

function formatDate(value) {
  const date = parseDate(value)
  return date
    ? new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium', timeStyle: 'short' }).format(date)
    : 'Unknown'
}

function severityClass(value) {
  return {
    critical: 'bg-red-100 text-red-800 dark:bg-red-950/50 dark:text-red-300',
    high: 'bg-orange-100 text-orange-800 dark:bg-orange-950/50 dark:text-orange-300',
    medium: 'bg-amber-100 text-amber-800 dark:bg-amber-950/50 dark:text-amber-300',
    low: 'bg-blue-100 text-blue-800 dark:bg-blue-950/50 dark:text-blue-300',
    info: 'bg-canvas text-muted dark:bg-[#18251f] dark:text-[#91a49a]',
  }[value]
}

function statusClass(value) {
  return {
    new: 'text-red-700 dark:text-red-300',
    investigating: 'text-amber-700 dark:text-amber-300',
    resolved: 'text-brand-700 dark:text-[#8ed6bb]',
    false_positive: 'text-muted dark:text-[#91a49a]',
  }[value]
}

function prettify(value) {
  return String(value || '').replaceAll('_', ' ')
}

watch(() => props.refreshKey, () => load({ quiet: true }))
onMounted(load)
</script>

<template>
  <div>
    <form class="grid gap-2 rounded-[18px] border border-line bg-white p-3 shadow-panel dark:border-[#293b32] dark:bg-[#111c17] sm:grid-cols-2 lg:grid-cols-4" @submit.prevent="applyFilters">
      <label class="relative lg:col-span-2">
        <span class="sr-only">Search incidents</span>
        <Search :size="14" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
        <input v-model="search" type="search" maxlength="120" placeholder="Search incident, IP, or description" class="h-9 w-full rounded-lg border border-line bg-white pl-9 pr-3 text-[10px] text-copy outline-none focus:border-brand-600 focus:ring-2 focus:ring-brand-600/10 dark:border-[#304239] dark:bg-[#14201b] dark:text-[#edf4f0]" />
      </label>
      <select v-model="severity" class="h-9 rounded-lg border border-line bg-white px-3 text-[10px] text-copy outline-none focus:border-brand-600 dark:border-[#304239] dark:bg-[#14201b] dark:text-[#edf4f0]">
        <option value="">All severities</option><option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option><option value="info">Info</option>
      </select>
      <select v-model="status" class="h-9 rounded-lg border border-line bg-white px-3 text-[10px] text-copy outline-none focus:border-brand-600 dark:border-[#304239] dark:bg-[#14201b] dark:text-[#edf4f0]">
        <option value="">All statuses</option><option value="new">New</option><option value="investigating">Investigating</option><option value="resolved">Resolved</option><option value="false_positive">False positive</option>
      </select>
      <input v-model="category" maxlength="64" placeholder="Category (optional)" class="h-9 rounded-lg border border-line bg-white px-3 text-[10px] text-copy outline-none focus:border-brand-600 dark:border-[#304239] dark:bg-[#14201b] dark:text-[#edf4f0]" />
      <label class="flex items-center gap-2 rounded-lg border border-line bg-white px-3 text-[9px] text-muted dark:border-[#304239] dark:bg-[#14201b]"><span>From</span><input v-model="startDate" type="date" class="min-w-0 flex-1 bg-transparent text-[10px] text-copy outline-none dark:text-[#edf4f0]" /></label>
      <label class="flex items-center gap-2 rounded-lg border border-line bg-white px-3 text-[9px] text-muted dark:border-[#304239] dark:bg-[#14201b]"><span>To</span><input v-model="endDate" type="date" class="min-w-0 flex-1 bg-transparent text-[10px] text-copy outline-none dark:text-[#edf4f0]" /></label>
      <button type="submit" class="inline-flex h-9 items-center justify-center gap-1.5 rounded-lg bg-brand-700 px-4 text-[10px] font-semibold text-white hover:bg-[#0e6044]"><Search :size="13" /> Filter</button>
    </form>

    <div v-if="error" class="mt-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/25 dark:text-red-300" role="alert"><AlertCircle :size="15" class="mt-0.5 shrink-0" />{{ error }}</div>

    <div class="mt-4 overflow-hidden rounded-[18px] border border-line bg-white shadow-panel dark:border-[#293b32] dark:bg-[#111c17]">
      <div v-if="loading" class="flex min-h-48 items-center justify-center"><LoaderCircle :size="20" class="animate-spin text-brand-600" /></div>
      <template v-else>
        <div class="grid gap-3 p-3 lg:hidden">
          <article v-for="incident in items" :key="incident.id" class="rounded-xl border border-line p-3 dark:border-[#304239]">
            <div class="flex items-start justify-between gap-3"><div class="min-w-0"><p class="truncate text-xs font-semibold">{{ incident.title }}</p><p class="mt-1 truncate font-mono text-[9px] text-muted dark:text-[#81958a]">{{ incident.incident_uid }}</p></div><span class="rounded-full px-2 py-1 text-[8px] font-bold uppercase" :class="severityClass(incident.severity)">{{ incident.severity }}</span></div>
            <div class="mt-3 grid grid-cols-2 gap-2 text-[9px]"><p><span class="text-muted">Source</span><br>{{ incident.source_ip || incident.target_service || 'Local' }}</p><p><span class="text-muted">Occurrences</span><br>{{ incident.occurrences }}</p><p><span class="text-muted">Detected</span><br>{{ formatDate(incident.first_detected) }}</p><p><span class="text-muted">Status</span><br><span class="font-semibold capitalize" :class="statusClass(incident.status)">{{ prettify(incident.status) }}</span></p></div>
            <button type="button" class="mt-3 inline-flex h-8 w-full items-center justify-center gap-1.5 rounded-lg border border-line text-[9px] font-semibold hover:bg-brand-50 hover:text-brand-700 dark:border-[#304239]" @click="openDetail(incident)"><Eye :size="12" /> View details</button>
          </article>
        </div>

        <div class="hidden overflow-x-auto lg:block">
          <table class="w-full min-w-[960px] border-collapse text-left">
            <thead><tr class="border-b border-line bg-canvas text-[9px] font-semibold uppercase tracking-[0.11em] text-muted dark:border-[#293b32] dark:bg-[#14201b] dark:text-[#81958a]"><th class="px-4 py-3">Incident ID</th><th class="px-4 py-3">Threat</th><th class="px-4 py-3">Source IP</th><th class="px-4 py-3">Severity</th><th class="px-4 py-3">First detected</th><th class="px-4 py-3 text-center">Occurrences</th><th class="px-4 py-3">Status</th><th class="px-4 py-3 text-right">Actions</th></tr></thead>
            <tbody>
              <tr v-for="incident in items" :key="incident.id" class="border-b border-line last:border-b-0 dark:border-[#293b32]">
                <td class="max-w-40 px-4 py-3"><p class="truncate font-mono text-[9px] text-muted dark:text-[#81958a]" :title="incident.incident_uid">{{ incident.incident_uid }}</p></td>
                <td class="max-w-64 px-4 py-3"><p class="truncate text-[10px] font-semibold" :title="incident.title">{{ incident.title }}</p><p class="mt-0.5 text-[9px] capitalize text-muted dark:text-[#81958a]">{{ prettify(incident.incident_type) }}</p></td>
                <td class="px-4 py-3 font-mono text-[9px]">{{ incident.source_ip || '—' }}</td>
                <td class="px-4 py-3"><span class="rounded-full px-2 py-1 text-[8px] font-bold uppercase" :class="severityClass(incident.severity)">{{ incident.severity }}</span></td>
                <td class="px-4 py-3 text-[9px] text-muted dark:text-[#81958a]">{{ formatDate(incident.first_detected) }}</td>
                <td class="px-4 py-3 text-center text-[10px] font-semibold">{{ incident.occurrences }}</td>
                <td class="px-4 py-3 text-[9px] font-semibold capitalize" :class="statusClass(incident.status)">{{ prettify(incident.status) }}</td>
                <td class="px-4 py-3 text-right"><button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line px-2.5 text-[9px] font-semibold hover:bg-brand-50 hover:text-brand-700 dark:border-[#304239]" @click="openDetail(incident)"><Eye :size="12" /> Details</button></td>
              </tr>
              <tr v-if="!items.length"><td colspan="8" class="px-4 py-14 text-center text-xs text-muted dark:text-[#81958a]">No incidents match the current filters.</td></tr>
            </tbody>
          </table>
        </div>

        <footer class="flex items-center justify-between border-t border-line px-4 py-3 text-[9px] text-muted dark:border-[#293b32] dark:text-[#81958a]"><span>{{ total }} incidents</span><div class="flex items-center gap-2"><button type="button" :disabled="page <= 1" class="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line disabled:opacity-40 dark:border-[#304239]" @click="changePage(page - 1)"><ChevronLeft :size="13" /></button><span>Page {{ page }} / {{ pages }}</span><button type="button" :disabled="page >= pages" class="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line disabled:opacity-40 dark:border-[#304239]" @click="changePage(page + 1)"><ChevronRight :size="13" /></button></div></footer>
      </template>
    </div>

    <Transition name="fade">
      <div v-if="detail || detailLoading" class="fixed inset-0 z-[70] flex justify-end bg-[#101a15]/35 backdrop-blur-[1px]" @click.self="detail = null">
        <aside class="h-full w-full max-w-xl overflow-y-auto border-l border-line bg-white shadow-soft dark:border-[#293b32] dark:bg-[#0d1612]" aria-label="Incident detail">
          <header class="sticky top-0 z-10 flex h-[68px] items-center justify-between border-b border-line bg-white/95 px-5 backdrop-blur-xl dark:border-[#293b32] dark:bg-[#0d1612]/95"><div><p class="text-[9px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#7ec9ad]">Incident detail</p><p class="mt-0.5 text-sm font-semibold">Investigation evidence</p></div><button type="button" class="inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted hover:bg-canvas dark:hover:bg-[#17241e]" aria-label="Close details" @click="detail = null"><X :size="18" /></button></header>
          <div v-if="detailLoading" class="flex h-64 items-center justify-center"><LoaderCircle :size="22" class="animate-spin text-brand-600" /></div>
          <div v-else-if="detail" class="space-y-4 p-5">
            <section><div class="flex flex-wrap items-center gap-2"><span class="rounded-full px-2 py-1 text-[8px] font-bold uppercase" :class="severityClass(detail.severity)">{{ detail.severity }}</span><span class="text-[9px] font-semibold capitalize" :class="statusClass(detail.status)">{{ prettify(detail.status) }}</span><span v-if="detail.detection_state === 'quiet'" class="rounded-full bg-canvas px-2 py-1 text-[8px] font-semibold text-muted dark:bg-[#18251f]">No longer observed</span></div><h3 class="mt-3 text-lg font-semibold tracking-tight">{{ detail.title }}</h3><p class="mt-2 text-xs leading-5 text-muted dark:text-[#91a49a]">{{ detail.description }}</p></section>
            <section class="grid grid-cols-2 gap-2 rounded-xl bg-canvas p-3 text-[10px] dark:bg-[#14201b]"><p><span class="text-muted">Source IP</span><br><span class="font-mono font-semibold">{{ detail.source_ip || '—' }}</span></p><p><span class="text-muted">Target</span><br><span class="font-semibold">{{ detail.target_service || detail.destination_port || 'Host' }}</span></p><p><span class="text-muted">First detected</span><br>{{ formatDate(detail.first_detected) }}</p><p><span class="text-muted">Last observed</span><br>{{ formatDate(detail.last_detected) }}</p><p><span class="text-muted">Occurrences</span><br>{{ detail.occurrences }}</p><p><span class="text-muted">Rule</span><br><span class="font-mono">{{ detail.rule_id }}</span></p></section>
            <section><h4 class="text-xs font-semibold">Recommended action</h4><p class="mt-2 rounded-xl border border-brand-100 bg-brand-50 p-3 text-[10px] leading-5 text-[#275a46] dark:border-brand-600/20 dark:bg-brand-600/10 dark:text-[#b9dfd0]">{{ detail.recommended_action }}</p></section>
            <section><h4 class="text-xs font-semibold">Supporting evidence</h4><div v-if="detail.evidence.length" class="mt-2 space-y-2"><pre v-for="(evidence, index) in detail.evidence" :key="index" class="overflow-x-auto rounded-xl bg-[#0d1117] p-3 text-[9px] leading-4 text-[#c9d1d9]">{{ JSON.stringify(evidence, null, 2) }}</pre></div><p v-else class="mt-2 text-[10px] text-muted">No evidence records are available.</p></section>
            <section><h4 class="text-xs font-semibold">Administrative status</h4><div class="mt-2 flex gap-2"><select v-model="nextStatus" class="h-9 min-w-0 flex-1 rounded-lg border border-line bg-white px-3 text-[10px] dark:border-[#304239] dark:bg-[#14201b]"><option value="new">New</option><option value="investigating">Investigating</option><option value="resolved">Resolved</option><option value="false_positive">False positive</option></select><button type="button" :disabled="savingStatus || nextStatus === detail.status" class="inline-flex h-9 items-center justify-center rounded-lg bg-brand-700 px-4 text-[10px] font-semibold text-white disabled:opacity-50" @click="saveStatus"><LoaderCircle v-if="savingStatus" :size="13" class="animate-spin" /><span v-else>Update</span></button></div></section>
            <section><h4 class="text-xs font-semibold">Audit history</h4><div v-if="detail.audits.length" class="mt-2 divide-y divide-line overflow-hidden rounded-xl border border-line dark:divide-[#293b32] dark:border-[#304239]"><div v-for="audit in detail.audits" :key="audit.id" class="p-3 text-[9px]"><p class="font-semibold capitalize">{{ prettify(audit.action) }}</p><p class="mt-1 text-muted dark:text-[#81958a]">{{ formatDate(audit.created_at) }} · user #{{ audit.performed_by || 'deleted' }}</p><p class="mt-1 font-mono text-[8px] text-muted">{{ audit.previous_value?.status || '—' }} → {{ audit.new_value?.status || '—' }}</p></div></div><p v-else class="mt-2 text-[10px] text-muted">No administrative changes yet.</p></section>
          </div>
        </aside>
      </div>
    </Transition>
  </div>
</template>
