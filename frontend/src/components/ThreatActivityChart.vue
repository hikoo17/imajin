<script setup>
import { computed } from 'vue'

const props = defineProps({
  points: { type: Array, default: () => [] },
})

const width = 720
const height = 190
const padding = { left: 34, right: 14, top: 14, bottom: 30 }

const normalized = computed(() =>
  props.points
    .map((point) => ({ ...point, value: Number(point.total) || 0 }))
    .filter((point) => point.timestamp),
)
const maximum = computed(() => Math.max(1, ...normalized.value.map((point) => point.value)))
const coordinates = computed(() => {
  const count = normalized.value.length
  const usableWidth = width - padding.left - padding.right
  const usableHeight = height - padding.top - padding.bottom
  return normalized.value.map((point, index) => ({
    ...point,
    x: padding.left + (count <= 1 ? usableWidth / 2 : (index * usableWidth) / (count - 1)),
    y: padding.top + usableHeight - (point.value * usableHeight) / maximum.value,
  }))
})
const linePoints = computed(() => coordinates.value.map((point) => `${point.x},${point.y}`).join(' '))
const areaPoints = computed(() => {
  if (!coordinates.value.length) return ''
  const baseline = height - padding.bottom
  return `${padding.left},${baseline} ${linePoints.value} ${width - padding.right},${baseline}`
})

function hourLabel(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat('id-ID', { hour: '2-digit', minute: '2-digit' }).format(date)
}
</script>

<template>
  <section class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#356845] dark:bg-[#1d4436]" aria-labelledby="threat-chart-title">
    <div class="flex items-center justify-between gap-3">
      <div>
        <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#b3cb76]">Activity</p>
        <h3 id="threat-chart-title" class="mt-0.5 text-sm font-semibold">Incident trend · 24 hours</h3>
      </div>
      <span class="text-[10px] text-muted dark:text-[#acb9a4]">Peak {{ maximum === 1 && !coordinates.some((point) => point.value) ? 0 : maximum }}</span>
    </div>

    <div v-if="coordinates.length" class="mt-3 overflow-x-auto">
      <svg :viewBox="`0 0 ${width} ${height}`" class="h-48 min-w-[620px] w-full" role="img" aria-label="Threat incidents over the last 24 hours">
        <defs>
          <linearGradient id="threat-area" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#ef4444" stop-opacity="0.2" />
            <stop offset="100%" stop-color="#ef4444" stop-opacity="0" />
          </linearGradient>
        </defs>
        <line v-for="step in 4" :key="step" :x1="padding.left" :x2="width - padding.right" :y1="padding.top + ((height - padding.top - padding.bottom) * step) / 4" :y2="padding.top + ((height - padding.top - padding.bottom) * step) / 4" stroke="currentColor" class="text-line dark:text-[#356748]" stroke-width="1" />
        <polygon :points="areaPoints" fill="url(#threat-area)" />
        <polyline :points="linePoints" fill="none" stroke="#dc2626" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />
        <circle v-for="point in coordinates.filter((_, index) => index % 3 === 0 || index === coordinates.length - 1)" :key="point.timestamp" :cx="point.x" :cy="point.y" r="3" fill="#dc2626">
          <title>{{ hourLabel(point.timestamp) }} · {{ point.value }} incidents</title>
        </circle>
        <text v-for="point in coordinates.filter((_, index) => index % 6 === 0 || index === coordinates.length - 1)" :key="`label-${point.timestamp}`" :x="point.x" :y="height - 8" text-anchor="middle" class="fill-muted text-[9px] dark:fill-[#acb9a4]">{{ hourLabel(point.timestamp) }}</text>
      </svg>
    </div>
    <div v-else class="mt-3 flex h-48 items-center justify-center rounded-xl bg-canvas text-xs text-muted dark:bg-[#214e3d] dark:text-[#acb9a4]">
      No incident history is available yet.
    </div>
  </section>
</template>
