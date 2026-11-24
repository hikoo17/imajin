<script setup>
import { computed } from 'vue'
import { Lightbulb, LoaderCircle, Volume2 } from '@lucide/vue'

const props = defineProps({
  device: { type: String, required: true },
  label: { type: String, required: true },
  description: { type: String, default: '' },
  state: { type: String, default: 'UNKNOWN' },
  loading: Boolean,
  disabled: Boolean,
})

const emit = defineEmits(['change'])
const isOn = computed(() => props.state === 'ON')
const unavailable = computed(() => !['ON', 'OFF'].includes(props.state))

function toggle() {
  if (props.disabled || props.loading || unavailable.value) return
  emit('change', isOn.value ? 'OFF' : 'ON')
}
</script>

<template>
  <article class="rounded-[18px] border border-line bg-white p-5 shadow-panel dark:border-[#356845] dark:bg-[#1d4436] sm:p-6">
    <div class="flex items-start justify-between gap-5">
      <div class="flex min-w-0 items-start gap-3.5">
        <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#c1d78a]">
          <Lightbulb v-if="device === 'led'" :size="20" :stroke-width="1.8" />
          <Volume2 v-else :size="20" :stroke-width="1.8" />
        </div>
        <div class="min-w-0">
          <h3 class="font-semibold tracking-tight text-copy dark:text-[#f2f5ea]">{{ label }}</h3>
          <p class="mt-1 text-xs leading-5 text-muted dark:text-[#acb9a4]">{{ description }}</p>
        </div>
      </div>

      <button
        type="button"
        role="switch"
        :aria-checked="isOn"
        :aria-label="`${isOn ? 'Turn off' : 'Turn on'} ${label}`"
        :disabled="disabled || loading || unavailable"
        class="relative mt-0.5 h-7 w-12 shrink-0 rounded-full transition-colors duration-200 focus:outline-none focus:ring-2 focus:ring-zinc-400 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-45 dark:focus:ring-offset-zinc-900"
        :class="isOn ? 'bg-brand-600' : 'bg-[#cfdbc6] dark:bg-[#4b6855]'"
        @click="toggle"
      >
        <span
          class="absolute left-1 top-1 flex h-5 w-5 items-center justify-center rounded-full bg-white shadow-sm transition-transform duration-200"
          :class="isOn ? 'translate-x-5' : 'translate-x-0'"
        >
          <LoaderCircle v-if="loading" :size="12" class="animate-spin text-muted" />
        </span>
      </button>
    </div>

    <div class="mt-8 flex items-center justify-between border-t border-line pt-4 dark:border-[#356845]">
      <span class="text-xs text-muted dark:text-[#acb9a4]">Actual state</span>
      <span class="inline-flex items-center gap-2 text-xs font-semibold text-copy dark:text-[#dee7d7]">
        <span
          class="h-2 w-2 rounded-full"
          :class="isOn ? 'bg-brand-600' : state === 'OFF' ? 'bg-[#adb8aa]' : 'bg-amber-500'"
        />
        {{ state === 'UNKNOWN' ? 'Unavailable' : state }}
      </span>
    </div>
    <p v-if="loading" class="mt-3 text-xs text-muted dark:text-[#acb9a4]" aria-live="polite">
      Published · waiting for device confirmation
    </p>
  </article>
</template>
