<script setup>
import { computed, ref, watch } from 'vue'
import {
  AlertTriangle,
  CircleDot,
  LoaderCircle,
  Radio,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from '@lucide/vue'
import ThreatActivityChart from './ThreatActivityChart.vue'
import { generateSecurityIncidentGuidance } from '../services/api'

const props = defineProps({
  overview: { type: Object, default: null },
  health: { type: Object, default: null },
  loading: Boolean,
  socketState: { type: String, default: 'disconnected' },
})

const statusLabel = computed(() => {
  const labels = {
    healthy: 'Sehat',
    monitoring: 'Monitoring',
    elevated: 'Waspada',
    critical: 'Kritis',
    offline: 'Offline',
  }
  return labels[props.overview?.security_status] || 'Tidak diketahui'
})

const statusTone = computed(() => {
  if (props.overview?.security_status === 'critical') return 'red'
  if (props.overview?.security_status === 'elevated') return 'amber'
  if (props.overview?.security_status === 'offline') return 'zinc'
  return 'brand'
})

const cards = computed(() => [
  {
    label: 'Belum ditangani',
    value: props.overview?.uncontained_incidents ?? '—',
    icon: ShieldAlert,
    tone: Number(props.overview?.uncontained_incidents) > 0 ? 'red' : 'brand',
  },
  {
    label: 'Sudah ditangani',
    value: props.overview?.contained_incidents ?? '—',
    icon: ShieldCheck,
    tone: 'brand',
  },
  {
    label: 'Ancaman kritis',
    value: props.overview?.critical_threats ?? '—',
    icon: AlertTriangle,
    tone: Number(props.overview?.critical_threats) > 0 ? 'red' : 'brand',
  },
  {
    label: 'Status keamanan',
    value: statusLabel.value,
    icon: ShieldCheck,
    tone: statusTone.value,
    text: true,
  },
])

const collectors = computed(() => props.health?.collectors || [])
const priorityIncident = computed(() => props.overview?.priority_incident || null)
const priorityTarget = computed(() => {
  const incident = priorityIncident.value
  if (!incident) return 'VPS'
  if (incident.target_service && incident.destination_port) {
    return `${incident.target_service} · port ${incident.destination_port}`
  }
  return incident.target_service || (incident.destination_port ? `Port ${incident.destination_port}` : 'VPS host')
})
const priorityTypeLabel = computed(() => formatIncidentType(priorityIncident.value?.incident_type))
const priorityContainment = computed(() => props.overview?.priority_containment || {
  status: 'uncontained',
  method: null,
  observed_at: null,
  summary: 'Belum ada bukti containment otomatis.',
})
const incidentHandled = computed(() => priorityContainment.value.status === 'contained')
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
}[priorityContainment.value.method] || 'Sistem keamanan'))
const priorityIsUrgent = computed(() =>
  !incidentHandled.value && ['critical', 'high'].includes(priorityIncident.value?.severity),
)

const guidance = ref(null)
const guidanceLoading = ref(false)
const guidanceError = ref('')
let guidanceRequest = 0

const guidanceSignature = computed(() => {
  const incident = priorityIncident.value
  if (!incident || incidentHandled.value) return ''
  return String(incident.id)
})

async function loadGuidance() {
  const incident = priorityIncident.value
  if (!incident || guidanceLoading.value) return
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
  if (!date) return 'Waktu tidak diketahui'
  return new Intl.DateTimeFormat('id-ID', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(date)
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
</script>

<template>
  <div>
    <section
      v-if="priorityIncident"
      class="mb-4 overflow-hidden rounded-[20px] border shadow-panel"
      :class="incidentHandled
        ? 'border-brand-200 bg-brand-50 dark:border-brand-600/30 dark:bg-brand-600/10'
        : priorityIsUrgent
          ? 'border-red-300 bg-red-50 dark:border-red-900 dark:bg-red-950/25'
          : 'border-amber-300 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/20'"
      :role="incidentHandled ? 'status' : 'alert'"
      aria-labelledby="active-incident-title"
    >
      <div class="grid gap-4 p-4 sm:p-5 lg:grid-cols-[auto_minmax(0,1fr)] lg:items-center">
        <span
          class="flex h-11 w-11 items-center justify-center rounded-2xl"
          :class="incidentHandled
            ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/20 dark:text-[#c1d78a]'
            : priorityIsUrgent
              ? 'bg-red-100 text-red-700 dark:bg-red-950/60 dark:text-red-300'
              : 'bg-amber-100 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300'"
          aria-hidden="true"
        >
          <ShieldCheck v-if="incidentHandled" :size="22" />
          <ShieldAlert v-else :size="22" />
        </span>

        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <p
              class="text-[10px] font-bold uppercase tracking-[0.16em]"
              :class="incidentHandled ? 'text-brand-700 dark:text-[#c1d78a]' : priorityIsUrgent ? 'text-red-700 dark:text-red-300' : 'text-amber-800 dark:text-amber-300'"
            >
              {{ incidentHandled ? `Sudah ditangani · ${containmentMethodLabel}` : `Belum ditangani · ${priorityIncident.severity}` }}
            </p>
            <span v-if="additionalRelatedIncidents" class="rounded-full bg-white/70 px-2 py-1 text-[8px] font-semibold text-muted dark:bg-black/20 dark:text-[#bac5b4]">
              +{{ additionalRelatedIncidents }} {{ incidentHandled ? 'sudah ditangani' : 'belum ditangani' }}
            </span>
          </div>
          <h3 id="active-incident-title" class="mt-1.5 truncate text-base font-semibold tracking-[-0.02em] sm:text-lg">
            {{ priorityIncident.title }}
          </h3>
          <dl class="mt-3 grid grid-cols-2 gap-2 lg:grid-cols-4">
            <div class="rounded-xl bg-white/60 px-3 py-2.5 dark:bg-black/15">
              <dt class="text-[8px] font-semibold uppercase tracking-[0.12em] opacity-60">Jenis serangan</dt>
              <dd class="mt-1 text-xs font-bold">{{ priorityTypeLabel }}</dd>
            </div>
            <div class="rounded-xl bg-white/60 px-3 py-2.5 dark:bg-black/15">
              <dt class="text-[8px] font-semibold uppercase tracking-[0.12em] opacity-60">IP sumber</dt>
              <dd class="mt-1 truncate font-mono text-[10px] font-semibold">{{ priorityIncident.source_ip || 'Local host' }}</dd>
            </div>
            <div class="rounded-xl bg-white/60 px-3 py-2.5 dark:bg-black/15">
              <dt class="text-[8px] font-semibold uppercase tracking-[0.12em] opacity-60">Target</dt>
              <dd class="mt-1 truncate text-[10px] font-semibold">{{ priorityTarget }}</dd>
            </div>
            <div class="rounded-xl bg-white/60 px-3 py-2.5 dark:bg-black/15">
              <dt class="text-[8px] font-semibold uppercase tracking-[0.12em] opacity-60">Frekuensi</dt>
              <dd class="mt-1 text-[10px] font-semibold">{{ priorityIncident.occurrences }} kejadian</dd>
            </div>
          </dl>
          <p class="mt-2 text-[9px] text-[#667064] dark:text-[#c3ccbd]">Terakhir terdeteksi {{ formatTime(priorityIncident.last_detected) }}</p>
          <div v-if="incidentHandled" class="mt-3 flex items-start gap-2 rounded-xl border border-brand-200 bg-white/60 p-3 text-brand-800 dark:border-brand-600/30 dark:bg-black/10 dark:text-[#d5e5b5]">
            <ShieldCheck :size="15" class="mt-0.5 shrink-0" />
            <div>
              <p class="text-[10px] font-semibold">Aman — serangan sudah ditangani</p>
              <p class="mt-1 text-[9px] leading-4 opacity-80">{{ priorityContainment.summary }}</p>
              <p v-if="priorityContainment.observed_at" class="mt-1 text-[8px] opacity-65">Bukti tindakan {{ formatTime(priorityContainment.observed_at) }}</p>
            </div>
          </div>
          <div v-else class="mt-3 flex items-start gap-2 rounded-xl border border-red-200/80 bg-white/60 p-3 text-red-800 dark:border-red-900/70 dark:bg-black/10 dark:text-red-200">
            <ShieldAlert :size="15" class="mt-0.5 shrink-0" />
            <div>
              <p class="text-[10px] font-semibold">Belum ada bukti serangan telah ditangani</p>
              <p class="mt-1 text-[9px] leading-4 opacity-80">{{ priorityContainment.summary }} Hermes menyiapkan rekomendasi di bawah.</p>
            </div>
          </div>
        </div>
      </div>
    </section>

    <section v-if="priorityIncident && !incidentHandled" class="dashboard-card mb-4 overflow-hidden" aria-labelledby="hermes-guidance-title">
      <header class="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3 dark:border-[#356845] sm:px-5">
        <div class="flex items-center gap-3">
          <span class="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#c1d78a]">
            <Sparkles :size="17" />
          </span>
          <div>
            <p class="text-[9px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#b3cb76]">Hermes · VPS advisory</p>
            <h3 id="hermes-guidance-title" class="mt-0.5 text-sm font-semibold">Panduan penanganan serangan</h3>
          </div>
        </div>
        <span v-if="guidance" class="max-w-52 truncate rounded-lg bg-brand-50 px-2.5 py-1.5 text-[8px] font-semibold text-brand-700 dark:bg-brand-600/10 dark:text-[#c1d78a]" :title="`${guidance.provider} · ${guidance.model}`">
          {{ guidance.provider }} · {{ guidance.model }}
        </span>
        <button
          v-else-if="guidanceError"
          type="button"
          :disabled="guidanceLoading"
          class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line px-2.5 text-[9px] font-semibold text-muted transition hover:bg-brand-50 hover:text-brand-700 disabled:opacity-50 dark:border-[#426f4f] dark:text-[#b0bda8]"
          @click="loadGuidance"
        >
          <RefreshCw :size="12" :class="guidanceLoading ? 'animate-spin' : ''" /> Coba lagi
        </button>
      </header>

      <div class="p-4 sm:p-5">
        <div v-if="guidanceLoading" class="flex min-h-28 items-center justify-center gap-2 text-xs text-muted dark:text-[#acb9a4]" aria-live="polite">
          <LoaderCircle :size="17" class="animate-spin text-brand-600" /> Hermes sedang menyusun langkah aman...
        </div>

        <div v-else-if="guidanceError" class="rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-950 dark:border-amber-900 dark:bg-amber-950/20 dark:text-amber-100" role="status">
          <p class="text-[10px] font-semibold">Panduan Hermes belum tersedia</p>
          <p class="mt-1 text-[9px] leading-4 opacity-75">{{ guidanceError }}</p>
          <p class="mt-3 border-t border-amber-200/70 pt-3 text-[9px] leading-4 dark:border-amber-900/70">
            Rekomendasi detector: {{ priorityIncident.recommended_action }}
          </p>
        </div>

        <template v-else-if="guidance">
          <p class="text-xs leading-5 text-[#526356] dark:text-[#c7d2c1]">{{ guidance.summary }}</p>
          <ol class="mt-4 grid gap-2 sm:grid-cols-2">
            <li v-for="(action, index) in guidance.actions" :key="`${index}-${action}`" class="flex gap-3 rounded-xl border border-line p-3 dark:border-[#426f4f]">
              <span class="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-brand-100 text-[9px] font-bold text-brand-700 dark:bg-brand-600/15 dark:text-[#c1d78a]">{{ index + 1 }}</span>
              <p class="text-[10px] leading-4">{{ action }}</p>
            </li>
          </ol>

          <div v-if="guidance.verification.length || guidance.cautions.length" class="mt-4 grid gap-3 lg:grid-cols-2">
            <div v-if="guidance.verification.length" class="rounded-xl bg-canvas p-3 dark:bg-[#214e3d]">
              <p class="text-[9px] font-semibold uppercase tracking-[0.12em] text-muted dark:text-[#acb9a4]">Verifikasi setelah tindakan</p>
              <ul class="mt-2 space-y-1.5 text-[9px] leading-4">
                <li v-for="item in guidance.verification" :key="item" class="flex gap-2"><ShieldCheck :size="12" class="mt-0.5 shrink-0 text-brand-600" />{{ item }}</li>
              </ul>
            </div>
            <div v-if="guidance.cautions.length" class="rounded-xl bg-amber-50 p-3 text-amber-950 dark:bg-amber-950/20 dark:text-amber-100">
              <p class="text-[9px] font-semibold uppercase tracking-[0.12em]">Perhatian</p>
              <ul class="mt-2 space-y-1.5 text-[9px] leading-4 opacity-80"><li v-for="item in guidance.cautions" :key="item">• {{ item }}</li></ul>
            </div>
          </div>
        </template>

        <p class="mt-4 text-[8px] leading-4 text-muted dark:text-[#93a38f]">Saran AI bersifat advisory. Verifikasi bukti, siapkan rollback, dan minta persetujuan administrator sebelum tindakan yang mengubah layanan atau firewall.</p>
      </div>
    </section>

    <div class="grid grid-cols-2 gap-3 xl:grid-cols-4">
      <article
        v-for="card in cards"
        :key="card.label"
        class="dashboard-card p-3.5"
        :class="{
          'border-red-300 dark:border-red-900': card.tone === 'red',
          'border-amber-300 dark:border-amber-900': card.tone === 'amber',
          'border-line dark:border-[#356845]': !['red', 'amber'].includes(card.tone),
        }"
      >
        <div class="flex items-center justify-between gap-2">
          <span class="truncate text-[9px] font-semibold uppercase tracking-[0.12em] text-muted dark:text-[#acb9a4]">{{ card.label }}</span>
          <span class="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg" :class="card.tone === 'red' ? 'bg-red-50 text-red-700 dark:bg-red-950/50 dark:text-red-300' : card.tone === 'amber' ? 'bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300' : 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#c1d78a]'">
            <component :is="card.icon" :size="15" />
          </span>
        </div>
        <p class="mt-2 truncate font-semibold tracking-[-0.025em]" :class="[card.text ? 'text-sm' : 'text-2xl', card.tone === 'red' ? 'text-red-700 dark:text-red-300' : 'text-copy dark:text-[#f3f6ec]']">
          {{ card.value }}
        </p>
      </article>
    </div>

    <div class="mt-4 grid items-start gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(320px,0.65fr)]">
      <ThreatActivityChart :points="overview?.trend || []" />

      <section class="dashboard-card p-4" aria-labelledby="collector-health-title">
        <div class="flex items-center justify-between gap-3">
          <div>
            <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#b3cb76]">Collector</p>
            <h3 id="collector-health-title" class="mt-0.5 text-sm font-semibold">VPS telemetry health</h3>
          </div>
          <span class="inline-flex items-center gap-1.5 text-[10px] font-semibold" :class="socketState === 'connected' ? 'text-brand-700 dark:text-[#c1d78a]' : 'text-amber-700 dark:text-amber-300'">
            <Radio :size="13" :class="socketState === 'connected' ? 'animate-pulse' : ''" />
            {{ socketState === 'connected' ? 'Live' : 'REST fallback' }}
          </span>
        </div>

        <div v-if="collectors.length" class="mt-3 space-y-2">
          <article v-for="collector in collectors" :key="collector.collector_id" class="rounded-xl bg-canvas p-3 dark:bg-[#214e3d]">
            <div class="flex items-center justify-between gap-3">
              <p class="truncate text-xs font-semibold">{{ collector.collector_id }}</p>
              <span class="inline-flex items-center gap-1.5 text-[9px] font-semibold" :class="collector.online ? 'text-brand-700 dark:text-[#c1d78a]' : 'text-red-700 dark:text-red-300'">
                <CircleDot :size="11" /> {{ collector.online ? collector.status : 'offline' }}
              </span>
            </div>
            <p class="mt-1 text-[9px] text-muted dark:text-[#acb9a4]">Heartbeat {{ formatTime(collector.last_heartbeat_at) }} · v{{ collector.version || 'unknown' }}</p>
            <div class="mt-2 flex flex-wrap gap-1.5">
              <span v-for="source in collector.sources" :key="source.id" class="rounded-md bg-white px-2 py-1 text-[8px] font-medium dark:bg-[#1d4436]" :class="source.running ? 'text-brand-700 dark:text-[#c1d78a]' : 'text-red-700 dark:text-red-300'">
                {{ source.id }}
              </span>
            </div>
          </article>
        </div>
        <div v-else class="mt-3 flex min-h-28 items-center justify-center rounded-xl bg-canvas px-4 text-center text-xs text-muted dark:bg-[#214e3d] dark:text-[#acb9a4]">
          <LoaderCircle v-if="loading" :size="18" class="animate-spin text-brand-600" />
          <span v-else>No collector heartbeat has been received.</span>
        </div>
      </section>
    </div>
  </div>
</template>
