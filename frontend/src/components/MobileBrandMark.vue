<script setup>
import { Menu } from '@lucide/vue'

defineProps({
  appName: {
    type: String,
    default: 'IMAJIN',
  },
})

defineEmits(['open-sidebar'])
</script>

<template>
  <button
    type="button"
    class="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-muted transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:text-[#adb9a4] dark:hover:bg-brand-600/10 dark:hover:text-[#c9de98] lg:hidden"
    :aria-label="`Open navigation — ${appName}`"
    @click="$emit('open-sidebar')"
  >
    <Menu :size="21" :stroke-width="1.9" aria-hidden="true" />
  </button>
</template>
