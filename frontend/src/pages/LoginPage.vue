<script setup>
import { ref, watch } from 'vue'
import { Eye, EyeOff, Moon, Sun } from '@lucide/vue'
import imajinLogo from '@imajin-logo'
import comicBackground from '../assets/comic-bg.webp'
import spiderStamp from '../assets/spider-mask-stamp.svg'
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
    class="login-page relative flex h-full max-w-[100dvw] flex-col overflow-y-auto overscroll-y-none bg-brand-950 bg-cover bg-center bg-no-repeat text-copy"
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
      class="login-card relative m-auto w-full max-w-sm shrink-0 rounded-2xl border-2 bg-panel/50 px-6 py-8 text-ink-950 sm:px-8 dark:text-copy"
      aria-labelledby="login-heading"
    >
      <img :src="spiderStamp" alt="" width="96" height="96" class="login-stamp spider-stamp absolute" />
      <div class="text-center">
        <img
          :src="imajinLogo"
          :alt="`${appName} logo`"
          width="397"
          height="132"
          class="mx-auto block h-auto w-52 max-w-full object-contain"
        />
        <h1 id="login-heading" class="mt-5 text-xl font-semibold tracking-[-0.02em]">Good to see you again!</h1>
        <p class="mt-2 text-sm">Please enter your details.</p>
      </div>

      <form class="mt-7" novalidate @submit.prevent="submit">
        <div>
          <label for="login-username" class="text-xs font-semibold">Username</label>
          <input
            id="login-username"
            ref="usernameInput"
            v-model="username"
            type="text"
            autocomplete="username"
            required
            maxlength="64"
            class="login-input brand-focus mt-2 h-11 w-full rounded-xl border border-line-strong bg-canvas px-3.5 text-sm placeholder:text-muted"
            placeholder="Your username"
          />
        </div>

        <div class="mt-4">
          <label for="login-password" class="text-xs font-semibold">Password</label>
          <div class="relative mt-2">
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
              class="brand-focus absolute right-1.5 top-1/2 inline-flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-lg text-muted transition hover:bg-inset hover:text-copy"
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
          class="brand-button mt-5 inline-flex h-11 w-full items-center justify-center rounded-xl text-sm font-semibold disabled:cursor-wait"
        >
          {{ loading ? 'Signing in...' : 'Sign in' }}
        </button>

        <p class="mt-6 border-t border-line pt-5 text-center text-xs">
          Having trouble signing in?
          <a
            href="https://mail.google.com/mail/?view=cm&amp;fs=1&amp;to=keyzazakiarkana08%40gmail.com"
            target="_blank"
            rel="noopener noreferrer"
            aria-label="Contact administrator in Gmail (opens in a new tab)"
            class="brand-focus rounded-sm font-semibold text-brand-950 underline underline-offset-2 dark:text-brand-200"
          >Contact administrator.</a>
        </p>
      </form>
    </section>
  </main>
</template>

<style scoped>
.login-page {
  --login-theme-top: max(1.5rem, env(safe-area-inset-top));
  isolation: isolate;
  /* On narrow screens, leave room for the theme button above the card. */
  padding-block: calc(var(--login-theme-top) + 3.5rem) max(2rem, env(safe-area-inset-bottom));
  padding-inline: max(1rem, env(safe-area-inset-left)) max(1rem, env(safe-area-inset-right));
}

.login-page::before,
.login-page::after {
  content: '';
  position: absolute;
  z-index: -1;
  width: min(35vw, 22rem);
  aspect-ratio: 1;
  pointer-events: none;
}

.login-page::before {
  inset: 0 auto auto 0;
  background-color: #d1e0ff;
  mask: var(--spider-web-art) right bottom / 200% no-repeat;
  opacity: 0.58;
}

.login-page::after {
  inset: auto 0 0 auto;
  background-color: #fff4df;
  mask: var(--spider-web-art) left top / 200% no-repeat;
  opacity: 0.43;
}

.login-theme {
  z-index: 1;
  top: var(--login-theme-top);
  right: max(1.5rem, env(safe-area-inset-right));
}

.login-card {
  border-color: var(--spider-ink);
  background-image: var(--spider-ribbon);
  background-position: top;
  background-repeat: no-repeat;
  background-size: 100% 4px;
  box-shadow: 5px 6px 0 var(--spider-blue), 0 12px 36px rgb(16 26 49 / 0.3);
}

.login-stamp {
  top: 0;
  right: 0.75rem;
  width: clamp(2.625rem, 10vw, 3.75rem);
  transform: translateY(-35%) rotate(9deg);
}

@media (min-width: 40rem) {
  .login-page {
    padding-block: var(--login-theme-top) max(1.5rem, env(safe-area-inset-bottom));
  }
}

@media (pointer: coarse) {
  /* Keep touch browsers from zooming the page when an input is focused. */
  .login-input {
    font-size: 1rem;
  }
}
</style>
