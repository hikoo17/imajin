<script setup>
import { ref } from 'vue'
import { Cloud, Eye, EyeOff, LoaderCircle, LockKeyhole, Moon, Sun } from '@lucide/vue'

defineProps({
  appName: { type: String, default: 'TI Junior App' },
  theme: { type: String, default: 'light' },
  loading: Boolean,
  error: { type: String, default: '' },
})

const emit = defineEmits(['login', 'toggle-theme'])
const username = ref('')
const password = ref('')
const showPassword = ref(false)

function submit() {
  if (!username.value.trim() || !password.value) return
  emit('login', { username: username.value.trim(), password: password.value })
}
</script>

<template>
  <main class="relative flex min-h-[100dvh] items-center justify-center overflow-y-auto bg-canvas px-4 py-10 text-copy dark:bg-[#0b1210] dark:text-[#edf4f0]">
    <button
      type="button"
      class="absolute right-5 top-5 inline-flex h-10 w-10 items-center justify-center rounded-xl border border-line bg-white text-muted shadow-sm transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:border-[#293b32] dark:bg-[#111c17] dark:text-[#91a49a]"
      :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
      @click="$emit('toggle-theme')"
    >
      <Sun v-if="theme === 'dark'" :size="18" />
      <Moon v-else :size="18" />
    </button>

    <section class="w-full max-w-sm overflow-hidden rounded-[20px] border border-line bg-white shadow-panel dark:border-[#293b32] dark:bg-[#111c17]">
      <div class="px-5 pb-6 pt-6 text-center sm:px-6 sm:pt-7">
        <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-xl bg-brand-600 text-white shadow-lift">
          <Cloud :size="24" :stroke-width="1.8" />
        </div>
        <p class="mt-4 text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#7ec9ad]">Monitoring System</p>
        <h1 class="mt-2 text-2xl font-semibold tracking-[-0.025em]">Welcome back</h1>
        <p class="mt-2 text-sm text-muted dark:text-[#91a49a]">Sign in to {{ appName }}</p>
      </div>

      <form class="p-5 pt-0 sm:p-6 sm:pt-0" @submit.prevent="submit">
        <div>
          <label for="login-username" class="text-xs font-semibold text-[#46544d] dark:text-[#cbd8d1]">Username</label>
          <input
            id="login-username"
            v-model="username"
            type="text"
            autocomplete="username"
            required
            maxlength="64"
            class="mt-2 h-11 w-full rounded-xl border border-[#d9e4de] bg-white px-3.5 text-sm text-copy outline-none transition placeholder:text-[#98a49e] focus:border-brand-600 focus:ring-4 focus:ring-brand-600/10 dark:border-[#304239] dark:bg-[#14201b] dark:text-[#edf4f0]"
            placeholder="Enter your username"
          />
        </div>

        <div class="mt-4">
          <label for="login-password" class="text-xs font-semibold text-[#46544d] dark:text-[#cbd8d1]">Password</label>
          <div class="relative mt-2">
            <input
              id="login-password"
              v-model="password"
              :type="showPassword ? 'text' : 'password'"
              autocomplete="current-password"
              required
              maxlength="128"
              class="h-11 w-full rounded-xl border border-[#d9e4de] bg-white px-3.5 pr-11 text-sm text-copy outline-none transition placeholder:text-[#98a49e] focus:border-brand-600 focus:ring-4 focus:ring-brand-600/10 dark:border-[#304239] dark:bg-[#14201b] dark:text-[#edf4f0]"
              placeholder="Enter your password"
            />
            <button
              type="button"
              class="absolute right-1.5 top-1.5 inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted hover:bg-canvas hover:text-copy dark:hover:bg-[#1a2821] dark:hover:text-white"
              :aria-label="showPassword ? 'Hide password' : 'Show password'"
              @click="showPassword = !showPassword"
            >
              <EyeOff v-if="showPassword" :size="16" />
              <Eye v-else :size="16" />
            </button>
          </div>
        </div>

        <div v-if="error" class="mt-4 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs leading-5 text-red-700 dark:border-red-900 dark:bg-red-950/25 dark:text-red-300" role="alert">
          {{ error }}
        </div>

        <button
          type="submit"
          :disabled="loading || !username.trim() || !password"
          class="mt-5 inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-brand-700 text-sm font-semibold text-white shadow-lift transition hover:bg-[#0e6044] focus:outline-none focus:ring-2 focus:ring-brand-600/40 focus:ring-offset-2 disabled:cursor-not-allowed disabled:bg-[#dfe7e2] disabled:text-[#7d8c84] disabled:shadow-none dark:focus:ring-offset-[#111c17]"
        >
          <LoaderCircle v-if="loading" :size="17" class="animate-spin" />
          <LockKeyhole v-else :size="17" />
          {{ loading ? 'Signing in...' : 'Sign in' }}
        </button>
      </form>
    </section>
  </main>
</template>
