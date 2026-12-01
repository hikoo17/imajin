<script setup>
import { MessageCircle, Mic } from '@lucide/vue'

defineProps({ mode: { type: String, required: true } })
</script>

<template>
  <nav class="flex shrink-0 justify-center px-4 pt-4 sm:pt-5" aria-label="Hermes modes">
    <div class="comic-mode-switch inline-flex items-center gap-1 p-1">
      <a
        href="#/chat"
        class="brand-focus comic-mode-link inline-flex items-center gap-2 rounded-md px-3.5 py-2 text-xs font-bold"
        :aria-current="mode === 'chat' ? 'page' : undefined"
      ><MessageCircle :size="15" aria-hidden="true" />Chat</a>
      <a
        href="#/voice"
        class="brand-focus comic-mode-link inline-flex items-center gap-2 rounded-md px-3.5 py-2 text-xs font-bold"
        :aria-current="mode === 'voice' ? 'page' : undefined"
      ><Mic :size="15" aria-hidden="true" />Speak</a>
    </div>
  </nav>
</template>
