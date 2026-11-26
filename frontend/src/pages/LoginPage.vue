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
    class="login-page flex h-full overflow-y-auto overscroll-y-none bg-brand-950 bg-cover bg-center bg-no-repeat text-copy"
    :style="{ backgroundImage: `url(${imajinBackground})` }"
  >
    <section
      class="login-card m-auto grid w-full max-w-sm rounded-2xl border border-t-4 border-line border-t-accent-400 bg-panel shadow-soft"
      aria-labelledby="login-heading"
    >
      <div class="login-intro grid grid-cols-[2.5rem_minmax(0,1fr)_2.5rem] items-center gap-x-1 text-center">
        <button
          type="button"
          class="login-theme brand-focus col-start-3 row-start-1 inline-flex h-10 w-10 items-center justify-center rounded-xl border border-line text-muted transition hover:bg-inset hover:text-copy"
          :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
          @click="$emit('toggle-theme')"
        >
          <Sun v-if="theme === 'dark'" :size="18" />
          <Moon v-else :size="18" />
        </button>
        <img
          :src="imajinLogo"
          :alt="`${appName} logo`"
          width="397"
          height="132"
          class="login-logo col-start-2 row-start-1 mx-auto block h-auto max-w-full"
        />
        <h1 id="login-heading" class="login-heading col-span-full mt-2 text-xl font-semibold leading-tight tracking-[-0.02em]">Good to see you again!</h1>
        <p class="login-subtitle col-span-full mt-1 text-sm text-muted">Please enter your details.</p>
      </div>

      <form class="login-form grid min-w-0" @submit.prevent="submit">
        <div class="login-field grid gap-1">
          <label for="login-username" class="text-xs font-semibold">Username</label>
          <input
            id="login-username"
            v-model="username"
            type="text"
            autocomplete="username"
            required
            maxlength="64"
            class="brand-focus h-11 w-full rounded-xl border border-line-strong bg-canvas px-3.5 text-base placeholder:text-muted"
            placeholder="Your username"
          />
        </div>

        <div class="login-field grid gap-1">
          <label for="login-password" class="text-xs font-semibold">Password</label>
          <div class="relative">
            <input
              id="login-password"
              v-model="password"
              :type="showPassword ? 'text' : 'password'"
              autocomplete="current-password"
              required
              maxlength="128"
              class="brand-focus h-11 w-full rounded-xl border border-line-strong bg-canvas px-3.5 pr-11 text-base placeholder:text-muted"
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

        <p v-if="error" class="login-error break-words rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs leading-4 text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300" role="alert">
          {{ error }}
        </p>

        <button
          type="submit"
          :disabled="loading"
          class="brand-button inline-flex h-11 w-full items-center justify-center rounded-xl text-sm font-semibold disabled:cursor-wait"
        >
          {{ loading ? 'Signing in...' : 'Sign in' }}
        </button>
      </form>

      <p class="login-help border-t border-line text-center text-xs text-muted">
        Having trouble signing in?
        <span class="font-semibold text-brand-700 dark:text-brand-300">Contact administrator.</span>
      </p>
    </section>
  </main>
</template>

<style scoped>
.login-page {
  /* Allow page overflow only as a fallback for extreme zoom or very short viewports. */
  --login-inset: clamp(0.5rem, 2dvh, 1rem);
  padding-block: max(var(--login-inset), env(safe-area-inset-top)) max(var(--login-inset), env(safe-area-inset-bottom));
  padding-inline: max(1rem, env(safe-area-inset-left)) max(1rem, env(safe-area-inset-right));
}

.login-card {
  grid-template-areas: 'intro' 'form' 'help';
  gap: clamp(0.75rem, 2.8dvh, 1.5rem);
  padding: clamp(0.75rem, 3.25dvh, 2rem) clamp(1rem, 5vw, 2rem);
}

.login-intro {
  grid-area: intro;
}

.login-logo {
  width: clamp(8rem, 26dvh, 13rem);
}

.login-form {
  grid-area: form;
  gap: clamp(0.5rem, 1.8dvh, 1.25rem);
}

.login-help {
  grid-area: help;
  padding-top: clamp(0.375rem, 1.5dvh, 1rem);
}

@media (max-height: 30rem) {
  .login-card {
    gap: 0.5rem 1rem;
    padding: 0.75rem clamp(0.75rem, 3vw, 1.5rem);
  }

  .login-subtitle {
    display: none;
  }
}

@media (min-width: 28rem) and (max-height: 30rem) {
  .login-card {
    max-width: 36rem;
    grid-template-areas: 'intro form' 'help form';
    grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
    align-items: center;
  }

  .login-intro {
    grid-template-columns: minmax(0, 1fr) 2.5rem;
  }

  .login-logo {
    grid-column: 1;
  }

  .login-theme {
    grid-column: 2;
  }
}

@media (max-height: 28rem) {
  .login-card {
    row-gap: 0.375rem;
    padding-block: 0.5rem;
  }

  .login-form {
    gap: 0.375rem;
  }

  .login-field {
    grid-template-columns: 4.25rem minmax(0, 1fr);
    align-items: center;
    column-gap: 0.5rem;
  }

  .login-error {
    padding-block: 0.25rem;
  }

  .login-help {
    padding-top: 0.25rem;
  }
}

@media (width < 28rem) and (max-height: 28rem) {
  .login-intro {
    grid-template-columns: clamp(3.5rem, 20vw, 5rem) minmax(0, 1fr) 2.5rem;
    column-gap: 0.5rem;
  }

  .login-logo {
    grid-column: 1;
  }

  .login-heading {
    grid-area: 1 / 2;
    margin-top: 0;
    font-size: 1rem;
  }
}
</style>
