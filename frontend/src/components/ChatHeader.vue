<script setup>
import { Moon, Sun } from '@lucide/vue'
import AccountMenu from './AccountMenu.vue'
import MobileBrandMark from './MobileBrandMark.vue'
import ModelSelector from './ModelSelector.vue'

defineProps({
  title: {
    type: String,
    default: 'New chat',
  },
  appName: {
    type: String,
    default: 'TI Junior App',
  },
  theme: {
    type: String,
    default: 'light',
  },
  currentUser: {
    type: Object,
    default: null,
  },
  modelCatalog: { type: Object, default: null },
  modelSelection: { type: Object, default: () => ({ provider: null, model: null }) },
  modelLoading: Boolean,
  modelDisabled: Boolean,
  modelError: { type: String, default: '' },
})

defineEmits([
  'open-sidebar',
  'open-voice',
  'toggle-theme',
  'open-users',
  'logout',
  'select-model',
  'refresh-models',
])
</script>

<template>
  <header
    class="flex h-[68px] shrink-0 items-center border-b border-line bg-white/95 px-3 backdrop-blur-xl dark:border-[#24352d] dark:bg-[#0d1612]/95 sm:px-6 lg:px-8"
  >
    <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
    <div class="hidden min-w-0 flex-1 lg:block">
      <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#7ec9ad]">Chat</p>
      <h2 class="mt-0.5 truncate text-sm font-semibold text-copy dark:text-[#edf4f0]">{{ title }}</h2>
    </div>
    <ModelSelector
      :catalog="modelCatalog"
      :selection="modelSelection"
      :loading="modelLoading"
      :disabled="modelDisabled"
      :error="modelError"
      @select="$emit('select-model', $event)"
      @refresh="$emit('refresh-models')"
    />
    <AccountMenu :user="currentUser" @manage-users="$emit('open-users')" @logout="$emit('logout')" />
    <button
      type="button"
      class="ml-2 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-muted transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:text-[#8ea097] dark:hover:bg-brand-600/10 dark:hover:text-[#9edbc4]"
      :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
      :title="theme === 'dark' ? 'Light mode' : 'Dark mode'"
      @click="$emit('toggle-theme')"
    >
      <Sun v-if="theme === 'dark'" :size="17" />
      <Moon v-else :size="17" />
    </button>
  </header>
</template>
