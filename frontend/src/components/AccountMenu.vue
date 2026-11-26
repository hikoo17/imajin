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
      class="monitoring-muted flex h-9 cursor-pointer list-none items-center gap-2 rounded-lg px-2 text-left text-xs transition hover:bg-slate-100 focus-visible:ring-2 focus-visible:ring-sky-500/50 dark:hover:bg-slate-800 [&::-webkit-details-marker]:hidden"
      aria-label="Open account menu"
    >
      <span class="flex h-7 w-7 items-center justify-center rounded-lg bg-slate-100 font-semibold uppercase text-slate-700 dark:bg-slate-800 dark:text-slate-200">
        {{ user.full_name?.charAt(0) || user.username?.charAt(0) || 'U' }}
      </span>
      <span class="hidden max-w-28 truncate font-medium sm:block">{{ user.full_name }}</span>
      <ChevronDown :size="13" class="hidden transition group-open:rotate-180 sm:block" />
    </summary>

    <div class="absolute right-0 top-11 z-50 w-56 overflow-hidden rounded-xl border border-slate-200 bg-white p-1.5 shadow-soft dark:border-slate-800 dark:bg-slate-900">
      <div class="border-b border-slate-200 px-3 py-2.5 dark:border-slate-800">
        <p class="truncate text-xs font-semibold text-slate-900 dark:text-slate-100">{{ user.full_name }}</p>
        <p class="monitoring-muted mt-0.5 truncate text-[10px]">@{{ user.username }} · {{ user.role }}</p>
      </div>
      <button
        type="button"
        class="monitoring-muted mt-1 flex h-9 w-full items-center gap-2.5 rounded-lg px-3 text-xs font-medium transition hover:bg-slate-100 dark:hover:bg-slate-800"
        @click="choose('logout')"
      >
        <LogOut :size="15" />
        Logout
      </button>
    </div>
  </details>
</template>
