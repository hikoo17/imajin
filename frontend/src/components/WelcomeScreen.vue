<script setup>
import { Sparkles } from '@lucide/vue'
</script>

<template>
  <div class="flex h-full min-h-[24rem] flex-col items-center justify-center px-6 pb-20 text-center lg:pb-0">
    <div
      class="mb-6 flex h-12 w-12 items-center justify-center rounded-xl border border-[#d9ebe2] bg-brand-100 text-brand-700 shadow-[0_8px_24px_rgba(17,107,77,0.08)] dark:border-brand-600/20 dark:bg-brand-600/10 dark:text-[#8ed6bb]"
      aria-hidden="true"
    >
      <Sparkles :size="22" :stroke-width="1.7" />
    </div>
    <p class="mb-2 text-[11px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#7ec9ad]">Hermes AI</p>
    <h1 class="text-2xl font-semibold tracking-[-0.025em] text-copy dark:text-[#f0f6f2] sm:text-[2rem]">
      How can I help you today?
    </h1>
    <p class="mt-3 max-w-md text-sm leading-6 text-muted dark:text-[#8ea097]">
      Ask about your infrastructure, investigate an alert, or plan your next operation.
    </p>
  </div>
</template>
