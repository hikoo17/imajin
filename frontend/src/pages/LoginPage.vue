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
    class="relative flex h-full overflow-y-auto bg-brand-950 bg-cover bg-center bg-no-repeat px-4 pb-8 pt-20 text-copy sm:py-16"
    :style="{ backgroundImage: `url(${imajinBackground})` }"
  >
    <button
      type="button"
      class="absolute right-5 top-5 inline-flex h-10 w-10 items-center justify-center rounded-xl border border-line bg-panel text-muted shadow-sm transition hover:bg-inset hover:text-copy focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-400"
      :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
      @click="$emit('toggle-theme')"
    >
      <Sun v-if="theme === 'dark'" :size="18" />
      <Moon v-else :size="18" />
    </button>

    <section class="m-auto w-full max-w-sm rounded-2xl border border-t-4 border-line border-t-accent-400 bg-panel p-6 shadow-soft sm:p-8">
      <div class="text-center">
        <img
          :src="imajinLogo"
          :alt="`${appName} logo`"
          class="mx-auto block h-auto w-52 max-w-full object-contain"
        />
        <h1 class="mt-5 text-xl font-semibold tracking-[-0.02em] text-copy">Good to see you again!</h1>
        <p class="mt-2 text-sm text-muted">Please enter your details.</p>
      </div>

      <form class="mt-7" @submit.prevent="submit">
        <div>
          <label for="login-username" class="text-xs font-semibold">Username</label>
          <input
            id="login-username"
            v-model="username"
            type="text"
            autocomplete="username"
            required
            maxlength="64"
            class="brand-focus mt-2 h-11 w-full rounded-xl border border-line-strong bg-canvas px-3.5 text-sm placeholder:text-muted"
            placeholder="Your username"
          />
        </div>

        <div class="mt-4">
          <label for="login-password" class="text-xs font-semibold">Password</label>
          <div class="relative mt-2">
            <input
              id="login-password"
              v-model="password"
              :type="showPassword ? 'text' : 'password'"
              autocomplete="current-password"
              required
              maxlength="128"
              class="brand-focus h-11 w-full rounded-xl border border-line-strong bg-canvas px-3.5 pr-11 text-sm placeholder:text-muted"
              placeholder="••••••••"
            />
            <button
              type="button"
              class="brand-focus absolute right-1.5 top-1.5 inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted transition hover:bg-inset hover:text-copy"
              :aria-label="showPassword ? 'Hide password' : 'Show password'"
              @click="showPassword = !showPassword"
            >
              <EyeOff v-if="showPassword" :size="16" />
              <Eye v-else :size="16" />
            </button>
          </div>
        </div>

        <div v-if="error" class="mt-4 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs leading-5 text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300" role="alert">
          {{ error }}
        </div>

        <button
          type="submit"
          :disabled="loading"
          class="brand-button mt-5 inline-flex h-11 w-full items-center justify-center rounded-xl text-sm font-semibold disabled:cursor-wait"
        >
          {{ loading ? 'Signing in...' : 'Sign in' }}
        </button>

        <div class="mt-6 border-t border-line" aria-hidden="true" />
        <p class="mt-5 text-center text-xs text-muted">
          Having trouble signing in?
          <span class="font-semibold text-brand-700 dark:text-brand-300">Contact administrator.</span>
        </p>
      </form>
    </section>
  </main>
</template>
