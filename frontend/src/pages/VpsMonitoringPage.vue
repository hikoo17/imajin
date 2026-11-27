<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Clock3,
  Cpu,
  Database,
  HardDrive,
  HelpCircle,
  MemoryStick,
  Moon,
  Network,
  RefreshCw,
  Server,
  Sun,
  Wifi,
  WifiOff,
} from '@lucide/vue'
import AccountMenu from '../components/AccountMenu.vue'
import ChatSidebar from '../components/ChatSidebar.vue'
import FirewallPortsPanel from '../components/FirewallPortsPanel.vue'
import MobileBrandMark from '../components/MobileBrandMark.vue'
import VpsManagementServicesPanel from '../components/VpsManagementServicesPanel.vue'
import VpsMetricsChart from '../components/VpsMetricsChart.vue'
import { getVpsMetricsHistory, getVpsOverview } from '../services/api'
import { resourceHealth, statusDot, statusSurface, statusText } from '../utils/monitoringStatus'

defineProps({
  conversations: { type: Array, default: () => [] },
  activeId: { type: String, default: null },
  appName: { type: String, default: 'IMAJIN' },
  theme: { type: String, default: 'dark' },
  sidebarCollapsed: Boolean,
  mobileSidebarOpen: Boolean,
  currentUser: { type: Object, default: null },
})

defineEmits([
  'open-sidebar',
  'close-sidebar',
  'new-chat',
  'select-chat',
  'delete-chat',
  'toggle-theme',
  'toggle-sidebar',
  'open-chat',
  'open-voice',
  'open-devices',
  'open-network',
  'open-vps',
  'open-users',
  'open-security',
  'logout',
])

const periods = [
  { value: '1h', label: '1 jam', short: '1H' },
  { value: '6h', label: '6 jam', short: '6H' },
  { value: '24h', label: '24 jam', short: '24H' },
  { value: '7d', label: '7 hari', short: '7D' },
  { value: '30d', label: '30 hari', short: '30D' },
]
const period = ref('24h')
const overview = ref(null)
const history = ref({ samples: [], bucket_seconds: 300, aggregated: false })
const overviewLoading = ref(true)
const historyLoading = ref(true)
const overviewError = ref('')
const historyError = ref('')
const error = computed(() => overviewError.value || historyError.value)
let refreshTimer = null
let historyRequest = 0
let overviewRequest = 0

const latest = computed(() => overview.value?.latest || null)
const host = computed(() => overview.value?.host || {})
const health = computed(() => overview.value?.health || { status: 'unknown', score: null, reasons: [] })
const selectedPeriod = computed(
  () => periods.find((item) => item.value === period.value) || periods[2],
)

const availability = computed(() => {
  if (overview.value?.availability === 'online') return { label: 'Collector online', tone: 'normal', icon: Wifi }
  if (overview.value?.availability === 'stale') return { label: 'Data kedaluwarsa', tone: 'warning', icon: WifiOff }
  return { label: 'Belum ada data terbaru', tone: 'neutral', icon: WifiOff }
})

const healthMeta = computed(() => resourceHealth(health.value.status, overview.value?.availability))

function interfaceTone(status) {
  if (availability.value.tone !== 'normal') return 'neutral'
  if (status === 'up') return 'normal'
  return status === 'down' ? 'warning' : 'neutral'
}

function formatBytes(value, { rate = false } = {}) {
  if (value == null) return '—'
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB']
  let amount = numeric
  let unit = 0
  while (amount >= 1000 && unit < units.length - 1) {
    amount /= 1000
    unit += 1
  }
  const digits = amount >= 100 || unit === 0 ? 0 : amount >= 10 ? 1 : 2
  return `${amount.toFixed(digits)} ${units[unit]}${rate ? '/s' : ''}`
}

function formatPercent(value) {
  if (value == null) return '—'
  const numeric = Number(value)
  return Number.isFinite(numeric) ? `${numeric.toFixed(1)}%` : '—'
}

function formatUptime(value) {
  if (value == null) return '—'
  const seconds = Number(value)
  if (!Number.isFinite(seconds)) return '—'
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  if (days) return `${days}h ${hours}j`
  if (hours) return `${hours}j ${minutes}m`
  return `${minutes}m`
}

function formatDate(value) {
  const date = new Date(value || '')
  if (Number.isNaN(date.getTime())) return 'Belum pernah'
  return new Intl.DateTimeFormat('id-ID', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

const metricCards = computed(() => [
  {
    key: 'cpu',
    label: 'CPU',
    value: formatPercent(latest.value?.cpu_percent),
    detail: latest.value ? `${latest.value.cpu_count} vCPU · load ${Number(latest.value.load_1).toFixed(2)}` : 'Tidak tersedia',
    icon: Cpu,
  },
  {
    key: 'memory',
    label: 'Memory',
    value: formatPercent(latest.value?.memory_percent),
    detail: latest.value ? `${formatBytes(latest.value.memory_used_bytes)} / ${formatBytes(latest.value.memory_total_bytes)}` : 'Tidak tersedia',
    icon: MemoryStick,
  },
  {
    key: 'disk',
    label: 'Root disk',
    value: formatPercent(latest.value?.disk_percent),
    detail: latest.value ? `${formatBytes(latest.value.disk_used_bytes)} / ${formatBytes(latest.value.disk_total_bytes)}` : 'Tidak tersedia',
    icon: HardDrive,
  },
  {
    key: 'network',
    label: 'Network',
    value: formatBytes(latest.value?.network_rx_bytes_per_second, { rate: true }),
    detail: `TX ${formatBytes(latest.value?.network_tx_bytes_per_second, { rate: true })}`,
    icon: Network,
  },
  {
    key: 'swap',
    label: 'Swap',
    value: formatPercent(latest.value?.swap_percent),
    detail: latest.value?.swap_total_bytes ? `${formatBytes(latest.value.swap_used_bytes)} / ${formatBytes(latest.value.swap_total_bytes)}` : 'Tidak dikonfigurasi',
    icon: Database,
  },
  {
    key: 'uptime',
    label: 'Uptime',
    value: formatUptime(latest.value?.uptime_seconds),
    detail: latest.value ? `${latest.value.process_count} proses aktif` : 'Tidak tersedia',
    icon: Clock3,
  },
])

async function loadOverview({ quiet = false } = {}) {
  const request = ++overviewRequest
  if (!quiet) overviewLoading.value = true
  try {
    const data = await getVpsOverview()
    if (request !== overviewRequest) return
    overview.value = data
    overviewError.value = ''
  } catch (requestError) {
    if (request !== overviewRequest) return
    overview.value = null
    overviewError.value = requestError.message || 'Data VPS tidak dapat dimuat.'
  } finally {
    if (request === overviewRequest) overviewLoading.value = false
  }
}

async function loadHistory() {
  const requestId = ++historyRequest
  historyLoading.value = true
  history.value = { samples: [], bucket_seconds: 300, aggregated: false }
  try {
    const response = await getVpsMetricsHistory(period.value)
    if (requestId !== historyRequest) return
    history.value = response
    historyError.value = ''
  } catch (requestError) {
    if (requestId !== historyRequest) return
    historyError.value = requestError.message || 'Riwayat VPS tidak dapat dimuat.'
  } finally {
    if (requestId === historyRequest) historyLoading.value = false
  }
}

async function refresh() {
  await Promise.all([loadOverview(), loadHistory()])
}

function dismissError() {
  overviewError.value = ''
  historyError.value = ''
}

watch(period, loadHistory)

onMounted(() => {
  refresh()
  refreshTimer = window.setInterval(() => loadOverview({ quiet: true }), 60_000)
})

onBeforeUnmount(() => window.clearInterval(refreshTimer))
</script>

<template>
  <div class="monitoring-shell">
    <Transition name="fade">
      <button
        v-if="mobileSidebarOpen"
        type="button"
        class="navigation-backdrop"
        aria-label="Tutup navigasi"
        @click="$emit('close-sidebar')"
      />
    </Transition>

    <ChatSidebar
      :conversations="conversations"
      :active-id="activeId"
      :collapsed="sidebarCollapsed"
      :mobile-open="mobileSidebarOpen"
      :theme="theme"
      :app-name="appName"
      :current-user="currentUser"
      active-page="vps"
      @new-chat="$emit('new-chat')"
      @select="$emit('select-chat', $event)"
      @delete="$emit('delete-chat', $event)"
      @toggle-theme="$emit('toggle-theme')"
      @toggle-collapse="$emit('toggle-sidebar')"
      @close-mobile="$emit('close-sidebar')"
      @navigate-chat="$emit('open-chat')"
      @navigate-voice="$emit('open-voice')"
      @navigate-devices="$emit('open-devices')"
      @navigate-network="$emit('open-network')"
      @navigate-vps="$emit('open-vps')"
      @navigate-users="$emit('open-users')"
      @navigate-security="$emit('open-security', $event)"
      @logout="$emit('logout')"
    />

    <main class="min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
      <header class="monitoring-header">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="brand-kicker text-[10px]">Infrastructure</p>
          <h1 class="mt-0.5 text-sm font-semibold">VPS Monitoring</h1>
        </div>
        <AccountMenu :user="currentUser" @manage-users="$emit('open-users')" @logout="$emit('logout')" />
        <button
          type="button"
          class="brand-focus monitoring-muted ml-2 inline-flex h-9 w-9 items-center justify-center rounded-lg transition hover:bg-inset"
          :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
          @click="$emit('toggle-theme')"
        >
          <Sun v-if="theme === 'dark'" :size="17" />
          <Moon v-else :size="17" />
        </button>
      </header>

      <div class="mx-auto w-full max-w-7xl px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-5 sm:px-7 lg:px-8 lg:pb-10 lg:pt-6">
        <section class="brand-intro flex flex-wrap items-end justify-between gap-4">
          <div>
            <p class="brand-kicker text-[10px]">Server operations</p>
            <h2 class="mt-1 text-xl font-semibold tracking-[-0.025em]">{{ host.hostname || 'VPS belum teridentifikasi' }}</h2>
            <p class="monitoring-muted mt-1 text-xs">
              {{ host.ip_address || 'IP belum tersedia' }} · terakhir diterima {{ formatDate(overview?.last_seen_at) }}
            </p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <span
              class="inline-flex h-9 items-center gap-2 rounded-xl border px-3 text-[11px] font-semibold"
              :class="statusSurface[availability.tone]"
            >
              <component :is="availability.icon" :size="14" />{{ availability.label }}
            </span>
            <button
              type="button"
              :disabled="overviewLoading || historyLoading"
              class="monitoring-control inline-flex h-9 items-center gap-2 rounded-xl px-3 text-[11px] font-semibold transition hover:bg-inset disabled:opacity-50"
              @click="refresh"
            >
              <RefreshCw :size="13" :class="overviewLoading || historyLoading ? 'animate-spin' : ''" /> Refresh
            </button>
          </div>
        </section>

        <div v-if="error" class="mt-4 flex items-start gap-3 rounded-xl border px-4 py-3 text-sm" :class="statusSurface.warning" role="alert">
          <AlertCircle :size="17" class="mt-0.5 shrink-0" />
          <span class="min-w-0 flex-1">{{ error }}</span>
          <button type="button" class="text-xs font-medium underline" @click="dismissError">Tutup</button>
        </div>

        <section class="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
          <article class="monitoring-card p-4 sm:p-5">
            <div class="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p class="monitoring-muted text-[10px] font-semibold uppercase tracking-[0.14em]">Host profile</p>
                <p class="mt-1 text-sm font-semibold">{{ host.os_name || 'OS belum tersedia' }} {{ host.os_version || '' }}</p>
              </div>
              <span class="brand-accent grid h-9 w-9 shrink-0 place-items-center rounded-xl"><Server :size="18" /></span>
            </div>
            <dl class="mt-4 grid gap-3 text-xs sm:grid-cols-3">
              <div><dt class="monitoring-muted">Kernel</dt><dd class="mt-1 truncate font-medium" :title="host.kernel_version">{{ host.kernel_version || '—' }}</dd></div>
              <div><dt class="monitoring-muted">Arsitektur</dt><dd class="mt-1 font-medium">{{ host.architecture || '—' }}</dd></div>
              <div><dt class="monitoring-muted">Source ID</dt><dd class="mt-1 font-mono font-medium">{{ overview?.source_id || '—' }}</dd></div>
            </dl>
          </article>

          <article
            class="rounded-[18px] border p-4 shadow-sm sm:p-5"
            :class="statusSurface[healthMeta.tone]"
          >
            <div class="flex items-start justify-between gap-3">
              <div>
                <p class="text-[10px] font-semibold uppercase tracking-[0.14em]">Server health</p>
                <p class="mt-1 text-lg font-semibold">{{ healthMeta.label }}</p>
              </div>
              <div v-if="healthMeta.tone !== 'neutral' && health.score != null" class="text-right"><p class="text-2xl font-semibold">{{ health.score }}</p><p class="text-[9px]">/ 100</p></div>
              <CheckCircle2 v-else-if="healthMeta.tone === 'normal'" :size="22" />
              <HelpCircle v-else-if="healthMeta.tone === 'neutral'" :size="22" />
              <AlertCircle v-else :size="22" />
            </div>
            <ul v-if="health.reasons.length" class="mt-3 space-y-1.5 text-[11px] leading-4">
              <li v-for="reason in health.reasons.slice(0, 3)" :key="reason.code">• {{ reason.message }}</li>
            </ul>
            <p v-else-if="healthMeta.tone === 'normal'" class="mt-3 text-xs leading-5">Semua aturan CPU, RAM, disk, swap, dan load berada di bawah ambang.</p>
            <p v-else-if="healthMeta.tone === 'neutral'" class="mt-3 text-xs leading-5">Kondisi VPS belum bisa dipastikan tanpa data terbaru.</p>
          </article>
        </section>

        <section class="mt-4 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6" aria-label="Metrik VPS terbaru">
          <article v-for="metric in metricCards" :key="metric.key" class="monitoring-card p-3.5">
            <div class="flex items-center justify-between gap-2">
              <span class="monitoring-muted text-[10px] font-semibold uppercase tracking-[0.12em]">{{ metric.label }}</span>
              <component :is="metric.icon" :size="15" class="shrink-0 text-brand-700 dark:text-brand-300" />
            </div>
            <p class="mt-2 text-xl font-semibold tracking-[-0.025em]">{{ metric.value }}</p>
            <p class="monitoring-muted mt-1 truncate text-[10px]" :title="metric.detail">{{ metric.detail }}</p>
          </article>
        </section>

        <div v-if="currentUser?.role === 'admin'" class="mt-4 grid items-start gap-4 xl:grid-cols-2">
          <FirewallPortsPanel target="vps" />
          <VpsManagementServicesPanel />
        </div>

        <section class="mt-4">
          <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div><h3 class="text-sm font-semibold">Resource analytics</h3><p class="monitoring-muted mt-0.5 text-[10px]">Nilai hanya berasal dari sampel collector yang tervalidasi.</p></div>
            <div class="flex rounded-xl border border-line bg-panel p-1" aria-label="Rentang waktu">
              <button
                v-for="item in periods"
                :key="item.value"
                type="button"
                class="brand-focus rounded-lg px-2.5 py-1.5 text-[10px] font-semibold transition sm:px-3"
                :class="period === item.value ? 'brand-selected' : 'monitoring-muted hover:bg-inset'"
                :aria-pressed="period === item.value"
                @click="period = item.value"
              >{{ item.short }}</button>
            </div>
          </div>
          <VpsMetricsChart
            :samples="history.samples"
            :period-label="selectedPeriod.label"
            :bucket-seconds="history.bucket_seconds"
            :loading="historyLoading"
          />
        </section>

        <section v-if="latest?.cpu_per_core_percent?.length" class="monitoring-card mt-4 p-4 sm:p-5">
          <div class="flex items-center gap-2"><Cpu :size="16" class="monitoring-muted" /><h3 class="text-sm font-semibold">Utilisasi per core</h3></div>
          <div class="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div v-for="(value, index) in latest.cpu_per_core_percent" :key="index" class="rounded-xl border border-line p-3">
              <div class="flex justify-between text-[11px]"><span class="monitoring-muted">Core {{ index }}</span><strong>{{ formatPercent(value) }}</strong></div>
              <div class="mt-2 h-1.5 overflow-hidden rounded-full bg-inset"><span class="block h-full rounded-full bg-brand-600 dark:bg-brand-400" :style="{ width: `${Math.min(100, Number(value) || 0)}%` }" /></div>
            </div>
          </div>
        </section>

        <section class="mt-4 grid gap-4 xl:grid-cols-2">
          <article class="monitoring-card p-4 sm:p-5">
            <div class="flex items-center gap-2"><HardDrive :size="16" class="monitoring-muted" /><h3 class="text-sm font-semibold">Filesystems</h3></div>
            <div v-if="overview?.filesystems?.length" class="mt-4 overflow-x-auto">
              <table class="w-full min-w-[520px] text-left text-xs">
                <thead class="monitoring-muted text-[10px] uppercase tracking-[0.1em]"><tr><th class="pb-2 font-semibold">Mount</th><th class="pb-2 font-semibold">Type</th><th class="pb-2 font-semibold">Used</th><th class="pb-2 text-right font-semibold">Usage</th></tr></thead>
                <tbody class="divide-y divide-line"><tr v-for="filesystem in overview.filesystems" :key="filesystem.mountpoint"><td class="py-3 font-mono font-medium">{{ filesystem.mountpoint }}</td><td class="monitoring-muted py-3">{{ filesystem.filesystem_type }}</td><td class="monitoring-muted py-3">{{ formatBytes(filesystem.used_bytes) }} / {{ formatBytes(filesystem.total_bytes) }}</td><td class="py-3 text-right font-semibold">{{ formatPercent(filesystem.percent) }}</td></tr></tbody>
              </table>
            </div>
            <p v-else class="monitoring-muted mt-4 rounded-xl border border-dashed border-line bg-inset p-6 text-center text-xs">Detail filesystem belum tersedia.</p>
          </article>

          <article class="monitoring-card p-4 sm:p-5">
            <div class="flex items-center gap-2"><Activity :size="16" class="monitoring-muted" /><h3 class="text-sm font-semibold">Network interfaces</h3></div>
            <div v-if="overview?.network_interfaces?.length" class="mt-4 space-y-2">
              <div v-for="networkInterface in overview.network_interfaces" :key="networkInterface.name" class="flex items-center gap-3 rounded-xl border border-line p-3">
                <span class="h-2 w-2 rounded-full" :class="statusDot[interfaceTone(networkInterface.status)]" aria-hidden="true" />
                <div class="min-w-0 flex-1">
                  <p class="text-xs font-semibold">{{ networkInterface.name }} <span class="text-[9px]" :class="statusText[interfaceTone(networkInterface.status)]">· {{ availability.tone === 'normal' ? '' : 'Terakhir: ' }}{{ networkInterface.status || 'Unknown' }}</span></p>
                  <p class="monitoring-muted mt-0.5 truncate font-mono text-[9px]">{{ networkInterface.mac_address || 'MAC tidak tersedia' }} · MTU {{ networkInterface.mtu || '—' }}</p>
                </div>
                <div class="monitoring-muted text-right text-[10px]"><p>RX {{ formatBytes(networkInterface.rx_bytes) }}</p><p>TX {{ formatBytes(networkInterface.tx_bytes) }}</p></div>
              </div>
            </div>
            <p v-else class="monitoring-muted mt-4 rounded-xl border border-dashed border-line bg-inset p-6 text-center text-xs">Detail interface belum tersedia.</p>
          </article>
        </section>
      </div>
    </main>
  </div>
</template>
