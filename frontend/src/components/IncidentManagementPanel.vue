<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  AlertCircle,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Circle,
  Clipboard,
  Eye,
  LoaderCircle,
  Search,
  ShieldAlert,
  ShieldCheck,
  X,
} from '@lucide/vue'
import { getSecurityIncident, getSecurityIncidents, updateSecurityIncident } from '../services/api'
import { incidentActivity, statusSurface, statusText } from '../utils/monitoringStatus'
import { incidentResponsePlaybook } from '../utils/securityPlaybooks'
import { confirmAction } from '../utils/sweetAlert'

const props = defineProps({
  refreshKey: { type: Number, default: 0 },
  health: { type: Object, default: null },
  overview: { type: Object, default: null },
})

const emit = defineEmits(['incident-updated'])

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
const copied = ref('')
let copiedTimer = null

const CLOSED_STATUSES = new Set(['resolved', 'false_positive'])

const playbook = computed(() => incidentResponsePlaybook(detail.value))
const workflow = computed(() => {
  const incident = detail.value
  if (!incident) return []
  const closed = CLOSED_STATUSES.has(incident.status)
  return [
    { label: 'Terdeteksi', done: true, current: incident.status === 'new' },
    {
      label: 'Investigasi',
      done: incident.status !== 'new',
      current: incident.status === 'investigating' && incident.detection_state === 'active',
    },
    {
      label: 'Aktivitas mereda',
      done: incident.detection_state === 'quiet',
      current: incident.status === 'investigating' && incident.detection_state === 'quiet',
    },
    { label: 'Ditutup', done: closed, current: closed },
  ]
})

const timeline = computed(() => {
  const incident = detail.value
  if (!incident) return []
  const entries = [
    {
      id: 'detected',
      title: 'Insiden terdeteksi',
      detail: `${incident.occurrences} kejadian tercatat oleh ${incident.collector_id}.`,
      createdAt: incident.first_detected,
    },
  ]
  if (incident.last_detected !== incident.first_detected) {
    entries.push({
      id: 'last-observed',
      title: incident.detection_state === 'quiet' ? 'Aktivitas terakhir diamati' : 'Deteksi diperbarui',
      detail: `Jumlah kejadian terakhir: ${incident.occurrences}.`,
      createdAt: incident.last_detected,
    })
  }
  for (const audit of incident.audits || []) {
    const changedStatus = audit.new_value?.status
    entries.push({
      id: `audit-${audit.id}`,
      title: changedStatus ? `Status menjadi ${statusLabel(changedStatus)}` : prettify(audit.action),
      detail: `Dilakukan oleh user #${audit.performed_by || 'deleted'}.`,
      createdAt: audit.created_at,
    })
  }
  return entries.sort((left, right) => (parseDate(right.createdAt)?.getTime() || 0) - (parseDate(left.createdAt)?.getTime() || 0))
})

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

async function openDetail(incidentOrId) {
  const incidentId = Number(
    typeof incidentOrId === 'object' ? incidentOrId?.id : incidentOrId,
  )
  if (!Number.isInteger(incidentId) || incidentId < 1) return
  detailLoading.value = true
  detail.value = null
  error.value = ''
  try {
    detail.value = await getSecurityIncident(incidentId)
    nextStatus.value = detail.value.status
  } catch (requestError) {
    error.value = requestError.message
  } finally {
    detailLoading.value = false
  }
}

async function refreshOpenDetail() {
  const incidentId = detail.value?.id
  if (!incidentId || savingStatus.value) return
  try {
    const updated = await getSecurityIncident(incidentId)
    detail.value = updated
    nextStatus.value = updated.status
  } catch {
    // Keep the currently displayed evidence during a transient refresh failure.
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
    emit('incident-updated', detail.value)
  } catch (requestError) {
    error.value = requestError.message
  } finally {
    savingStatus.value = false
  }
}

async function setIncidentStatus(value) {
  if (!detail.value || savingStatus.value || value === detail.value.status) return
  if (value === 'resolved' && detail.value.detection_state === 'active') {
    error.value = 'Insiden masih aktif terdeteksi. Selesaikan containment dan tunggu collector melaporkan kondisi tenang sebelum menutup insiden.'
    return
  }
  if (value === 'false_positive') {
    const confirmed = await confirmAction({
      title: 'Tandai sebagai false positive?',
      text: 'Insiden akan dikeluarkan dari daftar aktif tanpa menjalankan containment. Pastikan evidence sudah diverifikasi.',
      confirmText: 'Ya, false positive',
    })
    if (!confirmed) return
  }
  if (value === 'resolved') {
    const confirmed = await confirmAction({
      title: 'Tutup insiden?',
      text: 'Pastikan containment, pemulihan, dan pemantauan ulang sudah dilakukan. Tindakan ini hanya mengubah workflow dan tidak menghentikan serangan secara otomatis.',
      confirmText: 'Tandai selesai',
    })
    if (!confirmed) return
  }
  nextStatus.value = value
  await saveStatus()
}

async function copyText(value, key) {
  if (!value) return
  try {
    await navigator.clipboard.writeText(value)
  } catch {
    const textarea = document.createElement('textarea')
    textarea.value = value
    textarea.setAttribute('readonly', '')
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    document.body.appendChild(textarea)
    textarea.select()
    document.execCommand('copy')
    textarea.remove()
  }
  copied.value = key
  window.clearTimeout(copiedTimer)
  copiedTimer = window.setTimeout(() => {
    copied.value = ''
  }, 1800)
}

function incidentSummary(incident) {
  if (!incident) return ''
  return [
    `${incident.title} (${incident.severity.toUpperCase()})`,
    `Incident: ${incident.incident_uid}`,
    `Status: ${statusLabel(incident.status)}`,
    `Source: ${incident.source_ip || 'Local host'}`,
    `Target: ${incident.target_service || incident.destination_port || defaultTarget(incident)}`,
    `First detected: ${formatDate(incident.first_detected)}`,
    `Last observed: ${formatDate(incident.last_detected)}`,
    `Occurrences: ${incident.occurrences}`,
    `Recommendation: ${incident.recommended_action}`,
  ].join('\n')
}

function defaultTarget(incident) {
  return String(incident?.incident_type || '').startsWith('mikrotik_')
    ? 'MikroTik router'
    : 'VPS host'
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
    : 'Tidak diketahui'
}

function detection(incident) {
  const collector = props.health?.collectors?.find((item) => item.collector_id === incident.collector_id)
  const priority = props.overview?.priority_incident
  const containment = priority?.id === incident.id && priority.last_detected === incident.last_detected
    ? props.overview?.priority_containment?.status
    : undefined
  return incidentActivity(incident, collector, containment)
}

const detailDetection = computed(() => detail.value ? detection(detail.value) : null)

function statusLabel(value) {
  return {
    new: 'Baru',
    investigating: 'Investigasi',
    resolved: 'Selesai',
    false_positive: 'False positive',
  }[value] || prettify(value)
}

function prettify(value) {
  return String(value || '').replaceAll('_', ' ')
}

watch(() => props.refreshKey, () => {
  load({ quiet: true })
  refreshOpenDetail()
})
onMounted(load)
onBeforeUnmount(() => window.clearTimeout(copiedTimer))

defineExpose({ openIncident: openDetail })
</script>

<template>
  <div>
    <form class="monitoring-card grid gap-2 p-3 sm:grid-cols-2 lg:grid-cols-4" @submit.prevent="applyFilters">
      <label class="relative lg:col-span-2">
        <span class="sr-only">Cari insiden</span>
        <Search :size="14" class="monitoring-muted pointer-events-none absolute left-3 top-1/2 -translate-y-1/2" />
        <input v-model="search" type="search" maxlength="120" placeholder="Cari insiden, IP, atau deskripsi" class="monitoring-control h-9 w-full rounded-lg pl-9 pr-3 text-[10px]" />
      </label>
      <select v-model="severity" aria-label="Severity" class="monitoring-control h-9 rounded-lg px-3 text-[10px]">
        <option value="">Semua severity</option><option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option><option value="info">Info</option>
      </select>
      <select v-model="status" aria-label="Status penanganan" class="monitoring-control h-9 rounded-lg px-3 text-[10px]">
        <option value="">Semua status</option><option value="new">Baru</option><option value="investigating">Investigasi</option><option value="resolved">Selesai</option><option value="false_positive">False positive</option>
      </select>
      <input v-model="category" maxlength="64" placeholder="Kategori (opsional)" class="monitoring-control h-9 rounded-lg px-3 text-[10px]" />
      <label class="monitoring-control flex min-h-9 items-center gap-2 rounded-lg px-3 text-[9px]"><span>Dari</span><input v-model="startDate" type="date" class="min-w-0 flex-1 bg-transparent text-[10px]" /></label>
      <label class="monitoring-control flex min-h-9 items-center gap-2 rounded-lg px-3 text-[9px]"><span>Sampai</span><input v-model="endDate" type="date" class="min-w-0 flex-1 bg-transparent text-[10px]" /></label>
      <button type="submit" class="monitoring-primary inline-flex h-9 items-center justify-center gap-1.5 rounded-lg px-4 text-[10px] font-semibold"><Search :size="13" /> Terapkan</button>
    </form>

    <div v-if="error && !detail" class="mt-4 flex items-start gap-2 rounded-xl border px-3 py-2.5 text-xs" :class="statusSurface.warning" role="alert"><AlertCircle :size="15" class="mt-0.5 shrink-0" />{{ error }}</div>

    <section class="monitoring-card mt-4 overflow-hidden" aria-label="Daftar insiden">
      <div v-if="loading" class="flex min-h-48 items-center justify-center"><LoaderCircle :size="20" class="monitoring-muted animate-spin" /></div>
      <template v-else>
        <div class="grid gap-3 p-3 lg:hidden">
          <article v-for="incident in items" :key="incident.id" class="rounded-xl border border-slate-200 p-3 dark:border-slate-800">
            <div class="flex items-start justify-between gap-3"><div class="min-w-0"><p class="truncate text-xs font-semibold">{{ incident.title }}</p><p class="monitoring-muted mt-1 truncate font-mono text-[9px]">{{ incident.incident_uid }}</p></div><span class="rounded-full px-2 py-1 text-[8px] font-bold uppercase" :class="statusSurface.neutral">{{ incident.severity }}</span></div>
            <div class="mt-3 grid grid-cols-2 gap-2 text-[9px]"><p><span class="monitoring-muted">Sumber</span><br>{{ incident.source_ip || incident.target_service || 'Lokal' }}</p><p><span class="monitoring-muted">Kejadian</span><br>{{ incident.occurrences }}</p><p><span class="monitoring-muted">Terdeteksi</span><br>{{ formatDate(incident.first_detected) }}</p><p><span class="monitoring-muted">Status</span><br><span class="font-semibold">{{ statusLabel(incident.status) }}</span><br><span :class="statusText[detection(incident).tone]">{{ detection(incident).label }}</span></p></div>
            <button type="button" class="monitoring-control mt-3 inline-flex h-8 w-full items-center justify-center gap-1.5 rounded-lg text-[9px] font-semibold hover:bg-slate-100 dark:hover:bg-slate-800" @click="openDetail(incident)"><Eye :size="12" /> Lihat detail</button>
          </article>
          <p v-if="!items.length" class="monitoring-muted p-6 text-center text-xs">Tidak ada insiden yang sesuai dengan filter.</p>
        </div>

        <div class="hidden overflow-x-auto lg:block">
          <table class="w-full min-w-[960px] border-collapse text-left">
            <thead><tr class="monitoring-muted border-b border-slate-200 bg-slate-50 text-[9px] font-semibold uppercase tracking-[0.11em] dark:border-slate-800 dark:bg-slate-800"><th class="px-4 py-3">ID insiden</th><th class="px-4 py-3">Insiden</th><th class="px-4 py-3">IP sumber</th><th class="px-4 py-3">Severity</th><th class="px-4 py-3">Pertama terdeteksi</th><th class="px-4 py-3 text-center">Kejadian</th><th class="px-4 py-3">Status</th><th class="px-4 py-3 text-right">Aksi</th></tr></thead>
            <tbody>
              <tr v-for="incident in items" :key="incident.id" class="border-b border-slate-200 last:border-b-0 dark:border-slate-800">
                <td class="max-w-40 px-4 py-3"><p class="monitoring-muted truncate font-mono text-[9px]" :title="incident.incident_uid">{{ incident.incident_uid }}</p></td>
                <td class="max-w-64 px-4 py-3"><p class="truncate text-[10px] font-semibold" :title="incident.title">{{ incident.title }}</p><p class="monitoring-muted mt-0.5 text-[9px] capitalize">{{ prettify(incident.incident_type) }}</p></td>
                <td class="px-4 py-3 font-mono text-[9px]">{{ incident.source_ip || '—' }}</td>
                <td class="px-4 py-3"><span class="rounded-full px-2 py-1 text-[8px] font-bold uppercase" :class="statusSurface.neutral">{{ incident.severity }}</span></td>
                <td class="monitoring-muted px-4 py-3 text-[9px]">{{ formatDate(incident.first_detected) }}</td>
                <td class="px-4 py-3 text-center text-[10px] font-semibold">{{ incident.occurrences }}</td>
                <td class="px-4 py-3 text-[9px]"><p class="font-semibold">{{ statusLabel(incident.status) }}</p><p :class="statusText[detection(incident).tone]">{{ detection(incident).label }}</p></td>
                <td class="px-4 py-3 text-right"><button type="button" class="monitoring-control inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[9px] font-semibold hover:bg-slate-100 dark:hover:bg-slate-800" @click="openDetail(incident)"><Eye :size="12" /> Detail</button></td>
              </tr>
              <tr v-if="!items.length"><td colspan="8" class="monitoring-muted px-4 py-14 text-center text-xs">Tidak ada insiden yang sesuai dengan filter.</td></tr>
            </tbody>
          </table>
        </div>

        <footer class="monitoring-muted flex items-center justify-between border-t border-slate-200 px-4 py-3 text-[9px] dark:border-slate-800"><span>{{ total }} insiden</span><div class="flex items-center gap-2"><button type="button" :disabled="page <= 1" class="monitoring-control inline-flex h-8 w-8 items-center justify-center rounded-lg disabled:opacity-40" aria-label="Halaman sebelumnya" @click="changePage(page - 1)"><ChevronLeft :size="13" /></button><span>Halaman {{ page }} / {{ pages }}</span><button type="button" :disabled="page >= pages" class="monitoring-control inline-flex h-8 w-8 items-center justify-center rounded-lg disabled:opacity-40" aria-label="Halaman berikutnya" @click="changePage(page + 1)"><ChevronRight :size="13" /></button></div></footer>
      </template>
    </section>

    <Transition name="fade">
      <div
        v-if="detail || detailLoading"
        class="fixed inset-0 z-[70] flex justify-end bg-slate-950/40 backdrop-blur-[1px]"
        @click.self="detail = null"
      >
        <aside
          class="h-full w-full max-w-2xl overflow-y-auto border-l border-slate-200 bg-white text-slate-900 shadow-soft dark:border-slate-800 dark:bg-slate-900 dark:text-slate-100"
          aria-label="Incident response"
        >
          <header class="monitoring-header z-10 justify-between">
            <div>
              <p class="monitoring-muted text-[9px] font-semibold uppercase tracking-[0.14em]">Incident response</p>
              <p class="mt-0.5 text-sm font-semibold">Investigasi dan penanganan</p>
            </div>
            <button type="button" class="monitoring-muted inline-flex h-9 w-9 items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800" aria-label="Tutup detail" @click="detail = null">
              <X :size="18" />
            </button>
          </header>

          <div v-if="detailLoading" class="flex h-64 items-center justify-center">
            <LoaderCircle :size="22" class="monitoring-muted animate-spin" />
          </div>

          <div v-else-if="detail" class="space-y-5 p-5 sm:p-6">
            <section>
              <div class="flex flex-wrap items-center gap-2">
                <span class="rounded-full px-2 py-1 text-[8px] font-bold uppercase" :class="statusSurface.neutral">Severity: {{ detail.severity }}</span>
                <span class="text-[9px] font-semibold">{{ statusLabel(detail.status) }}</span>
                <span class="inline-flex items-center gap-1 rounded-full border px-2 py-1 text-[8px] font-semibold" :class="statusSurface[detailDetection.tone]">
                  <ShieldAlert v-if="detailDetection.tone === 'alert'" :size="10" /> {{ detailDetection.label }}
                </span>
              </div>
              <h3 class="mt-3 text-xl font-semibold tracking-[-0.025em]">{{ detail.title }}</h3>
              <p class="monitoring-muted mt-2 text-xs leading-5">{{ detail.description }}</p>
              <p class="monitoring-muted mt-2 font-mono text-[9px]">{{ detail.incident_uid }}</p>
            </section>

            <div v-if="error" class="flex items-start gap-2 rounded-xl border px-3 py-2.5 text-[10px] leading-5" :class="statusSurface.warning" role="alert">
              <AlertCircle :size="14" class="mt-0.5 shrink-0" />
              <span class="min-w-0 flex-1">{{ error }}</span>
              <button type="button" class="font-semibold underline" @click="error = ''">Tutup</button>
            </div>

            <section aria-label="Incident workflow">
              <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
                <div
                  v-for="step in workflow"
                  :key="step.label"
                  class="rounded-xl border p-3"
                  :class="statusSurface[step.done ? 'normal' : step.current ? 'warning' : 'neutral']"
                >
                  <component :is="step.done ? CheckCircle2 : Circle" :size="14" />
                  <p class="mt-2 text-[9px] font-semibold">{{ step.label }}</p>
                  <p v-if="step.current" class="mt-1 text-[8px] font-semibold">Tahap saat ini</p>
                </div>
              </div>
            </section>

            <section class="grid grid-cols-2 gap-2 rounded-xl bg-slate-50 p-3 text-[10px] dark:bg-slate-800 sm:grid-cols-3">
              <p><span class="monitoring-muted">Source IP</span><br><span class="font-mono font-semibold">{{ detail.source_ip || '—' }}</span></p>
              <p><span class="monitoring-muted">Target</span><br><span class="font-semibold">{{ detail.target_service || (detail.destination_port ? `Port ${detail.destination_port}` : defaultTarget(detail)) }}</span></p>
              <p><span class="monitoring-muted">Occurrences</span><br><span class="font-semibold">{{ detail.occurrences }}</span></p>
              <p><span class="monitoring-muted">First detected</span><br>{{ formatDate(detail.first_detected) }}</p>
              <p><span class="monitoring-muted">Last observed</span><br>{{ formatDate(detail.last_detected) }}</p>
              <p><span class="monitoring-muted">Rule</span><br><span class="font-mono">{{ detail.rule_id || '—' }}</span></p>
            </section>

            <section class="rounded-[16px] border p-4" :class="statusSurface.neutral">
              <div class="flex items-start gap-3">
                <ShieldCheck :size="18" class="mt-0.5 shrink-0" />
                <div>
                  <h4 class="text-xs font-semibold">Dashboard tidak melakukan containment otomatis</h4>
                  <p class="mt-1 text-[10px] leading-5">Gunakan evidence dan playbook di bawah untuk mengambil tindakan melalui prosedur infrastruktur resmi. Jangan menghapus log atau menyerang balik sumber.</p>
                </div>
              </div>
            </section>

            <section>
              <div class="flex items-center justify-between gap-3">
                <div>
                  <p class="monitoring-muted text-[9px] font-semibold uppercase tracking-[0.13em]">Response playbook</p>
                  <h4 class="mt-1 text-sm font-semibold">Langkah yang disarankan</h4>
                </div>
                <span class="monitoring-muted text-[9px]">Manual dan terverifikasi</span>
              </div>
              <ol class="mt-3 space-y-2">
                <li v-for="(step, index) in playbook" :key="step.title" class="flex gap-3 rounded-xl border border-slate-200 p-3 dark:border-slate-800">
                  <span class="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-[9px] font-bold dark:bg-slate-800">{{ index + 1 }}</span>
                  <div>
                    <p class="text-[10px] font-semibold">{{ step.title }}</p>
                    <p class="monitoring-muted mt-1 text-[9px] leading-4">{{ step.detail }}</p>
                  </div>
                </li>
              </ol>
            </section>

            <section class="rounded-[18px] border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-950">
              <div class="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h4 class="text-xs font-semibold">Tindakan workflow</h4>
                  <p class="monitoring-muted mt-1 text-[9px]">Perubahan status dicatat dalam audit history.</p>
                </div>
                <div class="flex flex-wrap gap-2">
                  <button v-if="detail.source_ip" type="button" class="monitoring-control inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[9px] font-semibold" @click="copyText(detail.source_ip, 'ip')">
                    <Check v-if="copied === 'ip'" :size="12" /><Clipboard v-else :size="12" />{{ copied === 'ip' ? 'IP disalin' : 'Salin IP' }}
                  </button>
                  <button type="button" class="monitoring-control inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[9px] font-semibold" @click="copyText(incidentSummary(detail), 'summary')">
                    <Check v-if="copied === 'summary'" :size="12" /><Clipboard v-else :size="12" />{{ copied === 'summary' ? 'Ringkasan disalin' : 'Salin ringkasan' }}
                  </button>
                </div>
              </div>

              <div class="mt-4 grid gap-2 sm:grid-cols-2">
                <button
                  v-if="detail.status === 'new'"
                  type="button"
                  :disabled="savingStatus"
                  class="monitoring-primary inline-flex h-10 items-center justify-center gap-2 rounded-xl px-4 text-[10px] font-semibold"
                  @click="setIncidentStatus('investigating')"
                >
                  <LoaderCircle v-if="savingStatus" :size="13" class="animate-spin" /><Eye v-else :size="13" /> Mulai investigasi
                </button>
                <button
                  v-else-if="detail.status === 'investigating'"
                  type="button"
                  :disabled="savingStatus || detail.detection_state === 'active'"
                  class="monitoring-primary inline-flex h-10 items-center justify-center gap-2 rounded-xl px-4 text-[10px] font-semibold disabled:cursor-not-allowed"
                  @click="setIncidentStatus('resolved')"
                >
                  <LoaderCircle v-if="savingStatus" :size="13" class="animate-spin" />
                  <ShieldAlert v-else-if="detail.detection_state === 'active'" :size="13" />
                  <ShieldCheck v-else :size="13" />
                  {{ detail.detection_state === 'active' ? 'Deteksi masih aktif' : 'Tandai selesai' }}
                </button>
                <button
                  v-else
                  type="button"
                  :disabled="savingStatus"
                  class="monitoring-control inline-flex h-10 items-center justify-center gap-2 rounded-xl px-4 text-[10px] font-semibold disabled:opacity-50"
                  @click="setIncidentStatus('investigating')"
                >
                  <LoaderCircle v-if="savingStatus" :size="13" class="animate-spin" /><Eye v-else :size="13" /> Buka kembali investigasi
                </button>

                <div class="flex gap-2">
                  <select v-model="nextStatus" class="monitoring-control h-10 min-w-0 flex-1 rounded-xl px-3 text-[10px]" aria-label="Ubah status penanganan">
                    <option value="new">Baru</option>
                    <option value="investigating">Investigasi</option>
                    <option value="resolved" :disabled="detail.detection_state === 'active'">Selesai</option>
                    <option value="false_positive">False positive</option>
                  </select>
                  <button type="button" :disabled="savingStatus || nextStatus === detail.status" class="monitoring-primary inline-flex h-10 items-center justify-center rounded-xl px-4 text-[10px] font-semibold" @click="setIncidentStatus(nextStatus)">Update</button>
                </div>
              </div>
            </section>

            <section>
              <h4 class="text-xs font-semibold">Rekomendasi detector</h4>
              <p class="mt-2 rounded-xl border p-3 text-[10px] leading-5" :class="statusSurface.neutral">{{ detail.recommended_action }}</p>
            </section>

            <section>
              <h4 class="text-xs font-semibold">Supporting evidence</h4>
              <div v-if="detail.evidence.length" class="mt-2 space-y-2">
                <pre v-for="(evidence, index) in detail.evidence" :key="index" class="overflow-x-auto rounded-xl bg-[#0d1117] p-3 text-[9px] leading-4 text-[#c9d1d9]">{{ JSON.stringify(evidence, null, 2) }}</pre>
              </div>
              <p v-else class="monitoring-muted mt-2 text-[10px]">Belum ada evidence record yang tersedia.</p>
            </section>

            <section>
              <h4 class="text-xs font-semibold">Timeline dan audit</h4>
              <div class="mt-3 space-y-0">
                <div v-for="(entry, index) in timeline" :key="entry.id" class="relative flex gap-3 pb-4 last:pb-0">
                  <span v-if="index < timeline.length - 1" class="absolute left-[7px] top-4 h-[calc(100%-0.25rem)] w-px bg-slate-200 dark:bg-slate-700" />
                  <span class="relative mt-1.5 h-3.5 w-3.5 shrink-0 rounded-full border-2 border-white bg-slate-500 ring-1 ring-slate-200 dark:border-slate-900 dark:ring-slate-700" />
                  <div class="min-w-0 flex-1">
                    <div class="flex flex-wrap items-baseline justify-between gap-2">
                      <p class="text-[10px] font-semibold">{{ entry.title }}</p>
                      <time class="monitoring-muted text-[8px]">{{ formatDate(entry.createdAt) }}</time>
                    </div>
                    <p class="monitoring-muted mt-1 text-[9px] leading-4">{{ entry.detail }}</p>
                  </div>
                </div>
              </div>
            </section>
          </div>
        </aside>
      </div>
    </Transition>
  </div>
</template>
