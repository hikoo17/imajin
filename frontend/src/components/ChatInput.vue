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
    class="shrink-0 border-t border-line bg-panel px-3 pb-[calc(5.25rem+env(safe-area-inset-bottom))] pt-3 sm:px-6 sm:pt-4 lg:pb-5"
  >
    <form class="mx-auto max-w-3xl" @submit.prevent="submit">
      <div
        class="flex items-end gap-2 rounded-2xl border border-line-strong bg-canvas p-2 transition focus-within:border-brand-600 focus-within:ring-2 focus-within:ring-brand-600/20 dark:focus-within:border-accent-400 dark:focus-within:ring-accent-400/20"
      >
        <textarea
          ref="textarea"
          v-model="value"
          rows="1"
          :maxlength="maxLength"
          :disabled="disabled"
          placeholder="Message Hermes"
          aria-label="Message Hermes"
          class="max-h-[200px] min-h-10 flex-1 resize-none bg-transparent px-2 py-2 text-[15px] leading-6 text-copy outline-none placeholder:text-muted disabled:cursor-not-allowed"
          @keydown="handleKeydown"
          @compositionstart="isComposing = true"
          @compositionend="isComposing = false"
        />
        <button
          type="submit"
          :disabled="disabled || !value.trim()"
          class="brand-button inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl disabled:cursor-not-allowed disabled:bg-inset disabled:text-muted disabled:opacity-100 dark:disabled:bg-inset"
          :aria-label="disabled ? 'Waiting for Hermes' : 'Send message'"
        >
          <LoaderCircle v-if="disabled" :size="18" class="animate-spin" />
          <ArrowUp v-else :size="19" :stroke-width="2.2" />
        </button>
      </div>
      <p class="mt-2 hidden text-center text-[11px] text-muted sm:block">
        Enter to send · Shift + Enter for a new line
      </p>
    </form>
  </div>
</template>
