<script setup>
import { computed } from 'vue'
import {
  AlertTriangle,
  Ban,
  CircleDot,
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

const cards = computed(() => [
  {
    label: 'Incidents today',
    value: props.overview?.total_incidents_today ?? '—',
    icon: ShieldAlert,
    tone: 'brand',
  },
  {
    label: 'Critical threats',
    value: props.overview?.critical_threats ?? '—',
    icon: AlertTriangle,
    tone: Number(props.overview?.critical_threats) > 0 ? 'red' : 'brand',
  },
  {
    label: 'Failed SSH',
    value: props.overview?.failed_ssh_attempts ?? '—',
    icon: Ban,
    tone: Number(props.overview?.failed_ssh_attempts) > 0 ? 'amber' : 'brand',
  },
  {
    label: 'Suspicious IPs',
    value: props.overview?.unique_suspicious_ips ?? '—',
    icon: UsersRound,
    tone: 'brand',
  },
  {
    label: 'Security status',
    value: statusLabel.value,
    icon: ShieldCheck,
    tone: statusTone.value,
    text: true,
  },
])

const statusLabel = computed(() => {
  const labels = {
    healthy: 'Healthy',
    monitoring: 'Monitoring',
    elevated: 'Elevated',
    critical: 'Critical',
    offline: 'Offline',
  }
  return labels[props.overview?.security_status] || 'Unknown'
})
const statusTone = computed(() => {
  if (props.overview?.security_status === 'critical') return 'red'
  if (props.overview?.security_status === 'elevated') return 'amber'
  if (props.overview?.security_status === 'offline') return 'zinc'
  return 'brand'
})

const recentEvents = computed(() => props.overview?.recent_events || [])
const collectors = computed(() => props.health?.collectors || [])

function parseDate(value) {
  if (!value) return null
  const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? null : date
}

function formatTime(value) {
  const date = parseDate(value)
  if (!date) return 'Unknown time'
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
    info: 'bg-canvas text-muted dark:bg-[#18251f] dark:text-[#91a49a]',
  }[severity] || 'bg-canvas text-muted dark:bg-[#18251f] dark:text-[#91a49a]'
}
</script>

<template>
  <div>
    <div class="grid grid-cols-2 gap-3 lg:grid-cols-5">
      <article
        v-for="card in cards"
        :key="card.label"
        class="min-w-0 rounded-2xl border bg-white p-3.5 shadow-panel dark:bg-[#111c17]"
        :class="{
          'border-red-300 dark:border-red-900': card.tone === 'red',
          'border-amber-300 dark:border-amber-900': card.tone === 'amber',
          'border-line dark:border-[#293b32]': !['red', 'amber'].includes(card.tone),
        }"
      >
        <div class="flex items-center justify-between gap-2">
          <span class="truncate text-[9px] font-semibold uppercase tracking-[0.12em] text-muted dark:text-[#81958a]">{{ card.label }}</span>
          <span class="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg" :class="card.tone === 'red' ? 'bg-red-50 text-red-700 dark:bg-red-950/50 dark:text-red-300' : card.tone === 'amber' ? 'bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300' : 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]'">
            <component :is="card.icon" :size="15" />
          </span>
        </div>
        <p class="mt-2 truncate font-semibold tracking-[-0.025em]" :class="[card.text ? 'text-sm' : 'text-2xl', card.tone === 'red' ? 'text-red-700 dark:text-red-300' : 'text-copy dark:text-[#f0f6f2]']">
          {{ card.value }}
        </p>
      </article>
    </div>

    <div class="mt-4 grid items-start gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(320px,0.65fr)]">
      <ThreatActivityChart :points="overview?.trend || []" />

      <section class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#293b32] dark:bg-[#111c17]" aria-labelledby="collector-health-title">
        <div class="flex items-center justify-between gap-3">
          <div>
            <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#7ec9ad]">Collector</p>
            <h3 id="collector-health-title" class="mt-0.5 text-sm font-semibold">VPS telemetry health</h3>
          </div>
          <span class="inline-flex items-center gap-1.5 text-[10px] font-semibold" :class="socketState === 'connected' ? 'text-brand-700 dark:text-[#8ed6bb]' : 'text-amber-700 dark:text-amber-300'">
            <Radio :size="13" :class="socketState === 'connected' ? 'animate-pulse' : ''" />
            {{ socketState === 'connected' ? 'Live' : 'REST fallback' }}
          </span>
        </div>

        <div v-if="collectors.length" class="mt-3 space-y-2">
          <article v-for="collector in collectors" :key="collector.collector_id" class="rounded-xl bg-canvas p-3 dark:bg-[#14201b]">
            <div class="flex items-center justify-between gap-3">
              <p class="truncate text-xs font-semibold">{{ collector.collector_id }}</p>
              <span class="inline-flex items-center gap-1.5 text-[9px] font-semibold" :class="collector.online ? 'text-brand-700 dark:text-[#8ed6bb]' : 'text-red-700 dark:text-red-300'">
                <CircleDot :size="11" /> {{ collector.online ? collector.status : 'offline' }}
              </span>
            </div>
            <p class="mt-1 text-[9px] text-muted dark:text-[#81958a]">Heartbeat {{ formatTime(collector.last_heartbeat_at) }} · v{{ collector.version || 'unknown' }}</p>
            <div class="mt-2 flex flex-wrap gap-1.5">
              <span v-for="source in collector.sources" :key="source.id" class="rounded-md bg-white px-2 py-1 text-[8px] font-medium dark:bg-[#111c17]" :class="source.running ? 'text-brand-700 dark:text-[#8ed6bb]' : 'text-red-700 dark:text-red-300'">
                {{ source.id }}
              </span>
            </div>
          </article>
        </div>
        <div v-else class="mt-3 flex min-h-28 items-center justify-center rounded-xl bg-canvas px-4 text-center text-xs text-muted dark:bg-[#14201b] dark:text-[#81958a]">
          <LoaderCircle v-if="loading" :size="18" class="animate-spin text-brand-600" />
          <span v-else>No collector heartbeat has been received.</span>
        </div>
      </section>
    </div>

    <section class="mt-4 overflow-hidden rounded-[18px] border border-line bg-white shadow-panel dark:border-[#293b32] dark:bg-[#111c17]" aria-labelledby="live-feed-title">
      <header class="flex items-center justify-between border-b border-line px-4 py-3 dark:border-[#293b32]">
        <div>
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#7ec9ad]">Realtime</p>
          <h3 id="live-feed-title" class="mt-0.5 text-sm font-semibold">Live threat feed</h3>
        </div>
        <span class="text-[9px] text-muted dark:text-[#81958a]">Normalized events only</span>
      </header>
      <div v-if="recentEvents.length" class="divide-y divide-line dark:divide-[#293b32]">
        <article v-for="event in recentEvents" :key="event.event_uid" class="grid gap-2 px-4 py-3 sm:grid-cols-[9rem_10rem_minmax(0,1fr)_auto] sm:items-center">
          <time class="text-[9px] text-muted dark:text-[#81958a]" :datetime="event.observed_at">{{ formatTime(event.observed_at) }}</time>
          <div class="min-w-0">
            <p class="truncate text-[10px] font-semibold">{{ event.event_type.replaceAll('_', ' ') }}</p>
            <p class="mt-0.5 truncate font-mono text-[9px] text-muted dark:text-[#81958a]">{{ event.source_ip || event.target_service || 'Local host' }}</p>
          </div>
          <p class="min-w-0 text-[10px] leading-4 text-[#53625a] dark:text-[#a7b7af]">{{ event.description }}</p>
          <span class="w-fit rounded-full px-2 py-1 text-[8px] font-bold uppercase tracking-wide" :class="severityClass(event.severity)">{{ event.severity }}</span>
        </article>
      </div>
      <div v-else class="flex min-h-32 items-center justify-center px-4 text-center text-xs text-muted dark:text-[#81958a]">
        No security events have been collected yet.
      </div>
    </section>
  </div>
</template>
