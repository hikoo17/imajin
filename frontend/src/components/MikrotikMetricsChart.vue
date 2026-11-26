<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  samples: { type: Array, default: () => [] },
  periodLabel: { type: String, default: '24 jam' },
  bucketSeconds: { type: Number, default: 60 },
  loading: Boolean,
})

const width = 760
const height = 270
const margin = { top: 18, right: 20, bottom: 38, left: 54 }
const plotWidth = width - margin.left - margin.right
const plotHeight = height - margin.top - margin.bottom
const options = [
  { key: 'cpu', label: 'CPU', fixedMax: 100, unit: 'percent', series: [{ key: 'cpu_percent', label: 'CPU', color: 'var(--imajin-chart-primary)' }] },
  { key: 'memory', label: 'Memory', fixedMax: 100, unit: 'percent', series: [{ key: 'memory_percent', label: 'Memory', color: 'var(--imajin-chart-secondary)' }] },
  { key: 'storage', label: 'Storage', fixedMax: 100, unit: 'percent', series: [{ key: 'storage_percent', label: 'Storage', color: 'var(--imajin-chart-primary)' }] },
  { key: 'temperature', label: 'Temperature', unit: 'temperature', series: [{ key: 'temperature_celsius', label: 'Temperature', color: 'var(--imajin-chart-neutral)' }] },
  {
    key: 'network',
    label: 'Traffic',
    unit: 'rate',
    series: [
      { key: 'network_rx_bytes_per_second', label: 'RX', color: 'var(--imajin-chart-primary)' },
      { key: 'network_tx_bytes_per_second', label: 'TX', color: 'var(--imajin-chart-secondary)', dash: '7 4' },
    ],
  },
  {
    key: 'activity',
    label: 'Activity',
    unit: 'count',
    series: [
      { key: 'active_connections', label: 'Connections', color: 'var(--imajin-chart-primary)' },
      { key: 'connected_devices', label: 'Devices', color: 'var(--imajin-chart-secondary)', dash: '7 4' },
    ],
  },
]

const selectedKey = ref('cpu')
const selected = computed(() => options.find((item) => item.key === selectedKey.value) || options[0])
const cleanSamples = computed(() => props.samples.filter((item) => item && Number.isFinite(new Date(item.timestamp).getTime())).slice(-1000))

function valueFor(sample, key) {
  if (sample?.[key] === null || sample?.[key] === undefined) return null
  const value = Number(sample[key])
  return Number.isFinite(value) && value >= 0 ? value : null
}

function niceMaximum(value) {
  if (value <= 1) return 1
  const magnitude = 10 ** Math.floor(Math.log10(value))
  return Math.ceil((value * 1.12) / magnitude * 2) / 2 * magnitude
}

const maximum = computed(() => {
  if (selected.value.fixedMax) return selected.value.fixedMax
  const values = cleanSamples.value.flatMap((sample) => selected.value.series.map((series) => valueFor(sample, series.key)).filter((value) => value !== null))
  return niceMaximum(Math.max(0, ...values))
})

function x(index) {
  if (cleanSamples.value.length <= 1) return margin.left + plotWidth / 2
  return margin.left + (index / (cleanSamples.value.length - 1)) * plotWidth
}

function y(value) {
  return margin.top + (1 - Math.min(1, Math.max(0, value / maximum.value))) * plotHeight
}

const lines = computed(() => selected.value.series.map((series) => {
  let active = false
  let latest = null
  const commands = []
  cleanSamples.value.forEach((sample, index) => {
    const value = valueFor(sample, series.key)
    if (value === null) {
      active = false
      return
    }
    const point = { x: x(index), y: y(value), value }
    commands.push(`${active ? 'L' : 'M'} ${point.x.toFixed(2)} ${point.y.toFixed(2)}`)
    active = true
    latest = point
  })
  return { ...series, path: commands.join(' '), latest }
}))

const grid = computed(() => Array.from({ length: 5 }, (_, index) => ({
  y: margin.top + (index / 4) * plotHeight,
  value: maximum.value * (1 - index / 4),
})))

function formatBytes(value) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let amount = value
  let unit = 0
  while (amount >= 1000 && unit < units.length - 1) {
    amount /= 1000
    unit += 1
  }
  return `${amount.toFixed(amount >= 100 || unit === 0 ? 0 : 1)} ${units[unit]}`
}

function formatValue(value) {
  if (!Number.isFinite(value)) return '—'
  if (selected.value.unit === 'percent') return `${value.toFixed(1)}%`
  if (selected.value.unit === 'temperature') return `${value.toFixed(1)}°C`
  if (selected.value.unit === 'rate') return `${formatBytes(value)}/s`
  return value.toFixed(value >= 10 ? 0 : 1)
}

function formatTime(timestamp) {
  const date = new Date(timestamp)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('id-ID', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }).format(date)
}

const labels = computed(() => {
  if (!cleanSamples.value.length) return []
  const indexes = [...new Set([0, Math.floor((cleanSamples.value.length - 1) / 2), cleanSamples.value.length - 1])]
  return indexes.map((index) => ({ x: x(index), label: formatTime(cleanSamples.value[index].timestamp) }))
})

const intervalLabel = computed(() => {
  const seconds = Number(props.bucketSeconds)
  if (seconds % 3600 === 0) return `${seconds / 3600} jam`
  if (seconds % 60 === 0) return `${seconds / 60} menit`
  return `${seconds} detik`
})
</script>

<template>
  <div class="monitoring-card p-4 sm:p-5">
    <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div><h3 class="text-sm font-semibold">Riwayat {{ periodLabel }}</h3><p class="monitoring-muted mt-1 text-xs">{{ cleanSamples.length }} titik · bucket {{ intervalLabel }}</p></div>
      <div class="flex flex-wrap gap-1 rounded-xl bg-inset p-1" role="group" aria-label="Pilih metrik MikroTik">
        <button v-for="option in options" :key="option.key" type="button" :aria-pressed="selectedKey === option.key" class="brand-focus rounded-lg px-2.5 py-1.5 text-[10px] font-medium transition" :class="selectedKey === option.key ? 'brand-selected' : 'text-muted hover:bg-panel hover:text-copy'" @click="selectedKey = option.key">{{ option.label }}</button>
      </div>
    </div>

    <div v-if="cleanSamples.length" class="mt-5">
      <div class="mb-3 flex flex-wrap gap-4 text-[11px]">
        <span v-for="series in lines" :key="series.key" class="monitoring-muted inline-flex items-center gap-1.5">
          <svg width="16" height="8" aria-hidden="true">
            <line x1="1" y1="4" x2="15" y2="4" :stroke="series.color" :stroke-dasharray="series.dash" stroke-width="2" stroke-linecap="round" />
          </svg>
          {{ series.label }} <strong class="text-copy">{{ formatValue(series.latest?.value) }}</strong>
        </span>
      </div>
      <div class="overflow-x-auto" role="img" :aria-label="`Chart ${selected.label} MikroTik selama ${periodLabel}`">
        <svg class="h-auto min-w-[620px] w-full" :viewBox="`0 0 ${width} ${height}`" aria-hidden="true">
          <g v-for="line in grid" :key="line.y"><line :x1="margin.left" :x2="width - margin.right" :y1="line.y" :y2="line.y" class="stroke-line" /><text :x="margin.left - 9" :y="line.y + 4" text-anchor="end" class="fill-muted text-[10px]">{{ formatValue(line.value) }}</text></g>
          <path v-for="series in lines" :key="series.key" :d="series.path" fill="none" :stroke="series.color" :stroke-dasharray="series.dash" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke" />
          <circle v-for="series in lines.filter((item) => item.latest)" :key="`${series.key}-latest`" :cx="series.latest.x" :cy="series.latest.y" r="3.5" :fill="series.color" class="stroke-panel" stroke-width="1.5" />
          <text v-for="label in labels" :key="label.x" :x="label.x" :y="height - 10" text-anchor="middle" class="fill-muted text-[10px]">{{ label.label }}</text>
        </svg>
      </div>
    </div>
    <div v-else class="mt-5 flex min-h-52 items-center justify-center rounded-xl border border-dashed border-line bg-inset px-6 text-center"><div><p class="text-sm font-medium">{{ loading ? 'Memuat riwayat MikroTik...' : 'Belum ada data MikroTik' }}</p><p class="monitoring-muted mt-1 text-xs">{{ loading ? 'Mengambil data tervalidasi dari backend.' : 'Sampel akan muncul setelah collector mengirim data.' }}</p></div></div>
  </div>
</template>
