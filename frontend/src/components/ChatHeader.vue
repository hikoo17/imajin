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
    default: 'IMAJIN',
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
  <header class="monitoring-header">
    <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
    <div class="hidden min-w-0 flex-1 lg:block">
      <p class="brand-kicker text-[10px]">Chat</p>
      <h2 class="mt-0.5 truncate text-sm font-semibold">{{ title }}</h2>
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
      class="brand-focus ml-2 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-muted transition hover:bg-inset hover:text-copy"
      :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
      :title="theme === 'dark' ? 'Light mode' : 'Dark mode'"
      @click="$emit('toggle-theme')"
    >
      <Sun v-if="theme === 'dark'" :size="17" />
      <Moon v-else :size="17" />
    </button>
  </header>
</template>
