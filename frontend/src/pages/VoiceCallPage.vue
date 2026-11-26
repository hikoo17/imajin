<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import {
  AudioLines,
  LoaderCircle,
  Mic,
  MicOff,
  Moon,
  Phone,
  PhoneOff,
  RefreshCw,
  RotateCcw,
  Square,
  Sun,
} from '@lucide/vue'
import ChatSidebar from '../components/ChatSidebar.vue'
import AccountMenu from '../components/AccountMenu.vue'
import MobileBrandMark from '../components/MobileBrandMark.vue'
import ModelSelector from '../components/ModelSelector.vue'

const props = defineProps({
  appName: { type: String, default: 'IMAJIN' },
  conversations: { type: Array, default: () => [] },
  activeId: { type: String, default: null },
  theme: { type: String, default: 'dark' },
  sidebarCollapsed: Boolean,
  mobileSidebarOpen: Boolean,
  callActive: Boolean,
  voiceSupported: Boolean,
  microphonePermission: { type: String, default: 'unknown' },
  microphonePermissionPending: Boolean,
  ttsSupported: Boolean,
  isListening: Boolean,
  isProcessing: Boolean,
  isSpeaking: Boolean,
  isMuted: Boolean,
  voiceError: { type: String, default: '' },
  lastAssistantMessage: { type: String, default: '' },
  pendingApproval: { type: Object, default: null },
  currentUser: { type: Object, default: null },
  modelCatalog: { type: Object, default: null },
  modelSelection: { type: Object, default: () => ({ provider: null, model: null }) },
  modelLoading: Boolean,
  modelError: { type: String, default: '' },
})

defineEmits([
  'back',
  'start-call',
  'end-call',
  'toggle-microphone',
  'stop-speaking',
  'retry',
  'replay',
  'approve',
  'new-chat',
  'select-chat',
  'delete-chat',
  'toggle-theme',
  'toggle-sidebar',
  'close-sidebar',
  'open-sidebar',
  'open-devices',
  'open-network',
  'open-vps',
  'open-users',
  'open-security',
  'logout',
  'select-model',
  'refresh-models',
])

const elapsedSeconds = ref(0)
let timer = null

const formattedDuration = computed(() => {
  const minutes = Math.floor(elapsedSeconds.value / 60)
  const seconds = elapsedSeconds.value % 60
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
})

const statusText = computed(() => {
  if (props.microphonePermissionPending) return 'Requesting microphone access...'
  if (props.voiceError) return 'Call needs attention'
  if (!props.callActive) return 'Ready to start'
  if (props.pendingApproval) return 'Waiting for approval'
  if (props.isListening) return 'Listening...'
  if (props.isProcessing) return 'Hermes is thinking...'
  if (props.isSpeaking) return 'Hermes is speaking...'
  if (props.isMuted) return 'Microphone muted'
  return 'Connected'
})

const microphoneNotice = computed(() => {
  if (props.microphonePermission === 'granted') {
    return { tone: 'green', text: 'Izin mikrofon sudah diberikan.' }
  }
  if (props.microphonePermission === 'denied') {
    return { tone: 'red', text: 'Izin mikrofon diblokir. Ubah Microphone menjadi Allow di pengaturan situs browser.' }
  }
  if (props.microphonePermission === 'insecure') {
    return { tone: 'amber', text: 'Mikrofon memerlukan HTTPS atau localhost. Browser tidak dapat memberi izin melalui HTTP biasa.' }
  }
  if (props.microphonePermission === 'unavailable') {
    return { tone: 'amber', text: 'Akses mikrofon tidak tersedia. Periksa perangkat, browser, dan pengaturan privasi Windows.' }
  }
  return { tone: 'neutral', text: 'Tekan tombol mulai, lalu pilih Allow saat browser meminta izin mikrofon.' }
})

function stopTimer() {
  if (timer) window.clearInterval(timer)
  timer = null
}

watch(
  () => props.callActive,
  (active) => {
    stopTimer()
    if (!active) {
      elapsedSeconds.value = 0
      return
    }
    timer = window.setInterval(() => {
      elapsedSeconds.value += 1
    }, 1000)
  },
  { immediate: true },
)

onBeforeUnmount(stopTimer)
</script>

<template>
  <div class="flex h-[100dvh] min-h-[32rem] overflow-hidden bg-canvas text-copy dark:bg-[#341419] dark:text-[#fff7f7]">
    <Transition name="fade">
      <button
        v-if="mobileSidebarOpen"
        type="button"
        class="fixed inset-0 z-40 bg-[#3d1015]/35 backdrop-blur-[1px] lg:hidden"
        aria-label="Close navigation"
        @click="$emit('close-sidebar')"
      />
    </Transition>

    <ChatSidebar
      :conversations="conversations"
      :active-id="activeId"
      :collapsed="sidebarCollapsed"
      :mobile-open="mobileSidebarOpen"
      :theme="theme"
      :app-name="appName"
      :current-user="currentUser"
      active-page="voice"
      @new-chat="$emit('new-chat')"
      @select="$emit('select-chat', $event)"
      @delete="$emit('delete-chat', $event)"
      @toggle-theme="$emit('toggle-theme')"
      @toggle-collapse="$emit('toggle-sidebar')"
      @close-mobile="$emit('close-sidebar')"
      @navigate-chat="$emit('back')"
      @navigate-devices="$emit('open-devices')"
      @navigate-network="$emit('open-network')"
      @navigate-vps="$emit('open-vps')"
      @navigate-users="$emit('open-users')"
      @navigate-security="$emit('open-security', $event)"
      @logout="$emit('logout')"
    />

    <section class="relative flex min-w-0 flex-1 flex-col overflow-hidden">
      <header class="z-10 flex h-[68px] shrink-0 items-center border-b border-line bg-white/95 px-3 backdrop-blur-xl dark:border-[#64252d] dark:bg-[#2b0b0f]/95 sm:px-6 lg:px-8">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-accent-300">Voice</p>
          <p class="mt-0.5 text-sm font-semibold text-copy dark:text-[#fff7f7]">Hermes conversation</p>
        </div>

        <ModelSelector
          :catalog="modelCatalog"
          :selection="modelSelection"
          :loading="modelLoading"
          :disabled="isProcessing"
          :error="modelError"
          @select="$emit('select-model', $event)"
          @refresh="$emit('refresh-models')"
        />
        <AccountMenu :user="currentUser" @manage-users="$emit('open-users')" @logout="$emit('logout')" />
        <button
          type="button"
          class="ml-2 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-muted transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:text-[#dac1c4] dark:hover:bg-brand-600/10 dark:hover:text-[#fbd1d5]"
          :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
          :title="theme === 'dark' ? 'Light mode' : 'Dark mode'"
          @click="$emit('toggle-theme')"
        >
          <Sun v-if="theme === 'dark'" :size="17" />
          <Moon v-else :size="17" />
        </button>

      </header>

      <main class="relative flex min-h-0 flex-1 flex-col items-center justify-start overflow-y-auto px-5 pb-[calc(6rem+env(safe-area-inset-bottom))] pt-8 text-center sm:px-8 lg:justify-center lg:pb-10">
        <div class="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
          <div class="call-ambient absolute left-1/2 top-1/2 h-72 w-72 -translate-x-1/2 -translate-y-1/2 rounded-full bg-brand-100/60 blur-3xl dark:bg-brand-600/5" />
        </div>

        <div class="relative z-10 flex w-full max-w-xl flex-col items-center">
          <div class="relative mb-7 flex h-40 w-40 items-center justify-center sm:h-48 sm:w-48">
            <span
              v-if="isListening || isSpeaking"
              class="call-ring absolute inset-0 rounded-full border border-brand-500/35"
            />
            <span
              v-if="isListening || isSpeaking"
              class="call-ring call-ring-delayed absolute inset-3 rounded-full border border-brand-500/25"
            />
            <div
              class="relative flex h-28 w-28 items-center justify-center rounded-full border shadow-[0_16px_38px_rgba(131,32,43,0.12)] transition sm:h-32 sm:w-32"
              :class="
                voiceError
                  ? 'border-red-200 bg-red-50 text-red-600 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300'
                  : isListening
                    ? 'border-brand-500 bg-brand-600 text-white'
                    : isSpeaking
                      ? 'border-brand-700 bg-brand-700 text-white'
                      : isProcessing
                        ? 'border-[#f5dce0] bg-brand-50 text-brand-700 dark:border-brand-600/30 dark:bg-brand-600/10 dark:text-brand-200'
                        : 'border-[#eadbde] bg-white text-brand-700 dark:border-[#83343e] dark:bg-[#51171d] dark:text-brand-200'
              "
            >
              <AudioLines v-if="isSpeaking" :size="42" class="voice-audio-icon" :stroke-width="1.5" />
              <Mic v-else-if="isListening" :size="40" :stroke-width="1.6" />
              <LoaderCircle v-else-if="isProcessing" :size="38" class="animate-spin" :stroke-width="1.5" />
              <MicOff v-else-if="callActive && isMuted" :size="38" :stroke-width="1.5" />
              <Mic v-else :size="40" :stroke-width="1.5" />
            </div>
          </div>

          <p class="text-[11px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-accent-300">Hermes AI</p>
          <h1 class="mt-2 text-2xl font-semibold tracking-[-0.025em] sm:text-[2rem]">Voice workspace</h1>
          <p class="mt-2 text-sm text-muted dark:text-[#dac1c4]" aria-live="polite">{{ statusText }}</p>

          <div v-if="callActive && !voiceError" class="mt-5 flex h-8 items-center justify-center gap-1" aria-hidden="true">
            <span
              v-for="index in 7"
              :key="index"
              class="call-wave-bar w-1 rounded-full bg-brand-500/70 dark:bg-[#d96875]"
              :class="(isListening || isSpeaking) ? 'is-active' : ''"
              :style="{ animationDelay: `${index * 70}ms` }"
            />
          </div>

        <p v-if="callActive && !ttsSupported && !voiceError" class="mt-3 text-xs text-amber-700 dark:text-amber-300">
          Audio playback is unavailable. Return to text chat to read the response.
        </p>

        <div
          v-if="pendingApproval && callActive && !voiceError"
          class="mt-5 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 shadow-panel dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200"
        >
          <p>Tindakan ini memerlukan persetujuan.</p>
          <div class="mt-3 flex justify-center gap-2">
            <button
              type="button"
              :disabled="pendingApproval.submitting"
              class="rounded-xl bg-amber-800 px-3 py-2 text-xs font-medium text-white hover:bg-amber-700 disabled:cursor-not-allowed disabled:opacity-50"
              @click="$emit('approve', 'once')"
            >
              Izinkan sekali
            </button>
            <button
              type="button"
              :disabled="pendingApproval.submitting"
              class="rounded-xl border border-amber-300 bg-white px-3 py-2 text-xs font-medium text-amber-900 hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-50 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200"
              @click="$emit('approve', 'deny')"
            >
              Tolak
            </button>
          </div>
        </div>

        <div
          v-if="voiceError"
          class="mt-6 w-full rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-800 dark:border-red-950 dark:bg-red-950/30 dark:text-red-300"
          role="alert"
        >
          <p>{{ voiceError }}</p>
          <button
            type="button"
            class="mt-3 inline-flex items-center gap-2 rounded-xl border border-red-200 bg-white px-3 py-2 text-xs font-medium hover:bg-red-100 focus:outline-none focus:ring-2 focus:ring-red-300 dark:border-red-900 dark:bg-red-950/50 dark:hover:bg-red-950"
            @click="$emit('retry')"
          >
            <RefreshCw :size="14" />
            Retry
          </button>
        </div>

        <p v-if="!voiceSupported && !callActive" class="mt-5 max-w-md text-sm text-muted dark:text-[#dac1c4]">
          Voice recognition is unavailable in this browser. Use current Chrome or Edge, or return to text chat.
        </p>

        <div
          v-else-if="!callActive && !voiceError"
          class="mt-5 flex max-w-md items-start gap-2.5 rounded-xl border px-3.5 py-3 text-left text-xs leading-5"
          :class="microphoneNotice.tone === 'green'
            ? 'border-brand-100 bg-brand-50 text-brand-700 dark:border-brand-600/20 dark:bg-brand-600/10 dark:text-[#fbd1d5]'
            : microphoneNotice.tone === 'red'
              ? 'border-red-200 bg-red-50 text-red-800 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300'
              : microphoneNotice.tone === 'amber'
                ? 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300'
                : 'border-line bg-white text-muted dark:border-[#83343e] dark:bg-[#431218] dark:text-[#dcc3c6]'"
          role="status"
        >
          <Mic :size="15" class="mt-0.5 shrink-0" />
          <span>{{ microphoneNotice.text }}</span>
        </div>

        <div class="mt-7 flex min-h-20 items-center justify-center gap-5">
          <button
            v-if="!callActive"
            type="button"
            :disabled="!voiceSupported || microphonePermissionPending"
            class="inline-flex h-14 items-center gap-2.5 rounded-full bg-brand-700 px-7 text-sm font-semibold text-white shadow-lift transition hover:bg-[#6e1823] focus:outline-none focus:ring-2 focus:ring-brand-600/40 focus:ring-offset-4 disabled:cursor-not-allowed disabled:bg-[#ede1e3] disabled:text-[#958286] disabled:shadow-none dark:focus:ring-offset-[#341419] dark:disabled:bg-[#6a2730]"
            @click="$emit('start-call')"
          >
            <LoaderCircle v-if="microphonePermissionPending" :size="20" class="animate-spin" />
            <Phone v-else :size="20" fill="currentColor" />
            {{ microphonePermissionPending ? 'Meminta izin...' : microphonePermission === 'granted' ? 'Start call' : 'Izinkan mic & mulai' }}
          </button>

          <template v-else>
            <div class="flex flex-col items-center gap-2">
              <button
                type="button"
                :disabled="isProcessing"
                class="inline-flex h-12 w-12 items-center justify-center rounded-full border border-[#e8d8db] bg-white text-[#786064] shadow-sm transition hover:border-brand-500 hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 disabled:cursor-not-allowed disabled:opacity-40 dark:border-[#83343e] dark:bg-[#51171d] dark:text-[#e4cdd0] dark:hover:bg-[#5f1b23]"
                :aria-label="isListening ? 'Mute microphone' : isSpeaking ? 'Interrupt and speak' : 'Unmute microphone'"
                @click="$emit('toggle-microphone')"
              >
                <MicOff v-if="isListening" :size="19" />
                <Mic v-else :size="19" />
              </button>
              <span class="text-[10px] text-muted dark:text-[#d8bfc2]">
                {{ isListening ? 'Mute' : isSpeaking ? 'Interrupt' : 'Speak' }}
              </span>
            </div>

            <div class="flex flex-col items-center gap-2">
              <button
                type="button"
                class="inline-flex h-16 w-16 items-center justify-center rounded-full bg-red-600 text-white shadow-lg shadow-red-900/20 transition hover:bg-red-500 focus:outline-none focus:ring-2 focus:ring-red-400 focus:ring-offset-4 dark:focus:ring-offset-zinc-950"
                aria-label="End voice call"
                @click="$emit('end-call')"
              >
                <PhoneOff :size="25" fill="currentColor" />
              </button>
              <span class="text-[10px] text-muted dark:text-[#d8bfc2]">End</span>
            </div>

            <div class="flex flex-col items-center gap-2">
              <button
                v-if="isSpeaking"
                type="button"
                class="inline-flex h-12 w-12 items-center justify-center rounded-full border border-[#e8d8db] bg-white text-[#786064] shadow-sm transition hover:border-brand-500 hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:border-[#83343e] dark:bg-[#51171d] dark:text-[#e4cdd0] dark:hover:bg-[#5f1b23]"
                aria-label="Stop Hermes audio"
                @click="$emit('stop-speaking')"
              >
                <Square :size="15" fill="currentColor" />
              </button>
              <button
                v-else
                type="button"
                :disabled="!lastAssistantMessage || !ttsSupported"
                class="inline-flex h-12 w-12 items-center justify-center rounded-full border border-[#e8d8db] bg-white text-[#786064] shadow-sm transition hover:border-brand-500 hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 disabled:cursor-not-allowed disabled:opacity-40 dark:border-[#83343e] dark:bg-[#51171d] dark:text-[#e4cdd0] dark:hover:bg-[#5f1b23]"
                aria-label="Replay last response"
                @click="$emit('replay')"
              >
                <RotateCcw :size="19" />
              </button>
              <span class="text-[10px] text-muted dark:text-[#d8bfc2]">
                {{ isSpeaking ? 'Stop audio' : 'Replay' }}
              </span>
            </div>
          </template>
        </div>

        </div>
      </main>
    </section>
  </div>
</template>
