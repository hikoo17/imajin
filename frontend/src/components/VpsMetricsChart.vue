<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  samples: { type: Array, default: () => [] },
  periodLabel: { type: String, default: '24 jam' },
  bucketSeconds: { type: Number, default: 300 },
  loading: Boolean,
})

const width = 760
const height = 280
const margin = { top: 20, right: 22, bottom: 38, left: 54 }
const plotWidth = width - margin.left - margin.right
const plotHeight = height - margin.top - margin.bottom

const options = [
  {
    key: 'cpu',
    label: 'CPU',
    fixedMax: 100,
    unit: 'percent',
    series: [{ key: 'cpu_percent', label: 'CPU', color: '#567f38' }],
  },
  {
    key: 'memory',
    label: 'RAM',
    fixedMax: 100,
    unit: 'percent',
    series: [{ key: 'memory_percent', label: 'RAM', color: '#719e48' }],
  },
  {
    key: 'swap',
    label: 'Swap',
    fixedMax: 100,
    unit: 'percent',
    series: [{ key: 'swap_percent', label: 'Swap', color: '#B7791F' }],
  },
  {
    key: 'disk',
    label: 'Disk',
    fixedMax: 100,
    unit: 'percent',
    series: [{ key: 'disk_percent', label: 'Disk', color: '#86aa50' }],
  },
  {
    key: 'disk-io',
    label: 'Disk I/O',
    unit: 'rate',
    series: [
      { key: 'disk_read_bytes_per_second', label: 'Read', color: '#567f38' },
      { key: 'disk_write_bytes_per_second', label: 'Write', color: '#B7791F' },
    ],
  },
  {
    key: 'load',
    label: 'Load',
    unit: 'load',
    series: [
      { key: 'load_1', label: '1 menit', color: '#567f38' },
      { key: 'load_5', label: '5 menit', color: '#86aa50', dash: '7 4' },
      { key: 'load_15', label: '15 menit', color: '#a0b19c', dash: '3 4' },
    ],
  },
  {
    key: 'network',
    label: 'Network',
    unit: 'rate',
    series: [
      { key: 'network_rx_bytes_per_second', label: 'Masuk', color: '#567f38' },
      { key: 'network_tx_bytes_per_second', label: 'Keluar', color: '#a6bd79' },
    ],
  },
]

const selectedKey = ref('cpu')
const hoveredIndex = ref(null)
const selected = computed(() => options.find((option) => option.key === selectedKey.value) || options[0])
const cleanSamples = computed(() =>
  props.samples
    .filter((sample) => sample && Number.isFinite(new Date(sample.timestamp).getTime()))
    .slice(-1000),
)
const hasData = computed(() => cleanSamples.value.length > 0)

function numericValue(sample, key) {
  if (sample?.[key] === null || sample?.[key] === undefined) return null
  const value = Number(sample?.[key])
  return Number.isFinite(value) && value >= 0 ? value : null
}

function niceMaximum(value) {
  if (value <= 1) return 1
  const magnitude = 10 ** Math.floor(Math.log10(value))
  return Math.ceil((value * 1.12) / magnitude * 2) / 2 * magnitude
}

const chartMaximum = computed(() => {
  if (selected.value.fixedMax) return selected.value.fixedMax
  const values = cleanSamples.value.flatMap((sample) =>
    selected.value.series
      .map((series) => numericValue(sample, series.key))
      .filter((value) => value !== null),
  )
  return niceMaximum(Math.max(0, ...values))
})

const gridLines = computed(() =>
  Array.from({ length: 5 }, (_, index) => {
    const ratio = index / 4
    const value = chartMaximum.value * (1 - ratio)
    return {
      y: margin.top + ratio * plotHeight,
      value,
    }
  }),
)

function xPosition(index) {
  if (cleanSamples.value.length <= 1) return margin.left + plotWidth / 2
  return margin.left + (index / (cleanSamples.value.length - 1)) * plotWidth
}

function yPosition(value) {
  const ratio = Math.min(1, Math.max(0, value / chartMaximum.value))
  return margin.top + (1 - ratio) * plotHeight
}

const renderedSeries = computed(() =>
  selected.value.series.map((series) => {
    let drawing = false
    const commands = []
    let latestPoint = null
    cleanSamples.value.forEach((sample, index) => {
      const value = numericValue(sample, series.key)
      if (value === null) {
        drawing = false
        return
      }
      const point = { x: xPosition(index), y: yPosition(value), value }
      commands.push(`${drawing ? 'L' : 'M'} ${point.x.toFixed(2)} ${point.y.toFixed(2)}`)
      drawing = true
      latestPoint = point
    })
    return {
      ...series,
      path: commands.join(' '),
      latestPoint,
    }
  }),
)

const hoveredPoint = computed(() => {
  const index = hoveredIndex.value
  if (index === null || !cleanSamples.value[index]) return null

  const sample = cleanSamples.value[index]
  return {
    x: xPosition(index),
    timestamp: sample.timestamp,
    values: selected.value.series
      .map((series) => {
        const value = numericValue(sample, series.key)
        return value === null
          ? null
          : { ...series, value, y: yPosition(value) }
      })
      .filter(Boolean),
  }
})

const tooltipGeometry = computed(() => {
  if (!hoveredPoint.value) return null
  const tooltipWidth = 174
  const tooltipHeight = 40 + hoveredPoint.value.values.length * 18
  const rightX = hoveredPoint.value.x + 12
  const x = rightX + tooltipWidth <= width - margin.right
    ? rightX
    : hoveredPoint.value.x - tooltipWidth - 12
  return {
    x: Math.max(margin.left, x),
    y: margin.top + 8,
    width: tooltipWidth,
    height: tooltipHeight,
  }
})

function updateHover(event) {
  const svg = event.currentTarget.ownerSVGElement
  const matrix = svg?.getScreenCTM()
  if (!svg || !matrix || !cleanSamples.value.length) return

  const point = svg.createSVGPoint()
  point.x = event.clientX
  point.y = event.clientY
  const chartPoint = point.matrixTransform(matrix.inverse())
  const ratio = Math.min(1, Math.max(0, (chartPoint.x - margin.left) / plotWidth))
  hoveredIndex.value = Math.round(ratio * (cleanSamples.value.length - 1))
}

function clearHover() {
  hoveredIndex.value = null
}

function formatBytes(value) {
  if (!Number.isFinite(value)) return '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let amount = value
  let unit = 0
  while (amount >= 1000 && unit < units.length - 1) {
    amount /= 1000
    unit += 1
  }
  const digits = amount >= 100 || unit === 0 ? 0 : amount >= 10 ? 1 : 2
  return `${amount.toFixed(digits)} ${units[unit]}`
}

function formatValue(value, unit = selected.value.unit) {
  if (!Number.isFinite(value)) return '—'
  if (unit === 'percent') return `${value.toFixed(1)}%`
  if (unit === 'rate') return `${formatBytes(value)}/s`
  return value.toFixed(value >= 10 ? 1 : 2)
}

function formatTime(timestamp) {
  const date = new Date(timestamp)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('id-ID', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

const intervalLabel = computed(() => {
  const seconds = Number(props.bucketSeconds)
  if (!Number.isFinite(seconds) || seconds <= 0) return 'interval tidak tersedia'
  if (seconds % 3600 === 0) return `bucket ${seconds / 3600} jam`
  if (seconds % 60 === 0) return `bucket ${seconds / 60} menit`
  return `bucket ${seconds} detik`
})

const timeLabels = computed(() => {
  if (!cleanSamples.value.length) return []
  const indexes = [...new Set([0, Math.floor((cleanSamples.value.length - 1) / 2), cleanSamples.value.length - 1])]
  return indexes.map((index) => ({
    x: xPosition(index),
    label: formatTime(cleanSamples.value[index].timestamp),
  }))
})
</script>

<template>
  <div class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#356845] dark:bg-[#1d4436] sm:p-5">
    <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <h3 class="text-sm font-semibold">Riwayat {{ periodLabel }}</h3>
        <p class="mt-1 text-xs text-muted dark:text-[#acb9a4]">{{ cleanSamples.length }} titik data · {{ intervalLabel }}</p>
      </div>
      <div class="flex flex-wrap gap-1 rounded-xl bg-canvas p-1 dark:bg-[#265b47]" role="tablist" aria-label="Pilih metrik VPS">
        <button
          v-for="option in options"
          :key="option.key"
          type="button"
          role="tab"
          :aria-selected="selectedKey === option.key"
          class="rounded-lg px-2.5 py-1.5 text-[11px] font-medium transition"
          :class="selectedKey === option.key
            ? 'bg-white text-brand-700 shadow-sm dark:bg-[#356748] dark:text-[#c6dd94]'
            : 'text-muted hover:text-copy dark:text-[#acb9a4] dark:hover:text-white'"
          @click="selectedKey = option.key"
        >
          {{ option.label }}
        </button>
      </div>
    </div>

    <div v-if="hasData" class="mt-5">
      <div class="mb-3 flex flex-wrap gap-x-4 gap-y-2 text-[11px]">
        <span v-for="series in renderedSeries" :key="series.key" class="inline-flex items-center gap-1.5 text-[#708071] dark:text-[#adbaa5]">
          <span class="h-2 w-2 rounded-full" :style="{ backgroundColor: series.color }" />
          {{ series.label }}
          <strong class="font-semibold text-copy dark:text-white">
            {{ formatValue(series.latestPoint?.value) }}
          </strong>
        </span>
      </div>

      <div class="overflow-x-auto" role="img" :aria-label="`Chart ${selected.label} VPS selama ${periodLabel}`">
        <svg class="h-auto min-w-[620px] w-full" :viewBox="`0 0 ${width} ${height}`" aria-hidden="true">
          <g v-for="line in gridLines" :key="line.y">
            <line
              :x1="margin.left"
              :x2="width - margin.right"
              :y1="line.y"
              :y2="line.y"
              stroke="currentColor"
              class="text-[#eef2e9] dark:text-[#356648]"
              stroke-width="1"
            />
            <text
              :x="margin.left - 9"
              :y="line.y + 4"
              text-anchor="end"
              class="fill-[#a5b19d] text-[10px]"
            >
              {{ formatValue(line.value) }}
            </text>
          </g>

          <path
            v-for="series in renderedSeries"
            :key="series.key"
            :d="series.path"
            fill="none"
            :stroke="series.color"
            stroke-width="2.5"
            stroke-linecap="round"
            stroke-linejoin="round"
            :stroke-dasharray="series.dash"
            vector-effect="non-scaling-stroke"
          />
          <circle
            v-for="series in renderedSeries.filter((item) => item.latestPoint)"
            :key="`${series.key}-latest`"
            :cx="series.latestPoint.x"
            :cy="series.latestPoint.y"
            r="3.5"
            :fill="series.color"
            stroke="white"
            stroke-width="1.5"
            vector-effect="non-scaling-stroke"
          />

          <rect
            :x="margin.left"
            :y="margin.top"
            :width="plotWidth"
            :height="plotHeight"
            fill="transparent"
            class="cursor-crosshair"
            @pointermove="updateHover"
            @pointerleave="clearHover"
          />

          <g v-if="hoveredPoint && tooltipGeometry" pointer-events="none">
            <line
              :x1="hoveredPoint.x"
              :x2="hoveredPoint.x"
              :y1="margin.top"
              :y2="margin.top + plotHeight"
              stroke="currentColor"
              class="text-[#b1bdaa] dark:text-[#667c68]"
              stroke-width="1"
              stroke-dasharray="4 4"
              vector-effect="non-scaling-stroke"
            />
            <circle
              v-for="value in hoveredPoint.values"
              :key="`hover-${value.key}`"
              :cx="hoveredPoint.x"
              :cy="value.y"
              r="4"
              :fill="value.color"
              stroke="white"
              stroke-width="1.5"
              vector-effect="non-scaling-stroke"
            />

            <rect
              :x="tooltipGeometry.x"
              :y="tooltipGeometry.y"
              :width="tooltipGeometry.width"
              :height="tooltipGeometry.height"
              rx="9"
              class="fill-white stroke-[#dce5d5] dark:fill-[#17362b] dark:stroke-[#35473e]"
              stroke-width="1"
            />
            <text
              :x="tooltipGeometry.x + 10"
              :y="tooltipGeometry.y + 17"
              class="fill-[#687568] text-[9px] font-medium dark:fill-[#bcc7b7]"
            >
              {{ formatTime(hoveredPoint.timestamp) }}
            </text>
            <line
              :x1="tooltipGeometry.x + 9"
              :x2="tooltipGeometry.x + tooltipGeometry.width - 9"
              :y1="tooltipGeometry.y + 27"
              :y2="tooltipGeometry.y + 27"
              class="stroke-[#e7ece0] dark:stroke-[#426f4f]"
              stroke-width="1"
            />
            <g
              v-for="(value, index) in hoveredPoint.values"
              :key="`tooltip-${value.key}`"
            >
              <circle
                :cx="tooltipGeometry.x + 12"
                :cy="tooltipGeometry.y + 42 + index * 18"
                r="3"
                :fill="value.color"
              />
              <text
                :x="tooltipGeometry.x + 21"
                :y="tooltipGeometry.y + 45 + index * 18"
                class="fill-[#687568] text-[9px] dark:fill-[#bcc7b7]"
              >
                {{ value.label }}
              </text>
              <text
                :x="tooltipGeometry.x + tooltipGeometry.width - 10"
                :y="tooltipGeometry.y + 45 + index * 18"
                text-anchor="end"
                class="fill-[#2a604b] text-[10px] font-semibold dark:fill-white"
              >
                {{ formatValue(value.value) }}
              </text>
            </g>
          </g>

          <text
            v-for="label in timeLabels"
            :key="label.x"
            :x="label.x"
            :y="height - 10"
            text-anchor="middle"
            class="fill-[#a5b19d] text-[10px]"
          >
            {{ label.label }}
          </text>
        </svg>
      </div>
    </div>

    <div v-else class="mt-5 flex min-h-52 items-center justify-center rounded-xl border border-dashed border-[#dce5d5] bg-canvas px-6 text-center dark:border-[#3d6c4d] dark:bg-[#173b2f]">
      <div>
        <p class="text-sm font-medium text-copy dark:text-[#dee7d7]">{{ loading ? 'Memuat riwayat VPS...' : 'Belum ada data performa VPS' }}</p>
        <p class="mt-1 text-xs leading-5 text-muted dark:text-[#acb9a4]">
          {{ loading ? 'Mengambil data terverifikasi dari backend.' : 'Sampel akan muncul setelah timer metrik VPS berhasil mengirim data.' }}
        </p>
      </div>
    </div>
  </div>
</template>
