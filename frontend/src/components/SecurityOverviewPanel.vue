<script setup>
import { computed } from 'vue'
import {
  ArrowRight,
  AlertTriangle,
  Ban,
  CircleDot,
  Crosshair,
  LoaderCircle,
  Radio,
  ShieldCheck,
  ShieldAlert,
  UsersRound,
} from '@lucide/vue'
import ThreatActivityChart from './ThreatActivityChart.vue'

const props = defineProps({
  overview: { type: Object, default: null },
  health: { type: Object, default: null },
  loading: Boolean,
  socketState: { type: String, default: 'disconnected' },
})

const emit = defineEmits(['handle-incident'])

const cards = computed(() => [
  {
    label: 'Insiden aktif',
    value: props.overview?.active_incidents ?? '—',
    icon: ShieldAlert,
    tone: Number(props.overview?.active_incidents) > 0 ? 'red' : 'brand',
  },
  {
    label: 'Ancaman kritis',
    value: props.overview?.critical_threats ?? '—',
    icon: AlertTriangle,
    tone: Number(props.overview?.critical_threats) > 0 ? 'red' : 'brand',
  },
  {
    label: 'SSH gagal',
    value: props.overview?.failed_ssh_attempts ?? '—',
    icon: Ban,
    tone: Number(props.overview?.failed_ssh_attempts) > 0 ? 'amber' : 'brand',
  },
  {
    label: 'IP mencurigakan',
    value: props.overview?.unique_suspicious_ips ?? '—',
    icon: UsersRound,
    tone: 'brand',
  },
  {
    label: 'Insiden hari ini',
    value: props.overview?.total_incidents_today ?? '—',
    icon: Crosshair,
    tone: 'brand',
  },
  {
    label: 'Status keamanan',
    value: statusLabel.value,
    icon: ShieldCheck,
    tone: statusTone.value,
    text: true,
  },
])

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

const recentEvents = computed(() => props.overview?.recent_events || [])
const collectors = computed(() => props.health?.collectors || [])
const priorityIncident = computed(() => props.overview?.priority_incident || null)
const additionalActiveIncidents = computed(() =>
  Math.max(0, Number(props.overview?.active_incidents || 0) - 1),
)
const priorityTarget = computed(() => {
  const incident = priorityIncident.value
  if (!incident) return 'VPS'
  if (incident.target_service && incident.destination_port) {
    return `${incident.target_service} · port ${incident.destination_port}`
  }
  return incident.target_service || (incident.destination_port ? `Port ${incident.destination_port}` : 'VPS host')
})
const priorityIsUrgent = computed(() =>
  ['critical', 'high'].includes(priorityIncident.value?.severity),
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

function severityClass(severity) {
  return {
    critical: 'bg-red-100 text-red-800 dark:bg-red-950/50 dark:text-red-300',
    high: 'bg-orange-100 text-orange-800 dark:bg-orange-950/50 dark:text-orange-300',
    medium: 'bg-amber-100 text-amber-800 dark:bg-amber-950/50 dark:text-amber-300',
    low: 'bg-blue-100 text-blue-800 dark:bg-blue-950/50 dark:text-blue-300',
    info: 'bg-canvas text-muted dark:bg-[#245845] dark:text-[#b0bda8]',
  }[severity] || 'bg-canvas text-muted dark:bg-[#245845] dark:text-[#b0bda8]'
}
</script>

<template>
  <div>
    <section
      v-if="priorityIncident"
      class="mb-4 overflow-hidden rounded-[20px] border shadow-panel"
      :class="priorityIsUrgent
        ? 'border-red-300 bg-red-50 dark:border-red-900 dark:bg-red-950/25'
        : 'border-amber-300 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/20'"
      role="alert"
      aria-labelledby="active-incident-title"
    >
      <div class="grid gap-4 p-4 sm:p-5 lg:grid-cols-[auto_minmax(0,1fr)_auto] lg:items-center">
        <span
          class="flex h-11 w-11 items-center justify-center rounded-2xl"
          :class="priorityIsUrgent
            ? 'bg-red-100 text-red-700 dark:bg-red-950/60 dark:text-red-300'
            : 'bg-amber-100 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300'"
          aria-hidden="true"
        >
          <ShieldAlert :size="22" />
        </span>

        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <p
              class="text-[10px] font-bold uppercase tracking-[0.16em]"
              :class="priorityIsUrgent ? 'text-red-700 dark:text-red-300' : 'text-amber-800 dark:text-amber-300'"
            >
              Serangan aktif · {{ priorityIncident.severity }}
            </p>
            <span v-if="additionalActiveIncidents" class="rounded-full bg-white/70 px-2 py-1 text-[8px] font-semibold text-muted dark:bg-black/20 dark:text-[#bac5b4]">
              +{{ additionalActiveIncidents }} insiden aktif lain
            </span>
          </div>
          <h3 id="active-incident-title" class="mt-1.5 truncate text-base font-semibold tracking-[-0.02em] sm:text-lg">
            {{ priorityIncident.title }}
          </h3>
          <div class="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-[#667064] dark:text-[#c3ccbd]">
            <span>Sumber: <strong class="font-mono">{{ priorityIncident.source_ip || 'Local host' }}</strong></span>
            <span>Target: <strong>{{ priorityTarget }}</strong></span>
            <span>{{ priorityIncident.occurrences }} kejadian</span>
            <span>Terakhir {{ formatTime(priorityIncident.last_detected) }}</span>
          </div>
          <p class="mt-2 text-[9px] font-medium text-[#707d70] dark:text-[#b0bcaa]">
            Monitoring mendeteksi aktivitas ini, tetapi belum melakukan pemblokiran atau isolasi otomatis.
          </p>
        </div>

        <button
          type="button"
          class="inline-flex h-10 shrink-0 items-center justify-center gap-2 rounded-xl bg-[#991b1b] px-4 text-[10px] font-semibold text-white shadow-lift transition hover:bg-[#7f1d1d] focus:outline-none focus:ring-2 focus:ring-red-600/30"
          @click="emit('handle-incident', priorityIncident.id)"
        >
          Tangani insiden <ArrowRight :size="14" />
        </button>
      </div>
    </section>

    <div class="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
      <article
        v-for="card in cards"
        :key="card.label"
        class="min-w-0 rounded-2xl border bg-white p-3.5 shadow-panel dark:bg-[#1d4436]"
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

      <section class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#356845] dark:bg-[#1d4436]" aria-labelledby="collector-health-title">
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

    <section class="mt-4 overflow-hidden rounded-[18px] border border-line bg-white shadow-panel dark:border-[#356845] dark:bg-[#1d4436]" aria-labelledby="live-feed-title">
      <header class="flex items-center justify-between border-b border-line px-4 py-3 dark:border-[#356845]">
        <div>
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#b3cb76]">Realtime</p>
          <h3 id="live-feed-title" class="mt-0.5 text-sm font-semibold">Live threat feed</h3>
        </div>
        <span class="text-[9px] text-muted dark:text-[#acb9a4]">Normalized events only</span>
      </header>
      <div v-if="recentEvents.length" class="divide-y divide-line dark:divide-[#356845]">
        <article v-for="event in recentEvents" :key="event.event_uid" class="grid gap-2 px-4 py-3 sm:grid-cols-[9rem_10rem_minmax(0,1fr)_auto] sm:items-center">
          <time class="text-[9px] text-muted dark:text-[#acb9a4]" :datetime="event.observed_at">{{ formatTime(event.observed_at) }}</time>
          <div class="min-w-0">
            <p class="truncate text-[10px] font-semibold">{{ event.event_type.replaceAll('_', ' ') }}</p>
            <p class="mt-0.5 truncate font-mono text-[9px] text-muted dark:text-[#acb9a4]">{{ event.source_ip || event.target_service || 'Local host' }}</p>
          </div>
          <p class="min-w-0 text-[10px] leading-4 text-[#566759] dark:text-[#bac5b4]">{{ event.description }}</p>
          <span class="w-fit rounded-full px-2 py-1 text-[8px] font-bold uppercase tracking-wide" :class="severityClass(event.severity)">{{ event.severity }}</span>
        </article>
      </div>
      <div v-else class="flex min-h-32 items-center justify-center px-4 text-center text-xs text-muted dark:text-[#acb9a4]">
        No security events have been collected yet.
      </div>
    </section>
  </div>
</template>
