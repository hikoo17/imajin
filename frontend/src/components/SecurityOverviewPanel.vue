<script setup>
import { computed, ref, watch } from 'vue'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  CircleDot,
  Clock3,
  HelpCircle,
  LoaderCircle,
  Radio,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from '@lucide/vue'
import { generateSecurityIncidentGuidance } from '../services/api'
import { collectorStatus, incidentActivity, securityPosture, statusDot, statusSurface, statusText } from '../utils/monitoringStatus'
import ThreatActivityChart from './ThreatActivityChart.vue'

const props = defineProps({
  overview: { type: Object, default: null },
  health: { type: Object, default: null },
  loading: Boolean,
  socketState: { type: String, default: 'disconnected' },
})

const emit = defineEmits(['quick-action'])

const statusMeta = computed(() => securityPosture(props.overview, props.health, props.loading))
const statusIcon = computed(() => ({
  normal: ShieldCheck, warning: AlertTriangle, alert: ShieldAlert, neutral: HelpCircle,
}[statusMeta.value.tone]))

const dataUnconfirmed = computed(() => statusMeta.value.tone === 'neutral')
const summaryMetrics = computed(() => [
  {
    label: 'Belum Ditangani',
    value: props.overview?.uncontained_incidents ?? '—',
    tone: Number(props.overview?.uncontained_incidents) > 0 ? 'warning' : 'neutral',
  },
  {
    label: 'Terkendali',
    value: props.overview?.contained_incidents ?? '—',
    tone: Number(props.overview?.contained_incidents) > 0 ? 'normal' : 'neutral',
  },
  {
    label: 'Insiden Kritis',
    value: props.overview?.critical_threats ?? '—',
    tone: Number(props.overview?.critical_threats) > 0 ? statusMeta.value.tone : 'neutral',
  },
].map((metric) => dataUnconfirmed.value ? { ...metric, tone: 'neutral' } : metric))

const collectors = computed(() => props.health?.collectors || [])
const primaryCollector = computed(() => (
  collectors.value.find((collector) => collector.online) || collectors.value[0] || null
))
const secondaryCollectors = computed(() => collectors.value.filter(
  (collector) => collector.collector_id !== primaryCollector.value?.collector_id,
))
const primaryCollectorStatus = computed(() => primaryCollector.value && collectorStatus(primaryCollector.value))
const collectorLastActivity = computed(() => (
  primaryCollector.value?.last_event_at || primaryCollector.value?.last_heartbeat_at
))

const priorityIncident = computed(() => props.overview?.priority_incident || null)
const priorityIsMikrotik = computed(() => (
  String(priorityIncident.value?.incident_type || '').startsWith('mikrotik_')
  || String(priorityIncident.value?.collector_id || '').toLowerCase().includes('mikrotik')
))
const priorityTarget = computed(() => {
  const incident = priorityIncident.value
  if (!incident) return 'Infrastructure'
  return incident.target_service || (incident.destination_port
    ? `Port ${incident.destination_port}`
    : priorityIsMikrotik.value ? 'MikroTik router' : 'VPS host')
})
const priorityTypeLabel = computed(() => formatIncidentType(priorityIncident.value?.incident_type))
const priorityContainment = computed(() => props.overview?.priority_containment || {
  status: 'unknown',
  method: null,
  observed_at: null,
  summary: 'Belum ada bukti containment otomatis.',
})
const priorityActivity = computed(() => {
  const incident = priorityIncident.value
  if (!incident || dataUnconfirmed.value) return { label: 'Terakhir Tercatat', tone: 'neutral' }
  const collector = collectors.value.find((item) => item.collector_id === incident.collector_id)
  return incidentActivity(incident, collector, priorityContainment.value.status)
})
const incidentHandled = computed(() => priorityActivity.value.tone === 'normal')
const additionalRelatedIncidents = computed(() => Math.max(
  0,
  Number(
    incidentHandled.value
      ? props.overview?.contained_incidents
      : props.overview?.uncontained_incidents,
  ) - 1,
))
const containmentMethodLabel = computed(() => ({
  fail2ban: 'Fail2ban',
  firewall: 'Firewall UFW',
  mikrotik_firewall: 'Firewall MikroTik',
}[priorityContainment.value.method] || 'Sistem keamanan'))

const quickActions = computed(() => [
  {
    id: 'incidents',
    label: 'Lihat Semua Insiden',
    description: 'Tinjau evidence dan status seluruh insiden.',
    icon: ShieldAlert,
  },
  {
    id: 'firewall',
    label: priorityIsMikrotik.value ? 'Cek IP di MikroTik' : 'Cek IP di Firewall',
    description: priorityIncident.value?.source_ip
      ? `Telusuri ${priorityIncident.value.source_ip} pada log ${priorityIsMikrotik.value ? 'RouterOS' : 'UFW'}.`
      : `Telusuri alamat sumber pada log ${priorityIsMikrotik.value ? 'RouterOS' : 'UFW'}.`,
    icon: Search,
  },
  {
    id: 'block-history',
    label: priorityIsMikrotik.value ? 'Riwayat Drop Router' : 'Riwayat Blokir',
    description: priorityIsMikrotik.value
      ? 'Tinjau koneksi yang ditolak firewall MikroTik.'
      : 'Tinjau event blokir yang dilaporkan Fail2ban.',
    icon: Clock3,
  },
])

const guidance = ref(null)
const guidanceLoading = ref(false)
const guidanceError = ref('')
let guidanceRequest = 0

const guidanceSignature = computed(() => {
  const incident = priorityIncident.value
  if (!incident || !['alert', 'warning'].includes(priorityActivity.value.tone)) return ''
  return String(incident.id)
})

async function loadGuidance() {
  const incident = priorityIncident.value
  if (!guidanceSignature.value || guidanceLoading.value) return
  const requestId = ++guidanceRequest
  guidanceLoading.value = true
  guidanceError.value = ''
  try {
    const response = await generateSecurityIncidentGuidance(incident.id)
    if (requestId === guidanceRequest && priorityIncident.value?.id === incident.id) {
      guidance.value = response
    }
  } catch (error) {
    if (requestId === guidanceRequest) {
      guidanceError.value = error.message || 'Panduan Hermes belum tersedia.'
    }
  } finally {
    if (requestId === guidanceRequest) guidanceLoading.value = false
  }
}

watch(
  guidanceSignature,
  (signature) => {
    guidanceRequest += 1
    guidance.value = null
    guidanceError.value = ''
    guidanceLoading.value = false
    if (signature) loadGuidance()
  },
  { immediate: true },
)

function parseDate(value) {
  if (!value) return null
  const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? null : date
}

function formatTime(value) {
  const date = parseDate(value)
  if (!date) return 'Belum ada aktivitas'
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('id-ID', {
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23',
    }).formatToParts(date).map((part) => [part.type, part.value]),
  )
  return `${parts.day} ${String(parts.month || '').replace('.', '')}, ${parts.hour}:${parts.minute}:${parts.second}`
}

function formatSource(value) {
  return String(value || '').replaceAll('-', ' ')
}

function formatIncidentType(value) {
  const type = String(value || '').toLowerCase()
  const labels = {
    ssh_brute_force: 'SSH Brute Force',
    ssh_bruteforce: 'SSH Brute Force',
    ssh_preauth_failures: 'SSH Pre-auth Failures',
    ssh_pre_auth_failures: 'SSH Pre-auth Failures',
    suspicious_port_scan: 'Port Scan',
    port_scan: 'Port Scan',
    mikrotik_login_brute_force: 'MikroTik Login Brute Force',
    mikrotik_port_scan: 'MikroTik Port Scan',
    mikrotik_firewall_flood: 'MikroTik Firewall Flood',
    suspicious_authentication: 'Autentikasi Mencurigakan',
    sudo_auth_failure: 'Kegagalan Sudo',
    sensitive_web_path_scan: 'Pemindaian Path Web',
    firewall_configuration_change: 'Perubahan Firewall',
    abnormal_cpu_usage: 'Penggunaan CPU Abnormal',
    critical_service_failure: 'Kegagalan Layanan Kritis',
  }
  if (labels[type]) return labels[type]
  if (!type) return 'Tidak diketahui'
  return type
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

function openQuickAction(action) {
  emit('quick-action', {
    action,
    sourceIp: priorityIncident.value?.source_ip || '',
    incidentType: priorityIncident.value?.incident_type || '',
  })
}
</script>

<template>
  <div class="space-y-4 sm:space-y-5">
    <section class="grid gap-4 lg:grid-cols-2" aria-label="Security status and summary">
      <article class="monitoring-card p-4 sm:p-5">
        <div class="min-w-0">
          <p class="text-[10px] font-semibold uppercase tracking-[0.15em] text-slate-600 dark:text-slate-400">Current posture</p>
          <h3 class="mt-1 text-sm font-semibold tracking-[-0.01em] sm:text-[15px]">Security Status &amp; Telemetry Collector</h3>
        </div>
        <div class="mt-3 flex items-start gap-3 rounded-xl border px-3 py-2.5" :class="statusSurface[statusMeta.tone]" role="status">
          <component :is="statusIcon" :size="18" class="mt-0.5 shrink-0" aria-hidden="true" />
          <div>
            <p class="text-[10px] font-bold tracking-[0.08em]">{{ statusMeta.label }}</p>
            <p class="mt-0.5 text-[11px] leading-4">{{ statusMeta.description }}</p>
          </div>
        </div>

        <div class="mt-4 border-t border-slate-200 pt-4 dark:border-slate-800">
          <div v-if="primaryCollector" class="flex items-center gap-3">
            <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border" :class="statusSurface.neutral">
              <Radio :size="18" />
            </span>
            <div class="min-w-0 flex-1">
              <p class="text-[9px] font-semibold uppercase tracking-[0.13em] text-slate-600 dark:text-slate-400">Telemetry collector</p>
              <p class="mt-1 truncate font-mono text-xs font-semibold" :title="primaryCollector.collector_id">{{ primaryCollector.collector_id }}</p>
            </div>
            <span class="inline-flex shrink-0 items-center gap-1.5 text-[10px] font-semibold" :class="statusText[primaryCollectorStatus.tone]">
              <span class="h-2 w-2 rounded-full" :class="statusDot[primaryCollectorStatus.tone]" aria-hidden="true" />
              {{ primaryCollectorStatus.label }}
            </span>
          </div>
          <div v-if="secondaryCollectors.length" class="mt-3 flex flex-wrap gap-2">
            <span
              v-for="collector in secondaryCollectors"
              :key="collector.collector_id"
              class="inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 font-mono text-[8px]"
              :class="statusSurface[collectorStatus(collector).tone]"
            >
              {{ collector.collector_id }} · {{ collectorStatus(collector).label }}
            </span>
          </div>
          <div v-if="!primaryCollector" class="flex min-h-10 items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
            <LoaderCircle v-if="loading" :size="16" class="animate-spin" />
            <CircleDot v-else :size="15" />
            {{ loading ? 'Memuat collector...' : 'Data collector belum tersedia' }}
          </div>

          <div class="mt-4 grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
            <div>
              <p class="text-[9px] font-medium text-slate-600 dark:text-slate-400">Log sources</p>
              <div v-if="primaryCollector?.online && primaryCollector.sources?.length" class="mt-2 flex flex-wrap gap-1.5">
                <span
                  v-for="source in primaryCollector.sources"
                  :key="source.id"
                  class="inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 font-mono text-[8px] font-medium"
                  :class="statusSurface[source.running ? 'normal' : 'warning']"
                  :title="source.id"
                >
                  {{ formatSource(source.id) }} · {{ source.running ? 'Aktif' : 'Tidak aktif' }}
                </span>
              </div>
              <p v-else class="mt-2 text-[10px] text-slate-600 dark:text-slate-400">Tidak ada data sumber log terbaru.</p>
            </div>
            <div class="sm:text-right">
              <p class="text-[9px] font-medium text-slate-600 dark:text-slate-400">Last activity</p>
              <p class="mt-1 font-mono text-[10px] font-semibold">{{ formatTime(collectorLastActivity) }}</p>
              <p class="mt-1 inline-flex items-center gap-1 text-[8px] text-slate-600 dark:text-slate-400">
                <CircleDot :size="9" /> {{ socketState === 'connected' ? 'Live feed' : 'REST fallback' }}
              </p>
            </div>
          </div>
        </div>
      </article>

      <article class="monitoring-card p-4 sm:p-5">
        <div>
          <p class="text-[10px] font-semibold uppercase tracking-[0.15em] text-slate-600 dark:text-slate-400">Summary metrics</p>
          <h3 class="mt-1 text-sm font-semibold tracking-[-0.01em] sm:text-[15px]">Ringkasan Insiden</h3>
          <p class="mt-1 text-[11px] text-slate-600 dark:text-slate-400">{{ dataUnconfirmed ? 'Status terkini belum terkonfirmasi. Angka yang tersedia berasal dari catatan terakhir.' : 'Kondisi insiden aktif berdasarkan bukti containment.' }}</p>
        </div>

        <dl class="mt-5 grid divide-y divide-slate-200 overflow-hidden rounded-xl border border-slate-200 dark:divide-slate-800 dark:border-slate-800 sm:grid-cols-3 sm:divide-x sm:divide-y-0">
          <div v-for="metric in summaryMetrics" :key="metric.label" class="min-w-0 px-4 py-4 sm:px-3 sm:py-5">
            <div class="flex items-center gap-2">
              <span
                class="h-2 w-2 shrink-0 rounded-full"
                :class="statusDot[metric.tone]"
                aria-hidden="true"
              />
              <dt class="text-[9px] font-semibold uppercase tracking-[0.08em] text-slate-600 dark:text-slate-400">{{ metric.label }}</dt>
            </div>
            <dd class="mt-3 flex flex-wrap items-end gap-2">
              <span class="text-[30px] font-semibold leading-none tracking-[-0.045em]" :class="metric.tone !== 'neutral' ? statusText[metric.tone] : ''">{{ metric.value }}</span>
            </dd>
          </div>
        </dl>
      </article>
    </section>

    <section class="monitoring-card overflow-hidden" aria-label="Insiden prioritas">
      <template v-if="priorityIncident">
        <header class="border-b border-slate-200 px-4 py-4 dark:border-slate-800 sm:px-5">
          <div class="flex flex-wrap items-center gap-2">
            <span
              class="inline-flex h-7 items-center rounded-full border px-2.5 text-[9px] font-bold uppercase tracking-[0.08em]"
              :class="statusSurface[priorityActivity.tone]"
            >
              {{ priorityActivity.label }}
            </span>
            <span class="inline-flex h-7 items-center rounded-full border px-2.5 text-[9px] font-bold uppercase tracking-[0.08em]" :class="statusSurface.neutral">
              Severity: {{ priorityIncident.severity }}
            </span>
            <span v-if="additionalRelatedIncidents" class="text-[9px] font-medium text-slate-600 dark:text-slate-400">+{{ additionalRelatedIncidents }} insiden terkait</span>
          </div>
          <h3 class="mt-3 text-lg font-semibold leading-6 tracking-[-0.025em] sm:text-xl">{{ priorityIncident.title }}</h3>
        </header>

        <div class="p-4 sm:p-5">
          <dl class="grid gap-4 min-[440px]:grid-cols-2 lg:grid-cols-4">
            <div class="min-w-0 border-l-2 border-slate-200 pl-3 dark:border-slate-700">
              <dt class="text-[9px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">Jenis Insiden</dt>
              <dd class="mt-2 text-xs font-semibold leading-5">{{ priorityTypeLabel }}</dd>
            </div>
            <div class="min-w-0 border-l-2 border-slate-200 pl-3 dark:border-slate-700">
              <dt class="text-[9px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">IP Sumber</dt>
              <dd class="mt-1.5 truncate font-mono text-base font-semibold tracking-[-0.02em]" :title="priorityIncident.source_ip || 'Local host'">{{ priorityIncident.source_ip || 'Local host' }}</dd>
            </div>
            <div class="min-w-0 border-l-2 border-slate-200 pl-3 dark:border-slate-700">
              <dt class="text-[9px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">Target</dt>
              <dd class="mt-2 truncate text-xs font-semibold" :title="priorityTarget">{{ priorityTarget }}</dd>
              <p v-if="priorityIncident.destination_port" class="mt-1 font-mono text-[9px] text-slate-600 dark:text-slate-400">port {{ priorityIncident.destination_port }}</p>
            </div>
            <div class="min-w-0 border-l-2 border-slate-200 pl-3 dark:border-slate-700">
              <dt class="text-[9px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">Frekuensi</dt>
              <dd class="mt-2 text-xs font-semibold">{{ priorityIncident.occurrences }} kejadian</dd>
            </div>
          </dl>

          <div class="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4 dark:border-slate-800">
            <p class="inline-flex items-center gap-2 text-[10px] text-slate-600 dark:text-slate-400">
              <Clock3 :size="13" /> Last detected:
              <time class="font-mono font-semibold" :datetime="priorityIncident.last_detected">{{ formatTime(priorityIncident.last_detected) }}</time>
            </p>
          </div>

           <div v-if="priorityActivity.tone === 'neutral'" class="mt-4 rounded-xl border px-3.5 py-3 text-[10px]" :class="statusSurface.neutral">Aktivitas insiden saat ini belum bisa dipastikan dari catatan terakhir.</div>
          <div v-else-if="incidentHandled" class="mt-4 flex items-start gap-3 rounded-xl border px-3.5 py-3" :class="statusSurface.normal" role="status">
            <CheckCircle2 :size="16" class="mt-0.5 shrink-0" />
            <div>
              <p class="text-[10px] font-semibold">Containment terverifikasi melalui {{ containmentMethodLabel }}</p>
              <p class="mt-1 text-[9px] leading-4 opacity-80">{{ priorityContainment.summary }}</p>
              <p v-if="priorityContainment.observed_at" class="mt-1.5 font-mono text-[8px] opacity-70">Bukti tindakan: {{ formatTime(priorityContainment.observed_at) }}</p>
            </div>
          </div>
          <div v-else class="mt-4 flex items-start gap-3 rounded-xl border px-3.5 py-3" :class="statusSurface[priorityActivity.tone]">
            <AlertTriangle :size="16" class="mt-0.5 shrink-0" />
            <div>
              <p class="text-[10px] font-semibold">Belum ada bukti insiden telah ditangani</p>
              <p class="mt-1 text-[9px] leading-4">{{ priorityContainment.summary }} Hermes menyiapkan rekomendasi di bawah.</p>
            </div>
          </div>
        </div>
      </template>

      <div v-else-if="loading && !overview" class="flex min-h-40 items-center justify-center gap-2 px-5 text-xs text-slate-600 dark:text-slate-400">
        <LoaderCircle :size="18" class="animate-spin" /> Memuat insiden prioritas...
      </div>
      <div v-else class="flex min-h-40 items-center gap-4 px-5 py-8">
        <span class="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border" :class="statusSurface[statusMeta.tone === 'normal' ? 'normal' : 'neutral']">
          <ShieldCheck v-if="statusMeta.tone === 'normal'" :size="21" />
          <HelpCircle v-else :size="21" />
        </span>
        <div>
          <p class="text-sm font-semibold">{{ statusMeta.tone === 'normal' ? 'Tidak ada insiden aktif yang perlu ditangani' : 'Belum ada informasi insiden prioritas' }}</p>
          <p class="mt-1 text-[10px] leading-5 text-slate-600 dark:text-slate-400">Insiden prioritas akan ditampilkan saat tersedia dari collector.</p>
        </div>
      </div>
    </section>

    <section class="monitoring-card overflow-hidden" aria-labelledby="hermes-guidance-title">
      <header class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-4 dark:border-slate-800 sm:px-5">
        <div class="flex items-center gap-3">
          <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-sky-50 text-sky-700 dark:bg-sky-950/40 dark:text-sky-300"><Sparkles :size="18" /></span>
          <div>
            <p class="text-[9px] font-bold uppercase tracking-[0.16em] text-slate-600 dark:text-slate-400">Hermes</p>
            <h3 id="hermes-guidance-title" class="mt-0.5 text-sm font-semibold tracking-[0.04em]">SECURITY ADVISORY</h3>
            <p class="mt-0.5 text-[9px] text-slate-600 dark:text-slate-400">Panduan penanganan insiden</p>
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <span v-if="guidance" class="max-w-56 truncate rounded-lg bg-slate-100 px-2.5 py-1.5 font-mono text-[8px] font-semibold text-slate-700 dark:bg-slate-800 dark:text-slate-300" :title="`${guidance.provider} · ${guidance.model}`">{{ guidance.provider }} · {{ guidance.model }}</span>
          <button
            v-else-if="guidanceError"
            type="button"
            :disabled="guidanceLoading"
            class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 text-[9px] font-semibold text-slate-700 transition hover:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-sky-500/40 disabled:opacity-50 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
            @click="loadGuidance"
          >
            <RefreshCw :size="12" :class="guidanceLoading ? 'animate-spin' : ''" /> Coba lagi
          </button>
        </div>
      </header>

      <div class="p-4 sm:p-5">
        <template v-if="guidanceSignature">
          <div v-if="guidanceLoading" class="flex min-h-32 items-center justify-center gap-2 rounded-xl border px-4 text-xs" :class="statusSurface.neutral" aria-live="polite">
            <LoaderCircle :size="17" class="animate-spin" /> Hermes sedang menyusun langkah aman...
          </div>

          <div v-else-if="guidanceError" class="rounded-xl border border-amber-200 bg-amber-50 p-4 text-amber-950 dark:border-amber-900 dark:bg-amber-950/20 dark:text-amber-100" role="status">
            <p class="text-[11px] font-semibold">Panduan Hermes belum tersedia</p>
            <p class="mt-1 text-[10px] leading-5 opacity-75">{{ guidanceError }}</p>
            <div class="mt-3 border-t border-amber-200/70 pt-3 dark:border-amber-900/70">
              <p class="text-[9px] font-semibold uppercase tracking-[0.12em]">Rekomendasi detector</p>
              <p class="mt-1.5 text-[10px] leading-5">{{ priorityIncident.recommended_action }}</p>
            </div>
          </div>

          <template v-else-if="guidance">
            <div class="rounded-xl border p-4" :class="statusSurface.neutral">
              <p class="text-[9px] font-semibold uppercase tracking-[0.13em]">Analisis Hermes</p>
              <p class="mt-2 text-[11px] leading-5">{{ guidance.summary }}</p>
            </div>

            <div class="mt-4">
              <p class="text-[9px] font-semibold uppercase tracking-[0.13em] text-slate-600 dark:text-slate-400">Langkah mitigasi</p>
              <ol class="mt-2 grid gap-2 lg:grid-cols-2">
                <li v-for="(action, index) in guidance.actions" :key="`${index}-${action}`" class="flex min-w-0 gap-3 rounded-xl border border-slate-200 p-3.5 dark:border-slate-700">
                  <span class="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-[9px] font-bold dark:bg-slate-800">{{ index + 1 }}</span>
                  <p class="min-w-0 break-words text-[10px] leading-5">{{ action }}</p>
                </li>
              </ol>
            </div>

            <div v-if="guidance.verification.length || guidance.cautions.length" class="mt-4 grid gap-3 lg:grid-cols-2">
              <div v-if="guidance.verification.length" class="rounded-xl border p-4" :class="statusSurface.neutral">
                <p class="text-[9px] font-semibold uppercase tracking-[0.12em]">Verifikasi setelah tindakan</p>
                <ul class="mt-2.5 space-y-2 text-[10px] leading-4">
                  <li v-for="item in guidance.verification" :key="item" class="flex gap-2"><ShieldCheck :size="13" class="mt-0.5 shrink-0" /><span>{{ item }}</span></li>
                </ul>
              </div>
              <div v-if="guidance.cautions.length" class="rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-amber-950 dark:border-amber-900 dark:bg-amber-950/20 dark:text-amber-100">
                <p class="text-[9px] font-semibold uppercase tracking-[0.12em]">Perhatian operasional</p>
                <ul class="mt-2.5 space-y-2 text-[10px] leading-4 opacity-80"><li v-for="item in guidance.cautions" :key="item" class="flex gap-2"><AlertTriangle :size="12" class="mt-0.5 shrink-0" /><span>{{ item }}</span></li></ul>
              </div>
            </div>
          </template>
        </template>

        <div v-else-if="incidentHandled && !dataUnconfirmed" class="flex min-h-28 items-center gap-3 rounded-xl border p-4" :class="statusSurface.normal">
          <CheckCircle2 :size="19" class="shrink-0" />
          <div><p class="text-xs font-semibold">Panduan AI tidak diperlukan</p><p class="mt-1 text-[9px] leading-4">Bukti containment untuk insiden prioritas telah terverifikasi.</p></div>
        </div>
        <div v-else class="flex min-h-28 items-center gap-3 rounded-xl border border-dashed p-4" :class="statusSurface.neutral">
          <Sparkles :size="18" class="shrink-0" />
          <div><p class="text-xs font-semibold">Belum ada panduan</p><p class="mt-1 text-[9px] leading-4">Hermes akan menyusun panduan saat ada insiden aktif yang belum ditangani.</p></div>
        </div>
      </div>

      <footer class="border-t border-slate-200 bg-slate-50 px-4 py-3 dark:border-slate-800 dark:bg-slate-900 sm:px-5">
        <p class="text-[8px] leading-4 text-slate-600 dark:text-slate-400">Saran AI bersifat advisory. Verifikasi bukti, siapkan rollback, dan minta persetujuan administrator sebelum mengubah layanan atau firewall.</p>
      </footer>
    </section>

    <section class="grid items-stretch gap-4 lg:grid-cols-[minmax(0,1.85fr)_minmax(280px,1fr)]" aria-label="Activity and quick actions">
      <ThreatActivityChart :points="overview?.trend || []" :loading="loading && !overview" />

      <article class="monitoring-card p-4 sm:p-5">
        <div>
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-600 dark:text-slate-400">Quick actions</p>
          <h3 class="mt-1 text-sm font-semibold">Navigasi keamanan</h3>
          <p class="mt-1 text-[9px] leading-4 text-slate-600 dark:text-slate-400">Buka evidence dan aktivitas terkait tanpa mengubah konfigurasi VPS atau router.</p>
        </div>

        <nav class="mt-4 space-y-2" aria-label="Security quick actions">
          <button
            v-for="action in quickActions"
            :key="action.id"
            type="button"
            class="group flex min-h-14 w-full items-center gap-3 rounded-xl border border-slate-200 px-3 py-2.5 text-left transition hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-sky-500/40 dark:border-slate-700 dark:hover:bg-slate-800"
            @click="openQuickAction(action.id)"
          >
            <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"><component :is="action.icon" :size="15" /></span>
            <span class="min-w-0 flex-1">
              <span class="block text-[10px] font-semibold">{{ action.label }}</span>
              <span class="mt-0.5 block text-[8px] leading-4 text-slate-600 dark:text-slate-400">{{ action.description }}</span>
            </span>
            <ArrowRight :size="14" class="shrink-0 text-slate-500 transition group-hover:translate-x-0.5 dark:text-slate-400" />
          </button>
        </nav>
      </article>
    </section>
  </div>
</template>
