<script setup>
import { computed } from 'vue'
import { LoaderCircle } from '@lucide/vue'

const props = defineProps({
  points: { type: Array, default: () => [] },
  loading: Boolean,
})

const width = 720
const height = 176
const padding = { left: 5, right: 5, top: 8, bottom: 8 }

const normalized = computed(() =>
  props.points
    .map((point) => ({ ...point, value: Number(point.total) || 0 }))
    .filter((point) => point.timestamp),
)
const peak = computed(() => Math.max(0, ...normalized.value.map((point) => point.value)))
const scaleMaximum = computed(() => Math.max(1, peak.value))
const coordinates = computed(() => {
  const count = normalized.value.length
  const usableWidth = width - padding.left - padding.right
  const usableHeight = height - padding.top - padding.bottom
  return normalized.value.map((point, index) => ({
    ...point,
    x: padding.left + (count <= 1 ? usableWidth / 2 : (index * usableWidth) / (count - 1)),
    y: padding.top + usableHeight - (point.value * usableHeight) / scaleMaximum.value,
  }))
})

const linePath = computed(() => {
  if (!coordinates.value.length) return ''
  if (coordinates.value.length === 1) {
    const [point] = coordinates.value
    return `M ${point.x} ${point.y}`
  }
  return coordinates.value.reduce((path, point, index, points) => {
    if (index === 0) return `M ${point.x} ${point.y}`
    const previous = points[index - 1]
    const midpoint = (previous.x + point.x) / 2
    return `${path} C ${midpoint} ${previous.y}, ${midpoint} ${point.y}, ${point.x} ${point.y}`
  }, '')
})

const areaPath = computed(() => {
  if (!coordinates.value.length) return ''
  const baseline = height - padding.bottom
  const first = coordinates.value[0]
  const last = coordinates.value[coordinates.value.length - 1]
  return `${linePath.value} L ${last.x} ${baseline} L ${first.x} ${baseline} Z`
})

const gridLines = computed(() => [1, 0.5, 0].map((level) => ({
  level,
  y: padding.top + (1 - level) * (height - padding.top - padding.bottom),
  label: level === 0.5 && scaleMaximum.value < 2
    ? ''
    : Math.round(scaleMaximum.value * level),
})))

const xLabels = computed(() => {
  const count = coordinates.value.length
  if (!count) return []
  const indexes = [0, 0.25, 0.5, 0.75, 1].map((ratio) => Math.round((count - 1) * ratio))
  return [...new Set(indexes)].map((index) => coordinates.value[index])
})

function hourLabel(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('id-ID', {
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    }).formatToParts(date).map((part) => [part.type, part.value]),
  )
  return `${parts.hour}:${parts.minute}`
}
</script>

<template>
  <article class="monitoring-card p-4 sm:p-5" aria-labelledby="threat-chart-title">
    <div class="flex items-start justify-between gap-3">
      <div>
        <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-600 dark:text-slate-400">Activity</p>
        <h3 id="threat-chart-title" class="mt-1 text-sm font-semibold">Incident trend · 24 hours</h3>
        <p class="mt-1 text-[9px] text-slate-600 dark:text-slate-400">Riwayat insiden baru per jam, bukan status ancaman saat ini.</p>
      </div>
      <span v-if="coordinates.length" class="shrink-0 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono text-[9px] font-semibold text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300">Peak: {{ peak }}</span>
    </div>

    <div v-if="loading" class="mt-4 flex h-[212px] items-center justify-center gap-2 rounded-xl bg-slate-50 text-xs text-slate-600 dark:bg-slate-800 dark:text-slate-400">
      <LoaderCircle :size="17" class="animate-spin" /> Memuat aktivitas...
    </div>

    <div v-else-if="coordinates.length" class="mt-4 flex min-w-0 gap-2">
      <div class="relative h-44 w-6 shrink-0 font-mono text-[8px] text-slate-600 dark:text-slate-400" aria-hidden="true">
        <span
          v-for="line in gridLines"
          :key="line.level"
          class="absolute right-0 -translate-y-1/2"
          :style="{ top: `${(line.y / height) * 100}%` }"
        >{{ line.label }}</span>
      </div>

      <div class="min-w-0 flex-1">
        <svg
          :viewBox="`0 0 ${width} ${height}`"
          preserveAspectRatio="none"
          class="h-44 w-full overflow-visible"
          :class="peak ? 'text-sky-700 dark:text-sky-400' : 'text-slate-500 dark:text-slate-400'"
          role="img"
          aria-label="Incident activity during the last 24 hours"
        >
          <defs>
            <linearGradient id="threat-area-gradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="currentColor" stop-opacity="0.18" />
              <stop offset="100%" stop-color="currentColor" stop-opacity="0.015" />
            </linearGradient>
          </defs>

          <line
            v-for="line in gridLines"
            :key="`grid-${line.level}`"
            :x1="padding.left"
            :x2="width - padding.right"
            :y1="line.y"
            :y2="line.y"
            stroke="currentColor"
            class="text-slate-200 dark:text-slate-700"
            stroke-width="1"
            vector-effect="non-scaling-stroke"
          />
          <path :d="areaPath" fill="url(#threat-area-gradient)" />
          <path
            :d="linePath"
            fill="none"
            stroke="currentColor"
            stroke-width="2.25"
            stroke-linecap="round"
            stroke-linejoin="round"
            vector-effect="non-scaling-stroke"
          />

          <g v-for="point in coordinates" :key="point.timestamp">
            <circle v-if="point.value" :cx="point.x" :cy="point.y" r="3" fill="currentColor" stroke-width="1.5" class="stroke-white dark:stroke-slate-900" vector-effect="non-scaling-stroke" />
            <circle :cx="point.x" :cy="point.y" r="10" fill="transparent">
              <title>{{ hourLabel(point.timestamp) }} · {{ point.value }} insiden</title>
            </circle>
          </g>
        </svg>

        <div class="relative mt-1 h-5 font-mono text-[8px] text-slate-600 dark:text-slate-400" aria-hidden="true">
          <span
            v-for="(point, index) in xLabels"
            :key="`label-${point.timestamp}`"
            class="absolute top-0 whitespace-nowrap"
            :class="index === 0 ? '' : index === xLabels.length - 1 ? '-translate-x-full' : '-translate-x-1/2'"
            :style="{ left: `${(point.x / width) * 100}%` }"
          >{{ hourLabel(point.timestamp) }}</span>
        </div>
      </div>
    </div>

    <div v-else class="mt-4 flex h-[212px] items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50 px-4 text-center text-xs text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-400">
      Riwayat insiden 24 jam belum tersedia.
    </div>
  </article>
</template>
