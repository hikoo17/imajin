<script setup>
import spiderStamp from '../assets/spider-mask-stamp.svg'
</script>

<template>
  <div class="mx-auto flex min-h-full w-full max-w-5xl flex-col justify-center px-4 py-6 sm:px-8 sm:py-8">
    <section class="comic-frame grid overflow-hidden md:grid-cols-[minmax(0,6fr)_minmax(0,5fr)]" aria-labelledby="chat-welcome">
      <div class="comic-cover relative min-h-32 sm:min-h-48 md:min-h-72" aria-hidden="true">
        <img :src="spiderStamp" alt="" width="96" height="96" class="spider-stamp absolute" />
      </div>
      <div class="comic-paper flex flex-col items-start justify-center px-5 py-6 sm:px-8 sm:py-9">
        <p class="comic-sticker comic-hermes-sticker inline-flex items-center gap-1.5 px-2.5 py-1 text-[10px] font-extrabold uppercase tracking-[0.12em]">
          <span class="spider-emblem" aria-hidden="true" /> Hermes AI
        </p>
        <h1 id="chat-welcome" class="comic-title mt-3 text-3xl leading-tight sm:text-4xl">
          How can I help you today?
        </h1>
        <p class="mt-3 max-w-sm text-sm leading-6 text-muted">
          Ask about your infrastructure, investigate an alert, or plan your next operation.
        </p>
      </div>
    </section>
  </div>
</template>
