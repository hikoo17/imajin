<script setup>
import { ref } from 'vue'
import { ChevronDown, LogOut } from '@lucide/vue'

defineProps({
  user: { type: Object, default: null },
})

const emit = defineEmits(['manage-users', 'logout'])
const details = ref(null)

function choose(eventName) {
  if (details.value) details.value.open = false
  emit(eventName)
}
</script>

<template>
  <details v-if="user" ref="details" class="group relative shrink-0">
    <summary
      class="flex h-9 cursor-pointer list-none items-center gap-2 rounded-lg px-2 text-left text-xs text-muted transition hover:bg-canvas hover:text-copy focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:text-[#dac1c4] dark:hover:bg-[#341419] dark:hover:text-white [&::-webkit-details-marker]:hidden"
      aria-label="Open account menu"
    >
      <span class="flex h-7 w-7 items-center justify-center rounded-lg bg-brand-100 font-semibold uppercase text-brand-700 dark:bg-brand-600/15 dark:text-brand-200">
        {{ user.full_name?.charAt(0) || user.username?.charAt(0) || 'U' }}
      </span>
      <span class="hidden max-w-28 truncate font-medium sm:block">{{ user.full_name }}</span>
      <ChevronDown :size="13" class="hidden transition group-open:rotate-180 sm:block" />
    </summary>

    <div class="absolute right-0 top-11 z-50 w-56 overflow-hidden rounded-xl border border-line bg-white p-1.5 shadow-soft dark:border-[#6f2932] dark:bg-[#431218]">
      <div class="border-b border-line px-3 py-2.5 dark:border-[#6f2932]">
        <p class="truncate text-xs font-semibold text-copy dark:text-[#fff7f7]">{{ user.full_name }}</p>
        <p class="mt-0.5 truncate text-[10px] text-muted dark:text-[#d8bfc2]">@{{ user.username }} · {{ user.role }}</p>
      </div>
      <button
        type="button"
        class="mt-1 flex h-9 w-full items-center gap-2.5 rounded-lg px-3 text-xs font-medium text-[#775f63] transition hover:bg-red-50 hover:text-red-700 dark:text-[#e4cdd0] dark:hover:bg-red-950/25 dark:hover:text-red-300"
        @click="choose('logout')"
      >
        <LogOut :size="15" />
        Logout
      </button>
    </div>
  </details>
</template>
