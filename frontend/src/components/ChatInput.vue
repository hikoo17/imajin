<script setup>
import { nextTick, ref, watch } from 'vue'
import { ArrowUp, LoaderCircle } from '@lucide/vue'

const props = defineProps({
  disabled: Boolean,
  maxLength: {
    type: Number,
    default: 65_536,
  },
})

const emit = defineEmits(['send'])
const value = ref('')
const textarea = ref(null)
const isComposing = ref(false)

function resize() {
  const element = textarea.value
  if (!element) return
  element.style.height = 'auto'
  element.style.height = `${Math.min(element.scrollHeight, 200)}px`
}

function submit() {
  const message = value.value.trim()
  if (!message || props.disabled) return
  emit('send', message)
  value.value = ''
  nextTick(resize)
}

function handleKeydown(event) {
  if (event.key === 'Enter' && !event.shiftKey && !isComposing.value) {
    event.preventDefault()
    submit()
  }
}

watch(value, resize)
</script>

<template>
  <div
    class="shrink-0 border-t border-line bg-white px-3 pb-[calc(5.25rem+env(safe-area-inset-bottom))] pt-3 dark:border-[#24352d] dark:bg-[#0d1612] sm:px-6 sm:pt-4 lg:pb-5"
  >
    <form class="mx-auto max-w-3xl" @submit.prevent="submit">
      <div
        class="flex items-end gap-2 rounded-2xl border border-[#dce6e0] bg-white p-2 shadow-[0_4px_20px_rgba(23,35,30,0.05)] transition focus-within:border-brand-600 focus-within:ring-4 focus-within:ring-brand-600/10 dark:border-[#304239] dark:bg-[#14201b] dark:focus-within:border-brand-500 dark:focus-within:ring-brand-600/10"
      >
        <textarea
          ref="textarea"
          v-model="value"
          rows="1"
          :maxlength="maxLength"
          :disabled="disabled"
          placeholder="Message Hermes"
          aria-label="Message Hermes"
          class="max-h-[200px] min-h-10 flex-1 resize-none bg-transparent px-2 py-2 text-[15px] leading-6 text-copy outline-none placeholder:text-[#9aa69f] disabled:cursor-not-allowed dark:text-[#edf4f0] dark:placeholder:text-[#71857a]"
          @keydown="handleKeydown"
          @compositionstart="isComposing = true"
          @compositionend="isComposing = false"
        />
        <button
          type="submit"
          :disabled="disabled || !value.trim()"
          class="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-600 text-white shadow-[0_4px_12px_rgba(22,139,98,0.18)] transition hover:bg-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/40 focus:ring-offset-2 disabled:cursor-not-allowed disabled:bg-[#e4ebe7] disabled:text-[#9aa69f] disabled:shadow-none dark:focus:ring-offset-[#14201b] dark:disabled:bg-[#29372f] dark:disabled:text-[#617369]"
          :aria-label="disabled ? 'Waiting for Hermes' : 'Send message'"
        >
          <LoaderCircle v-if="disabled" :size="18" class="animate-spin" />
          <ArrowUp v-else :size="19" :stroke-width="2.2" />
        </button>
      </div>
      <p class="mt-2 hidden text-center text-[11px] text-muted dark:text-[#71857a] sm:block">
        Enter to send · Shift + Enter for a new line
      </p>
    </form>
  </div>
</template>
