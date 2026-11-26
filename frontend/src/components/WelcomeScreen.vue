<script setup>
import { Sparkles } from '@lucide/vue'
</script>

<template>
  <div class="flex h-full min-h-[24rem] flex-col items-center justify-center px-6 pb-20 text-center lg:pb-0">
    <div
      class="brand-accent mb-6 flex h-12 w-12 items-center justify-center rounded-xl border border-accent-200 shadow-panel dark:border-accent-400/25"
      aria-hidden="true"
    >
      <Sparkles :size="22" :stroke-width="1.7" />
    </div>
    <p class="brand-kicker mb-2 text-[11px]">Hermes AI</p>
    <h1 class="text-2xl font-semibold tracking-[-0.025em] sm:text-[2rem]">
      How can I help you today?
    </h1>
    <p class="mt-3 max-w-md text-sm leading-6 text-muted">
      Ask about your infrastructure, investigate an alert, or plan your next operation.
    </p>
  </div>
</template>
