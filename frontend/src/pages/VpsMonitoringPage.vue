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
import MobileBrandMark from '../components/MobileBrandMark.vue'
import VpsMetricsChart from '../components/VpsMetricsChart.vue'
import { getVpsMetricsHistory, getVpsOverview } from '../services/api'

const props = defineProps({
  conversations: { type: Array, default: () => [] },
  activeId: { type: String, default: null },
  appName: { type: String, default: 'TI Junior App' },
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
const error = ref('')
let refreshTimer = null
let historyRequest = 0

const latest = computed(() => overview.value?.latest || null)
const host = computed(() => overview.value?.host || {})
const health = computed(() => overview.value?.health || { status: 'unknown', score: null, reasons: [] })
const selectedPeriod = computed(
  () => periods.find((item) => item.value === period.value) || periods[2],
)

const availability = computed(() => {
  const value = overview.value?.availability || 'unknown'
  if (value === 'online') return { label: 'Collector online', tone: 'green', icon: Wifi }
  if (value === 'stale') return { label: 'Data kedaluwarsa', tone: 'amber', icon: WifiOff }
  return { label: 'Belum ada data', tone: 'zinc', icon: WifiOff }
})

const healthLabel = computed(() => ({
  healthy: 'Sehat',
  degraded: 'Perlu perhatian',
  critical: 'Kritis',
  unknown: 'Belum diketahui',
}[health.value.status] || 'Belum diketahui'))

function formatBytes(value, { rate = false } = {}) {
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
  const numeric = Number(value)
  return Number.isFinite(numeric) ? `${numeric.toFixed(1)}%` : '—'
}

function formatUptime(value) {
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
  if (!quiet) overviewLoading.value = true
  try {
    overview.value = await getVpsOverview()
    error.value = ''
  } catch (requestError) {
    error.value = requestError.message || 'Data VPS tidak dapat dimuat.'
  } finally {
    overviewLoading.value = false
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
    error.value = ''
  } catch (requestError) {
    if (requestId !== historyRequest) return
    error.value = requestError.message || 'Riwayat VPS tidak dapat dimuat.'
  } finally {
    if (requestId === historyRequest) historyLoading.value = false
  }
}

async function refresh() {
  await Promise.all([loadOverview(), loadHistory()])
}

watch(period, loadHistory)

onMounted(() => {
  refresh()
  refreshTimer = window.setInterval(() => loadOverview({ quiet: true }), 60_000)
})

onBeforeUnmount(() => window.clearInterval(refreshTimer))
</script>

<template>
  <div class="flex h-[100dvh] overflow-hidden bg-canvas text-copy dark:bg-[#0b1210] dark:text-[#edf4f0]">
    <Transition name="fade">
      <button
        v-if="mobileSidebarOpen"
        type="button"
        class="fixed inset-0 z-40 bg-[#101a15]/35 backdrop-blur-[1px] lg:hidden"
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
      <header class="sticky top-0 z-20 flex h-[68px] items-center border-b border-line bg-white/95 px-3 backdrop-blur-xl dark:border-[#24352d] dark:bg-[#0d1612]/95 sm:px-6 lg:px-8">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#7ec9ad]">Infrastructure</p>
          <h1 class="mt-0.5 text-sm font-semibold">VPS Monitoring</h1>
        </div>
        <AccountMenu :user="currentUser" @manage-users="$emit('open-users')" @logout="$emit('logout')" />
        <button
          type="button"
          class="ml-2 inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:text-[#8ea097] dark:hover:bg-brand-600/10 dark:hover:text-[#9edbc4]"
          :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
          @click="$emit('toggle-theme')"
        >
          <Sun v-if="theme === 'dark'" :size="17" />
          <Moon v-else :size="17" />
        </button>
      </header>

      <div class="mx-auto w-full max-w-7xl px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-5 sm:px-7 lg:px-8 lg:pb-10 lg:pt-6">
        <section class="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p class="text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#7ec9ad]">Server operations</p>
            <h2 class="mt-1 text-xl font-semibold tracking-[-0.025em]">{{ host.hostname || 'VPS belum teridentifikasi' }}</h2>
            <p class="mt-1 text-xs text-muted dark:text-[#81958a]">
              {{ host.ip_address || 'IP belum tersedia' }} · terakhir diterima {{ formatDate(overview?.last_seen_at) }}
            </p>
          </div>
          <div class="flex items-center gap-2">
            <span
              class="inline-flex h-9 items-center gap-2 rounded-xl border px-3 text-[11px] font-semibold"
              :class="{
                'border-brand-100 bg-brand-50 text-brand-700 dark:border-brand-600/20 dark:bg-brand-600/10 dark:text-[#8ed6bb]': availability.tone === 'green',
                'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300': availability.tone === 'amber',
                'border-line bg-white text-muted dark:border-[#304239] dark:bg-[#111c17] dark:text-[#91a49a]': availability.tone === 'zinc',
              }"
            >
              <component :is="availability.icon" :size="14" />{{ availability.label }}
            </span>
            <button
              type="button"
              :disabled="overviewLoading || historyLoading"
              class="inline-flex h-9 items-center gap-2 rounded-xl border border-line bg-white px-3 text-[11px] font-semibold text-muted transition hover:bg-brand-50 hover:text-brand-700 disabled:opacity-50 dark:border-[#304239] dark:bg-[#111c17] dark:text-[#91a49a]"
              @click="refresh"
            >
              <RefreshCw :size="13" :class="overviewLoading || historyLoading ? 'animate-spin' : ''" /> Refresh
            </button>
          </div>
        </section>

        <div v-if="error" class="mt-4 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-950 dark:bg-red-950/30 dark:text-red-300" role="alert">
          <AlertCircle :size="17" class="mt-0.5 shrink-0" />
          <span class="min-w-0 flex-1">{{ error }}</span>
          <button type="button" class="text-xs font-medium underline" @click="error = ''">Tutup</button>
        </div>

        <section class="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
          <article class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#293b32] dark:bg-[#111c17] sm:p-5">
            <div class="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-muted dark:text-[#81958a]">Host profile</p>
                <p class="mt-1 text-sm font-semibold">{{ host.os_name || 'OS belum tersedia' }} {{ host.os_version || '' }}</p>
              </div>
              <Server :size="19" class="text-brand-600" />
            </div>
            <dl class="mt-4 grid gap-3 text-xs sm:grid-cols-3">
              <div><dt class="text-muted dark:text-[#81958a]">Kernel</dt><dd class="mt-1 truncate font-medium" :title="host.kernel_version">{{ host.kernel_version || '—' }}</dd></div>
              <div><dt class="text-muted dark:text-[#81958a]">Arsitektur</dt><dd class="mt-1 font-medium">{{ host.architecture || '—' }}</dd></div>
              <div><dt class="text-muted dark:text-[#81958a]">Source ID</dt><dd class="mt-1 font-mono font-medium">{{ overview?.source_id || '—' }}</dd></div>
            </dl>
          </article>

          <article
            class="rounded-[18px] border p-4 shadow-panel sm:p-5"
            :class="{
              'border-brand-100 bg-brand-50 dark:border-brand-600/20 dark:bg-brand-600/10': health.status === 'healthy',
              'border-amber-200 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/25': health.status === 'degraded',
              'border-red-200 bg-red-50 dark:border-red-900 dark:bg-red-950/25': health.status === 'critical',
              'border-line bg-white dark:border-[#293b32] dark:bg-[#111c17]': health.status === 'unknown',
            }"
          >
            <div class="flex items-start justify-between gap-3">
              <div>
                <p class="text-[10px] font-semibold uppercase tracking-[0.14em] opacity-65">Server health</p>
                <p class="mt-1 text-lg font-semibold">{{ healthLabel }}</p>
              </div>
              <div v-if="health.score !== null" class="text-right"><p class="text-2xl font-semibold">{{ health.score }}</p><p class="text-[9px] opacity-60">/ 100</p></div>
              <CheckCircle2 v-else-if="health.status === 'healthy'" :size="22" />
              <AlertCircle v-else :size="22" />
            </div>
            <p v-if="!health.reasons.length" class="mt-3 text-xs leading-5 opacity-70">Semua aturan CPU, RAM, disk, swap, dan load berada di bawah ambang.</p>
            <ul v-else class="mt-3 space-y-1.5 text-[11px] leading-4 opacity-80">
              <li v-for="reason in health.reasons.slice(0, 3)" :key="reason.code">• {{ reason.message }}</li>
            </ul>
          </article>
        </section>

        <section class="mt-4 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6" aria-label="Metrik VPS terbaru">
          <article v-for="metric in metricCards" :key="metric.key" class="min-w-0 rounded-2xl border border-line bg-white p-3.5 shadow-panel dark:border-[#293b32] dark:bg-[#111c17]">
            <div class="flex items-center justify-between gap-2">
              <span class="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted dark:text-[#81958a]">{{ metric.label }}</span>
              <component :is="metric.icon" :size="15" class="text-brand-600 dark:text-[#8ed6bb]" />
            </div>
            <p class="mt-2 text-xl font-semibold tracking-[-0.025em]">{{ metric.value }}</p>
            <p class="mt-1 truncate text-[10px] text-muted dark:text-[#81958a]" :title="metric.detail">{{ metric.detail }}</p>
          </article>
        </section>

        <section class="mt-4">
          <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div><h3 class="text-sm font-semibold">Resource analytics</h3><p class="mt-0.5 text-[10px] text-muted dark:text-[#81958a]">Nilai hanya berasal dari sampel collector yang tervalidasi.</p></div>
            <div class="flex rounded-xl border border-line bg-white p-1 dark:border-[#304239] dark:bg-[#111c17]" aria-label="Rentang waktu">
              <button
                v-for="item in periods"
                :key="item.value"
                type="button"
                class="rounded-lg px-2.5 py-1.5 text-[10px] font-semibold transition sm:px-3"
                :class="period === item.value ? 'bg-brand-600 text-white shadow-sm' : 'text-muted hover:text-copy dark:text-[#81958a] dark:hover:text-white'"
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

        <section v-if="latest?.cpu_per_core_percent?.length" class="mt-4 rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#293b32] dark:bg-[#111c17] sm:p-5">
          <div class="flex items-center gap-2"><Cpu :size="16" class="text-brand-600" /><h3 class="text-sm font-semibold">Utilisasi per core</h3></div>
          <div class="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div v-for="(value, index) in latest.cpu_per_core_percent" :key="index" class="rounded-xl border border-line p-3 dark:border-[#2b3d34]">
              <div class="flex justify-between text-[11px]"><span class="text-muted dark:text-[#81958a]">Core {{ index }}</span><strong>{{ formatPercent(value) }}</strong></div>
              <div class="mt-2 h-1.5 overflow-hidden rounded-full bg-[#edf2ef] dark:bg-[#26372f]"><span class="block h-full rounded-full bg-brand-600" :style="{ width: `${Math.min(100, Number(value) || 0)}%` }" /></div>
            </div>
          </div>
        </section>

        <section class="mt-4 grid gap-4 xl:grid-cols-2">
          <article class="min-w-0 rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#293b32] dark:bg-[#111c17] sm:p-5">
            <div class="flex items-center gap-2"><HardDrive :size="16" class="text-brand-600" /><h3 class="text-sm font-semibold">Filesystems</h3></div>
            <div v-if="overview?.filesystems?.length" class="mt-4 overflow-x-auto">
              <table class="w-full min-w-[520px] text-left text-xs">
                <thead class="text-[10px] uppercase tracking-[0.1em] text-muted dark:text-[#81958a]"><tr><th class="pb-2 font-semibold">Mount</th><th class="pb-2 font-semibold">Type</th><th class="pb-2 font-semibold">Used</th><th class="pb-2 text-right font-semibold">Usage</th></tr></thead>
                <tbody class="divide-y divide-line dark:divide-[#293b32]"><tr v-for="filesystem in overview.filesystems" :key="filesystem.mountpoint"><td class="py-3 font-mono font-medium">{{ filesystem.mountpoint }}</td><td class="py-3 text-muted">{{ filesystem.filesystem_type }}</td><td class="py-3 text-muted">{{ formatBytes(filesystem.used_bytes) }} / {{ formatBytes(filesystem.total_bytes) }}</td><td class="py-3 text-right font-semibold">{{ formatPercent(filesystem.percent) }}</td></tr></tbody>
              </table>
            </div>
            <p v-else class="mt-4 rounded-xl border border-dashed border-line p-6 text-center text-xs text-muted dark:border-[#304239] dark:text-[#81958a]">Detail filesystem belum dikirim collector.</p>
          </article>

          <article class="min-w-0 rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#293b32] dark:bg-[#111c17] sm:p-5">
            <div class="flex items-center gap-2"><Activity :size="16" class="text-brand-600" /><h3 class="text-sm font-semibold">Network interfaces</h3></div>
            <div v-if="overview?.network_interfaces?.length" class="mt-4 space-y-2">
              <div v-for="networkInterface in overview.network_interfaces" :key="networkInterface.name" class="flex items-center gap-3 rounded-xl border border-line p-3 dark:border-[#2b3d34]">
                <span class="h-2 w-2 rounded-full" :class="networkInterface.status === 'up' ? 'bg-brand-600' : 'bg-amber-500'" />
                <div class="min-w-0 flex-1"><p class="text-xs font-semibold">{{ networkInterface.name }}</p><p class="mt-0.5 truncate font-mono text-[9px] text-muted dark:text-[#81958a]">{{ networkInterface.mac_address || 'MAC tidak tersedia' }} · MTU {{ networkInterface.mtu || '—' }}</p></div>
                <div class="text-right text-[10px] text-muted dark:text-[#81958a]"><p>RX {{ formatBytes(networkInterface.rx_bytes) }}</p><p>TX {{ formatBytes(networkInterface.tx_bytes) }}</p></div>
              </div>
            </div>
            <p v-else class="mt-4 rounded-xl border border-dashed border-line p-6 text-center text-xs text-muted dark:border-[#304239] dark:text-[#81958a]">Detail interface belum dikirim collector.</p>
          </article>
        </section>
      </div>
    </main>
  </div>
</template>
