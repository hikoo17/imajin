<script setup>
import { ref, watch } from 'vue'
import { Eye, EyeOff, Moon, Sun } from '@lucide/vue'
import imajinLogo from '@imajin-logo'
import comicBackground from '../assets/comic-bg.webp'
import { showAlert } from '../utils/sweetAlert'

const props = defineProps({
  appName: { type: String, default: 'IMAJIN' },
  theme: { type: String, default: 'light' },
  loading: Boolean,
  error: { type: String, default: '' },
})

const emit = defineEmits(['login', 'toggle-theme'])
const username = ref('')
const password = ref('')
const usernameInput = ref(null)
const passwordInput = ref(null)
const showPassword = ref(false)

async function showInvalidInput(text, input) {
  await showAlert({
    icon: 'warning',
    title: 'Check your sign-in details',
    text,
    returnFocus: false,
  })
  input.value?.focus()
}

function submit() {
  if (props.loading) return

  const name = username.value.trim()
  if (!name) return showInvalidInput('Enter your username.', usernameInput)
  if (!/^[A-Za-z0-9._-]{3,64}$/.test(name)) {
    return showInvalidInput('Use 3–64 letters, numbers, dots, underscores, or hyphens for your username.', usernameInput)
  }
  if (!password.value) return showInvalidInput('Enter your password.', passwordInput)

  emit('login', { username: name, password: password.value })
}

watch(() => props.error, (error) => {
  if (!error) return
  return showAlert({ icon: 'error', title: 'Sign-in problem', text: error })
}, { immediate: true })
</script>

<template>
  <main
    class="login-page relative flex h-full overflow-y-auto overscroll-y-none bg-brand-950 bg-cover bg-center bg-no-repeat text-copy"
    :style="{ backgroundImage: `url(${comicBackground})` }"
  >
    <button
      type="button"
      class="login-theme brand-focus absolute inline-flex h-10 w-10 items-center justify-center rounded-xl border border-line bg-panel text-muted shadow-sm transition hover:bg-inset hover:text-copy"
      :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
      @click="$emit('toggle-theme')"
    >
      <Sun v-if="theme === 'dark'" :size="18" />
      <Moon v-else :size="18" />
    </button>

    <section
      class="login-card m-auto w-full max-w-sm rounded-2xl border border-t-4 border-line border-t-accent-400 bg-panel/60 p-6 shadow-soft backdrop-blur-[1px] sm:p-8"
      aria-labelledby="login-heading"
    >
      <div class="text-center">
        <img
          :src="imajinLogo"
          :alt="`${appName} logo`"
          width="397"
          height="132"
          class="login-logo mx-auto block h-auto w-52 max-w-full object-contain"
        />
        <h1 id="login-heading" class="login-heading mt-5 text-xl font-semibold tracking-[-0.02em]">Good to see you again!</h1>
        <p class="login-subtitle mt-2 text-sm text-copy dark:text-muted">Please enter your details.</p>
      </div>

      <form class="login-form mt-7" novalidate @submit.prevent="submit">
        <div class="login-field">
          <label for="login-username" class="text-xs font-semibold">Username</label>
          <input
            id="login-username"
            ref="usernameInput"
            v-model="username"
            type="text"
            autocomplete="username"
            required
            maxlength="64"
            class="login-input login-field-control brand-focus mt-2 h-11 w-full rounded-xl border border-line-strong bg-canvas px-3.5 text-sm placeholder:text-muted"
            placeholder="Your username"
          />
        </div>

        <div class="login-field mt-4">
          <label for="login-password" class="text-xs font-semibold">Password</label>
          <div class="login-field-control relative mt-2">
            <input
              id="login-password"
              ref="passwordInput"
              v-model="password"
              :type="showPassword ? 'text' : 'password'"
              autocomplete="current-password"
              required
              maxlength="128"
              class="login-input brand-focus h-11 w-full rounded-xl border border-line-strong bg-canvas px-3.5 pr-11 text-sm placeholder:text-muted"
              placeholder="••••••••"
            />
            <button
              type="button"
              class="login-password-toggle brand-focus absolute right-1.5 top-1/2 inline-flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-lg text-muted transition hover:bg-inset hover:text-copy"
              :aria-label="showPassword ? 'Hide password' : 'Show password'"
              @click="showPassword = !showPassword"
            >
              <EyeOff v-if="showPassword" :size="16" />
              <Eye v-else :size="16" />
            </button>
          </div>
        </div>

        <button
          type="submit"
          :disabled="loading"
          class="login-submit brand-button mt-5 inline-flex h-11 w-full items-center justify-center rounded-xl text-sm font-semibold disabled:cursor-wait"
        >
          {{ loading ? 'Signing in...' : 'Sign in' }}
        </button>

        <p class="login-help mt-6 border-t border-line pt-5 text-center text-xs text-copy dark:text-muted">
          Having trouble signing in?
          <span class="font-semibold text-brand-900 dark:text-brand-300">Contact administrator.</span>
        </p>
      </form>
    </section>
  </main>
</template>

<style scoped>
.login-page {
  --login-top: 5rem;
  --login-bottom: 2rem;
  --login-theme-inset: 1.5rem;
  --login-padding-top: max(var(--login-top), env(safe-area-inset-top));
  --login-padding-bottom: max(var(--login-bottom), env(safe-area-inset-bottom));
  padding-block: var(--login-padding-top) var(--login-padding-bottom);
  padding-inline: max(1rem, env(safe-area-inset-left)) max(1rem, env(safe-area-inset-right));
}

.login-theme {
  top: max(var(--login-theme-inset), env(safe-area-inset-top));
  right: max(1rem, var(--login-theme-inset), env(safe-area-inset-right));
}

@media (min-width: 40rem) {
  .login-page {
    --login-top: 4rem;
    --login-bottom: 4rem;
  }
}

@media (pointer: coarse) {
  /* Keep touch browsers from zooming the page when an input is focused. */
  .login-input {
    font-size: 1rem;
  }
}

@media (max-height: 42rem) {
  .login-page {
    --login-top: 0.375rem;
    --login-bottom: 0.375rem;
    --login-theme-inset: clamp(0.625rem, 2.8dvh, 1rem);
  }
}

@media (max-width: 34rem) and (max-height: 42rem) {
  .login-page {
    --login-top: calc(max(var(--login-theme-inset), env(safe-area-inset-top)) + 2.875rem);
  }
}

@media (max-height: 38rem) {
  /* Keep the original stack; spend less of a short screen on vertical spacing. */
  .login-card {
    --login-room: calc(100dvh - var(--login-padding-top) - var(--login-padding-bottom));
    --login-gap: clamp(0.125rem, calc((var(--login-room) - 13rem) * 0.035), 0.5rem);
    --login-control: clamp(1.875rem, calc(var(--login-room) * 0.13), 2.75rem);
    padding-block: var(--login-gap);
    padding-inline: clamp(0.75rem, 4vw, 1.5rem);
  }

  .login-logo {
    width: clamp(3.75rem, calc(var(--login-room) * 0.34), 13rem);
  }

  .login-heading {
    margin-top: var(--login-gap);
    font-size: clamp(1rem, calc(var(--login-room) * 0.04), 1.25rem);
    line-height: 1.2;
  }

  .login-subtitle {
    line-height: 1rem;
  }

  .login-form {
    margin-top: calc(var(--login-gap) * 2);
  }

  .login-field label,
  .login-input {
    display: block;
  }

  .login-subtitle,
  .login-field-control {
    margin-top: calc(var(--login-gap) / 2);
  }

  .login-field + .login-field,
  .login-submit,
  .login-help {
    margin-top: var(--login-gap);
  }

  .login-input,
  .login-submit {
    height: var(--login-control);
  }

  .login-submit {
    display: flex;
  }

  .login-password-toggle {
    height: min(2rem, var(--login-control));
  }

  .login-help {
    padding-top: var(--login-gap);
  }
}

@media (max-width: 34rem) and (max-height: 20rem) {
  .login-page {
    --login-top: calc(max(var(--login-theme-inset), env(safe-area-inset-top)) + 2.25rem);
  }

  .login-theme {
    width: 2rem;
    height: 2rem;
  }
}

@media (max-height: 15rem), (max-width: 34rem) and (max-height: 19rem) {
  .login-subtitle {
    display: none;
  }
}
</style>
