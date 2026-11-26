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
      class="brand-focus flex h-9 cursor-pointer list-none items-center gap-2 rounded-lg px-2 text-left text-xs text-muted transition hover:bg-inset [&::-webkit-details-marker]:hidden"
      aria-label="Open account menu"
    >
      <span class="brand-accent flex h-7 w-7 items-center justify-center rounded-lg font-semibold uppercase">
        {{ user.full_name?.charAt(0) || user.username?.charAt(0) || 'U' }}
      </span>
      <span class="hidden max-w-28 truncate font-medium sm:block">{{ user.full_name }}</span>
      <ChevronDown :size="13" class="hidden transition group-open:rotate-180 sm:block" />
    </summary>

    <div class="absolute right-0 top-11 z-50 w-56 overflow-hidden rounded-xl border border-line bg-panel p-1.5 shadow-soft">
      <div class="border-b border-line px-3 py-2.5">
        <p class="truncate text-xs font-semibold text-copy">{{ user.full_name }}</p>
        <p class="monitoring-muted mt-0.5 truncate text-[10px]">@{{ user.username }} · {{ user.role }}</p>
      </div>
      <button
        type="button"
        class="brand-focus mt-1 flex h-9 w-full items-center gap-2.5 rounded-lg px-3 text-xs font-medium text-muted transition hover:bg-inset"
        @click="choose('logout')"
      >
        <LogOut :size="15" />
        Logout
      </button>
    </div>
  </details>
</template>
