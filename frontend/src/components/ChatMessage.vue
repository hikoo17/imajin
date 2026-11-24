<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import {
  Bot,
  Check,
  CheckCircle2,
  Copy,
  LoaderCircle,
  RefreshCw,
  ShieldAlert,
  Wrench,
} from '@lucide/vue'
import { renderMarkdown } from '../utils/markdown'

const props = defineProps({
  message: {
    type: Object,
    required: true,
  },
  retryDisabled: Boolean,
})

defineEmits(['retry', 'approve'])

const copied = ref(false)
let copiedTimer
const renderedContent = computed(() => renderMarkdown(props.message.content))

async function copyText(text) {
  await navigator.clipboard.writeText(text)
}

async function copyResponse() {
  try {
    await copyText(props.message.content)
    copied.value = true
    clearTimeout(copiedTimer)
    copiedTimer = setTimeout(() => {
      copied.value = false
    }, 1800)
  } catch {
    copied.value = false
  }
}

async function handleMarkdownClick(event) {
  const button = event.target.closest('[data-copy-code]')
  if (!button) return
  const code = button.closest('.code-shell')?.querySelector('code')?.textContent || ''
  if (!code) return
  try {
    await copyText(code)
    const label = button.querySelector('span')
    if (label) label.textContent = 'Copied'
    button.classList.add('is-copied')
    setTimeout(() => {
      if (label) label.textContent = 'Copy'
      button.classList.remove('is-copied')
    }, 1600)
  } catch {
    // Clipboard permissions can be unavailable outside localhost/HTTPS.
  }
}

onBeforeUnmount(() => clearTimeout(copiedTimer))
</script>

<template>
  <article
    class="group flex w-full"
    :class="message.role === 'user' ? 'justify-end' : 'justify-start'"
  >
    <div
      v-if="message.role === 'user'"
      class="max-w-[88%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md border border-[#e7eed5] bg-brand-100 px-4 py-3 text-[15px] leading-6 text-copy shadow-[0_1px_2px_rgba(23,54,43,0.03)] dark:border-brand-600/20 dark:bg-brand-600/15 dark:text-[#eef4e5] sm:max-w-[76%]"
    >
      {{ message.content }}
    </div>

    <div v-else class="flex w-full min-w-0 items-start gap-3 sm:gap-4">
      <div
        class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#dce6d4] bg-white text-brand-700 shadow-[0_1px_2px_rgba(23,54,43,0.04)] dark:border-[#426f4f] dark:bg-[#214e3d] dark:text-[#c1d78a]"
        aria-hidden="true"
      >
        <Bot :size="17" :stroke-width="1.8" />
      </div>

      <div class="min-w-0 flex-1 pt-1">
        <p
          v-if="message.modelLabel"
          class="mb-2 truncate text-[10px] font-medium text-muted/80 dark:text-[#acb9a4]"
          :title="message.modelLabel"
        >
          {{ message.modelLabel }}
        </p>
        <div v-if="['loading', 'streaming'].includes(message.status)" aria-busy="true">
          <div
            class="rounded-2xl border border-line bg-white p-3.5 text-sm text-[#526356] shadow-[0_1px_2px_rgba(23,54,43,0.03)] dark:border-[#396947] dark:bg-[#214e3d] dark:text-[#d0dbc7]"
          >
            <div class="flex items-center gap-2.5" aria-live="polite">
              <LoaderCircle :size="16" class="shrink-0 animate-spin text-brand-600" />
              <span>{{ message.progress || 'Hermes sedang mengerjakan tugas...' }}</span>
            </div>

            <div v-if="message.activities?.length" class="mt-3 space-y-1.5 border-t border-line pt-3 dark:border-[#396947]">
              <div
                v-for="activity in message.activities"
                :key="activity.id"
                class="flex items-start gap-2 text-xs text-muted dark:text-[#adb9a4]"
              >
                <CheckCircle2
                  v-if="activity.status === 'completed'"
                  :size="14"
                  class="mt-0.5 shrink-0 text-brand-600 dark:text-[#9fc061]"
                />
                <Wrench v-else :size="14" class="mt-0.5 shrink-0 text-amber-600 dark:text-amber-400" />
                <span class="min-w-0 break-words">{{ activity.label }}</span>
              </div>
            </div>

            <div
              v-if="message.approval"
              class="mt-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200"
            >
              <div class="flex items-start gap-2">
                <ShieldAlert :size="16" class="mt-0.5 shrink-0" />
                <div class="min-w-0">
                  <p class="text-xs font-semibold">Tindakan sensitif memerlukan persetujuan</p>
                  <p v-if="message.approval.command" class="mt-1 break-words font-mono text-[11px] leading-5 opacity-80">
                    {{ message.approval.command }}
                  </p>
                </div>
              </div>
              <div class="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  :disabled="message.approval.submitting"
                  class="rounded-lg bg-amber-800 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-700 focus:outline-none focus:ring-2 focus:ring-amber-400 disabled:cursor-not-allowed disabled:opacity-50"
                  @click="$emit('approve', { message, choice: 'once' })"
                >
                  Izinkan sekali
                </button>
                <button
                  type="button"
                  :disabled="message.approval.submitting"
                  class="rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-medium text-amber-900 hover:bg-amber-100 focus:outline-none focus:ring-2 focus:ring-amber-400 disabled:cursor-not-allowed disabled:opacity-50 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200"
                  @click="$emit('approve', { message, choice: 'deny' })"
                >
                  Tolak
                </button>
              </div>
            </div>
          </div>

          <div
            v-if="message.content"
            class="markdown-body mt-4"
            @click="handleMarkdownClick"
            v-html="renderedContent"
          />
        </div>

        <div
          v-else-if="message.status === 'error'"
          class="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-800 dark:border-red-950 dark:bg-red-950/30 dark:text-red-300"
          role="alert"
        >
          <p>{{ message.error || 'The response failed.' }}</p>
          <button
            type="button"
            :disabled="retryDisabled"
            class="mt-3 inline-flex items-center gap-2 rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-medium transition hover:bg-red-50 focus:outline-none focus:ring-2 focus:ring-red-300 disabled:cursor-not-allowed disabled:opacity-50 dark:border-red-900 dark:bg-red-950/50 dark:hover:bg-red-950"
            @click="$emit('retry', message)"
          >
            <RefreshCw :size="14" />
            Retry
          </button>
        </div>

        <template v-else>
          <div class="markdown-body" @click="handleMarkdownClick" v-html="renderedContent" />
          <button
            type="button"
            class="mt-2 inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-xs text-muted/80 opacity-100 transition hover:bg-brand-50 hover:text-brand-700 focus:opacity-100 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:hover:bg-brand-600/10 dark:hover:text-[#c1d78a] sm:opacity-0 sm:group-hover:opacity-100"
            :aria-label="copied ? 'Response copied' : 'Copy response'"
            @click="copyResponse"
          >
            <Check v-if="copied" :size="14" />
            <Copy v-else :size="14" />
            {{ copied ? 'Copied' : 'Copy' }}
          </button>
        </template>
      </div>
    </div>
  </article>
</template>
