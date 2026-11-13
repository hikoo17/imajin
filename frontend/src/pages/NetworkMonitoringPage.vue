<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  Activity,
  AlertCircle,
  Cable,
  Cpu,
  HardDrive,
  MemoryStick,
  Moon,
  Network,
  RefreshCw,
  Router,
  Sun,
  Thermometer,
  Users,
  Wifi,
  WifiOff,
} from '@lucide/vue'
import AccountMenu from '../components/AccountMenu.vue'
import ChatSidebar from '../components/ChatSidebar.vue'
import MikrotikMetricsChart from '../components/MikrotikMetricsChart.vue'
import MobileBrandMark from '../components/MobileBrandMark.vue'
import { getMikrotikMetricsHistory, getMikrotikOverview } from '../services/api'

defineProps({
  conversations: { type: Array, default: () => [] },
  activeId: { type: String, default: null },
  appName: { type: String, default: 'TI Junior App' },
  theme: { type: String, default: 'dark' },
  sidebarCollapsed: Boolean,
  mobileSidebarOpen: Boolean,
  currentUser: { type: Object, default: null },
})

defineEmits([
  'open-sidebar', 'close-sidebar', 'new-chat', 'select-chat', 'delete-chat',
  'toggle-theme', 'toggle-sidebar', 'open-chat', 'open-voice', 'open-devices',
  'open-network', 'open-vps', 'open-users', 'open-security', 'logout',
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
const history = ref({ samples: [], bucket_seconds: 60 })
const loading = ref(true)
const historyLoading = ref(true)
const error = ref('')
let timer = null
let requestGeneration = 0

const latest = computed(() => overview.value?.latest || null)
const device = computed(() => overview.value?.device || null)
const health = computed(() => overview.value?.health || { status: 'unknown', score: null, reasons: [] })
const selectedPeriod = computed(() => periods.find((item) => item.value === period.value) || periods[2])
const availability = computed(() => {
  const value = overview.value?.availability || 'unknown'
  if (value === 'online') return { label: 'Router online', tone: 'green', icon: Wifi }
  if (value === 'stale') return { label: 'Data kedaluwarsa', tone: 'amber', icon: WifiOff }
  return { label: 'Belum terhubung', tone: 'zinc', icon: WifiOff }
})
const healthLabel = computed(() => ({ healthy: 'Sehat', degraded: 'Perlu perhatian', critical: 'Kritis', unknown: 'Belum diketahui' }[health.value.status] || 'Belum diketahui'))

function formatPercent(value) {
  const number = Number(value)
  return Number.isFinite(number) ? `${number.toFixed(1)}%` : '—'
}

function formatBytes(value, rate = false) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let amount = number
  let index = 0
  while (amount >= 1000 && index < units.length - 1) { amount /= 1000; index += 1 }
  return `${amount.toFixed(amount >= 100 || index === 0 ? 0 : 1)} ${units[index]}${rate ? '/s' : ''}`
}

function formatUptime(value) {
  const seconds = Number(value)
  if (!Number.isFinite(seconds)) return '—'
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  return days ? `${days}h ${hours}j` : `${hours}j`
}

function formatDate(value) {
  const date = new Date(value || '')
  if (Number.isNaN(date.getTime())) return 'Belum pernah'
  return new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

const cards = computed(() => [
  { key: 'cpu', label: 'CPU', value: formatPercent(latest.value?.cpu_percent), detail: device.value ? `${device.value.cpu_count} core` : 'Tidak tersedia', icon: Cpu },
  { key: 'memory', label: 'Memory', value: formatPercent(latest.value?.memory_percent), detail: latest.value ? `${formatBytes(latest.value.memory_used_bytes)} / ${formatBytes(latest.value.memory_total_bytes)}` : 'Tidak tersedia', icon: MemoryStick },
  { key: 'storage', label: 'Storage', value: formatPercent(latest.value?.storage_percent), detail: latest.value ? `${formatBytes(latest.value.storage_used_bytes)} / ${formatBytes(latest.value.storage_total_bytes)}` : 'Tidak tersedia', icon: HardDrive },
  { key: 'temperature', label: 'Temperature', value: Number.isFinite(Number(latest.value?.temperature_celsius)) ? `${Number(latest.value.temperature_celsius).toFixed(1)}°C` : '—', detail: 'Sensor RouterOS', icon: Thermometer },
  { key: 'traffic', label: 'Traffic RX', value: formatBytes(latest.value?.network_rx_bytes_per_second, true), detail: `TX ${formatBytes(latest.value?.network_tx_bytes_per_second, true)}`, icon: Network },
  { key: 'devices', label: 'Devices', value: Number.isFinite(Number(latest.value?.connected_devices)) ? String(latest.value.connected_devices) : '—', detail: `${latest.value?.active_connections ?? '—'} connections`, icon: Users },
])

async function loadOverview({ quiet = false } = {}) {
  if (!quiet) loading.value = true
  try {
    overview.value = await getMikrotikOverview()
    error.value = ''
  } catch (requestError) {
    error.value = requestError.message || 'Data MikroTik tidak dapat dimuat.'
  } finally {
    loading.value = false
  }
}

async function loadHistory() {
  const generation = ++requestGeneration
  historyLoading.value = true
  history.value = { samples: [], bucket_seconds: 60 }
  try {
    const response = await getMikrotikMetricsHistory(period.value)
    if (generation === requestGeneration) history.value = response
  } catch (requestError) {
    if (generation === requestGeneration) error.value = requestError.message || 'Riwayat MikroTik tidak dapat dimuat.'
  } finally {
    if (generation === requestGeneration) historyLoading.value = false
  }
}

async function refresh() {
  await Promise.all([loadOverview(), loadHistory()])
}

watch(period, loadHistory)
onMounted(() => {
  refresh()
  timer = window.setInterval(() => loadOverview({ quiet: true }), 60_000)
})
onBeforeUnmount(() => window.clearInterval(timer))
</script>

<template>
  <div class="flex h-[100dvh] overflow-hidden bg-canvas text-copy dark:bg-[#0b1210] dark:text-[#edf4f0]">
    <Transition name="fade"><button v-if="mobileSidebarOpen" type="button" class="fixed inset-0 z-40 bg-[#101a15]/35 backdrop-blur-[1px] lg:hidden" aria-label="Tutup navigasi" @click="$emit('close-sidebar')" /></Transition>
    <ChatSidebar
      :conversations="conversations" :active-id="activeId" :collapsed="sidebarCollapsed"
      :mobile-open="mobileSidebarOpen" :theme="theme" :app-name="appName"
      :current-user="currentUser" active-page="network"
      @new-chat="$emit('new-chat')" @select="$emit('select-chat', $event)"
      @delete="$emit('delete-chat', $event)" @toggle-theme="$emit('toggle-theme')"
      @toggle-collapse="$emit('toggle-sidebar')" @close-mobile="$emit('close-sidebar')"
      @navigate-chat="$emit('open-chat')" @navigate-voice="$emit('open-voice')"
      @navigate-devices="$emit('open-devices')" @navigate-network="$emit('open-network')"
      @navigate-vps="$emit('open-vps')" @navigate-users="$emit('open-users')"
      @navigate-security="$emit('open-security', $event)" @logout="$emit('logout')"
    />

    <main class="min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
      <header class="sticky top-0 z-20 flex h-[68px] items-center border-b border-line bg-white/95 px-3 backdrop-blur-xl dark:border-[#24352d] dark:bg-[#0d1612]/95 sm:px-6 lg:px-8">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block"><p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#7ec9ad]">Infrastructure</p><h1 class="mt-0.5 text-sm font-semibold">Network Monitoring</h1></div>
        <AccountMenu :user="currentUser" @manage-users="$emit('open-users')" @logout="$emit('logout')" />
        <button type="button" class="ml-2 inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted hover:bg-brand-50 hover:text-brand-700 dark:text-[#8ea097] dark:hover:bg-brand-600/10" :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'" @click="$emit('toggle-theme')"><Sun v-if="theme === 'dark'" :size="17" /><Moon v-else :size="17" /></button>
      </header>

      <div class="mx-auto w-full max-w-7xl px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-5 sm:px-7 lg:px-8 lg:pb-10 lg:pt-6">
        <section class="flex flex-wrap items-end justify-between gap-4">
          <div><p class="text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#7ec9ad]">MikroTik network</p><h2 class="mt-1 text-xl font-semibold tracking-[-0.025em]">{{ device?.identity || 'Router belum terhubung' }}</h2><p class="mt-1 text-xs text-muted dark:text-[#81958a]">{{ device ? `${device.model} · RouterOS ${device.routeros_version}` : 'Collector read-only memerlukan konfigurasi' }} · {{ formatDate(overview?.last_seen_at) }}</p></div>
          <div class="flex items-center gap-2"><span class="inline-flex h-9 items-center gap-2 rounded-xl border px-3 text-[11px] font-semibold" :class="availability.tone === 'green' ? 'border-brand-100 bg-brand-50 text-brand-700 dark:border-brand-600/20 dark:bg-brand-600/10 dark:text-[#8ed6bb]' : availability.tone === 'amber' ? 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300' : 'border-line bg-white text-muted dark:border-[#304239] dark:bg-[#111c17] dark:text-[#91a49a]' "><component :is="availability.icon" :size="14" />{{ availability.label }}</span><button type="button" :disabled="loading || historyLoading" class="inline-flex h-9 items-center gap-2 rounded-xl border border-line bg-white px-3 text-[11px] font-semibold text-muted hover:bg-brand-50 hover:text-brand-700 disabled:opacity-50 dark:border-[#304239] dark:bg-[#111c17]" @click="refresh"><RefreshCw :size="13" :class="loading || historyLoading ? 'animate-spin' : ''" />Refresh</button></div>
        </section>

        <div v-if="overview?.configuration_required" class="mt-4 flex gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/25 dark:text-amber-200" role="status"><AlertCircle :size="18" class="mt-0.5 shrink-0" /><div><p class="font-semibold">Collector MikroTik belum dikonfigurasi</p><p class="mt-1 text-xs leading-5 opacity-80">Siapkan akun dan SSH key read-only khusus pada VPS. Aplikasi tidak akan menggunakan akun admin atau kredensial browser.</p></div></div>
        <div v-if="error" class="mt-4 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-950 dark:bg-red-950/30 dark:text-red-300" role="alert"><AlertCircle :size="17" class="mt-0.5 shrink-0" /><span class="flex-1">{{ error }}</span><button type="button" class="text-xs underline" @click="error = ''">Tutup</button></div>

        <section class="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
          <article class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#293b32] dark:bg-[#111c17] sm:p-5"><div class="flex items-start justify-between"><div><p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-muted dark:text-[#81958a]">Router profile</p><p class="mt-1 text-sm font-semibold">{{ device?.model || 'Belum tersedia' }}</p></div><Router :size="20" class="text-brand-600" /></div><dl class="mt-4 grid gap-3 text-xs sm:grid-cols-3"><div><dt class="text-muted">Version</dt><dd class="mt-1 font-medium">{{ device?.routeros_version || '—' }}</dd></div><div><dt class="text-muted">Architecture</dt><dd class="mt-1 font-medium">{{ device?.architecture || '—' }}</dd></div><div><dt class="text-muted">Uptime</dt><dd class="mt-1 font-medium">{{ formatUptime(latest?.uptime_seconds) }}</dd></div></dl></article>
          <article class="rounded-[18px] border p-4 shadow-panel sm:p-5" :class="health.status === 'healthy' ? 'border-brand-100 bg-brand-50 dark:border-brand-600/20 dark:bg-brand-600/10' : health.status === 'critical' ? 'border-red-200 bg-red-50 dark:border-red-900 dark:bg-red-950/25' : health.status === 'degraded' ? 'border-amber-200 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/25' : 'border-line bg-white dark:border-[#293b32] dark:bg-[#111c17]' "><div class="flex justify-between"><div><p class="text-[10px] font-semibold uppercase tracking-[0.14em] opacity-60">Network health</p><p class="mt-1 text-lg font-semibold">{{ healthLabel }}</p></div><div v-if="health.score !== null" class="text-right"><p class="text-2xl font-semibold">{{ health.score }}</p><p class="text-[9px] opacity-60">/ 100</p></div></div><p v-if="!health.reasons.length" class="mt-3 text-xs opacity-70">Semua aturan resource berada di bawah ambang.</p><ul v-else class="mt-3 space-y-1.5 text-[11px] leading-4 opacity-80"><li v-for="reason in health.reasons.slice(0, 3)" :key="reason.code">• {{ reason.message }}</li></ul></article>
        </section>

        <section class="mt-4 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6" aria-label="Metrik MikroTik terbaru"><article v-for="card in cards" :key="card.key" class="min-w-0 rounded-2xl border border-line bg-white p-3.5 shadow-panel dark:border-[#293b32] dark:bg-[#111c17]"><div class="flex items-center justify-between"><span class="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted dark:text-[#81958a]">{{ card.label }}</span><component :is="card.icon" :size="15" class="text-brand-600 dark:text-[#8ed6bb]" /></div><p class="mt-2 text-xl font-semibold">{{ card.value }}</p><p class="mt-1 truncate text-[10px] text-muted dark:text-[#81958a]" :title="card.detail">{{ card.detail }}</p></article></section>

        <section class="mt-4"><div class="mb-3 flex flex-wrap items-center justify-between gap-3"><div><h3 class="text-sm font-semibold">Network analytics</h3><p class="mt-0.5 text-[10px] text-muted dark:text-[#81958a]">Counter RouterOS tervalidasi dan disimpan oleh backend.</p></div><div class="flex rounded-xl border border-line bg-white p-1 dark:border-[#304239] dark:bg-[#111c17]"><button v-for="item in periods" :key="item.value" type="button" class="rounded-lg px-2.5 py-1.5 text-[10px] font-semibold" :class="period === item.value ? 'bg-brand-600 text-white' : 'text-muted hover:text-copy dark:text-[#81958a]'" @click="period = item.value">{{ item.short }}</button></div></div><MikrotikMetricsChart :samples="history.samples" :period-label="selectedPeriod.label" :bucket-seconds="history.bucket_seconds" :loading="historyLoading" /></section>

        <section class="mt-4 grid gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(280px,.65fr)]">
          <article class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#293b32] dark:bg-[#111c17] sm:p-5"><div class="flex items-center gap-2"><Cable :size="16" class="text-brand-600" /><h3 class="text-sm font-semibold">Interfaces</h3></div><div v-if="overview?.interfaces?.length" class="mt-4 overflow-x-auto"><table class="w-full min-w-[680px] text-left text-xs"><thead class="text-[10px] uppercase tracking-[0.1em] text-muted"><tr><th class="pb-2">Interface</th><th class="pb-2">Status</th><th class="pb-2">RX</th><th class="pb-2">TX</th><th class="pb-2 text-right">Errors / Drops</th></tr></thead><tbody class="divide-y divide-line dark:divide-[#293b32]"><tr v-for="item in overview.interfaces" :key="item.name"><td class="py-3 font-mono font-medium">{{ item.name }} <span class="ml-1 font-sans text-[9px] text-muted">{{ item.type }}</span></td><td class="py-3"><span class="inline-flex items-center gap-1.5 text-[10px] font-semibold" :class="item.running && !item.disabled ? 'text-brand-700 dark:text-[#8ed6bb]' : 'text-muted'"><span class="h-1.5 w-1.5 rounded-full" :class="item.running && !item.disabled ? 'bg-brand-600' : 'bg-[#a7b2ac]'" />{{ item.disabled ? 'Disabled' : item.running ? 'Running' : 'Down' }}</span></td><td class="py-3 text-muted">{{ formatBytes(item.rx_bytes) }}</td><td class="py-3 text-muted">{{ formatBytes(item.tx_bytes) }}</td><td class="py-3 text-right font-medium">{{ item.rx_errors + item.tx_errors }} / {{ item.rx_drops + item.tx_drops + item.tx_queue_drops }}</td></tr></tbody></table></div><p v-else class="mt-4 rounded-xl border border-dashed border-line p-6 text-center text-xs text-muted dark:border-[#304239]">Belum ada inventory interface.</p></article>
          <article class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#293b32] dark:bg-[#111c17] sm:p-5"><div class="flex items-center gap-2"><Activity :size="16" class="text-brand-600" /><h3 class="text-sm font-semibold">Management services</h3></div><div v-if="overview?.services?.length" class="mt-4 space-y-2"><div v-for="service in overview.services" :key="`${service.name}-${service.port}`" class="flex items-center rounded-xl border border-line p-3 dark:border-[#2b3d34]"><span class="h-2 w-2 rounded-full" :class="service.disabled ? 'bg-[#a7b2ac]' : ['telnet','ftp','www','api'].includes(service.name) ? 'bg-amber-500' : 'bg-brand-600'" /><div class="ml-3 flex-1"><p class="text-xs font-semibold">{{ service.name }}</p><p class="text-[9px] text-muted">{{ service.protocol.toUpperCase() }} · port {{ service.port }}</p></div><span class="text-[9px] font-semibold uppercase text-muted">{{ service.disabled ? 'disabled' : 'enabled' }}</span></div></div><p v-else class="mt-4 text-xs text-muted">Belum ada data service.</p></article>
        </section>
      </div>
    </main>
  </div>
</template>
