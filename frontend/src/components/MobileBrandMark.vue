<script setup>
import { Menu } from '@lucide/vue'
import imajinLogo from '@imajin-logo'

defineProps({
  appName: {
    type: String,
    default: 'IMAJIN',
  },
})

defineEmits(['open-sidebar'])
</script>

<template>
  <div class="flex min-w-0 items-center gap-2 lg:hidden">
    <button
      type="button"
      class="brand-focus inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-brand-700 transition hover:bg-inset dark:text-brand-300"
      :aria-label="`Open navigation — ${appName}`"
      @click="$emit('open-sidebar')"
    >
      <Menu :size="21" :stroke-width="1.9" aria-hidden="true" />
    </button>
    <img :src="imajinLogo" :alt="`${appName} logo`" class="h-auto w-[88px] max-w-full object-contain" />
  </div>
</template>
