<script setup>
import { ref } from 'vue'
import { Eye, EyeOff, Moon, Sun } from '@lucide/vue'
import imajinLogo from '@imajin-logo'
import imajinBackground from '../assets/imajin-background.png'

defineProps({
  appName: { type: String, default: 'IMAJIN' },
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
  <main
    class="relative flex min-h-[100dvh] items-center justify-center overflow-y-auto bg-copy bg-cover bg-center bg-no-repeat px-4 py-10 text-copy dark:text-[#fff7f7]"
    :style="{ backgroundImage: `url(${imajinBackground})` }"
  >
    <button
      type="button"
      class="absolute right-5 top-5 inline-flex h-10 w-10 items-center justify-center rounded-xl border border-line bg-white text-muted shadow-sm transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:border-[#6f2932] dark:bg-[#431218] dark:text-[#dfc7ca]"
      :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
      @click="$emit('toggle-theme')"
    >
      <Sun v-if="theme === 'dark'" :size="18" />
      <Moon v-else :size="18" />
    </button>

    <section class="w-full max-w-sm rounded-2xl border border-[#e5e7eb] bg-white p-6 text-copy shadow-panel sm:p-8">
      <div class="text-center">
        <img
          :src="imajinLogo"
          :alt="`${appName} logo`"
          class="mx-auto block h-auto w-52 max-w-full object-contain drop-shadow-[0_8px_18px_rgba(52,20,25,0.18)]"
        />
        <h1 class="mt-5 text-xl font-semibold tracking-[-0.02em] text-copy">Good to see you again!</h1>
        <p class="mt-2 text-sm text-[#6b7280]">Please enter your details.</p>
      </div>

      <form class="mt-7" @submit.prevent="submit">
        <div>
          <label for="login-username" class="text-xs font-semibold text-[#374151]">Username</label>
          <input
            id="login-username"
            v-model="username"
            type="text"
            autocomplete="username"
            required
            maxlength="64"
            class="mt-2 h-11 w-full rounded-xl border border-[#d1d5db] bg-[#f9fafb] px-3.5 text-sm text-copy outline-none transition placeholder:text-[#9ca3af] focus:border-brand-600 focus:bg-white focus:ring-4 focus:ring-brand-600/10"
            placeholder="Your username"
          />
        </div>

        <div class="mt-4">
          <label for="login-password" class="text-xs font-semibold text-[#374151]">Password</label>
          <div class="relative mt-2">
            <input
              id="login-password"
              v-model="password"
              :type="showPassword ? 'text' : 'password'"
              autocomplete="current-password"
              required
              maxlength="128"
              class="h-11 w-full rounded-xl border border-[#d1d5db] bg-[#f9fafb] px-3.5 pr-11 text-sm text-copy outline-none transition placeholder:text-[#9ca3af] focus:border-brand-600 focus:bg-white focus:ring-4 focus:ring-brand-600/10"
              placeholder="••••••••"
            />
            <button
              type="button"
              class="absolute right-1.5 top-1.5 inline-flex h-8 w-8 items-center justify-center rounded-lg text-[#6b7280] transition hover:bg-[#f3f4f6] hover:text-copy"
              :aria-label="showPassword ? 'Hide password' : 'Show password'"
              @click="showPassword = !showPassword"
            >
              <EyeOff v-if="showPassword" :size="16" />
              <Eye v-else :size="16" />
            </button>
          </div>
        </div>

        <div v-if="error" class="mt-4 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs leading-5 text-red-700" role="alert">
          {{ error }}
        </div>

        <button
          type="submit"
          :disabled="loading"
          class="mt-5 inline-flex h-11 w-full items-center justify-center rounded-xl bg-brand-600 text-sm font-semibold text-white shadow-lift transition hover:bg-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/35 focus:ring-offset-2 disabled:cursor-wait disabled:opacity-100"
        >
          {{ loading ? 'Signing in...' : 'Sign in' }}
        </button>

        <div class="mt-6 border-t border-[#e5e7eb]" aria-hidden="true" />
        <p class="mt-5 text-center text-xs text-[#6b7280]">
          Having trouble signing in?
          <span class="font-semibold text-brand-600">Contact administrator.</span>
        </p>
      </form>
    </section>
  </main>
</template>
