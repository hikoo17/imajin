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
import AccountMenu from '../components/AccountMenu.vue'
import AssistantModeSwitch from '../components/AssistantModeSwitch.vue'
import ChatSidebar from '../components/ChatSidebar.vue'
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
  playbackError: { type: String, default: '' },
  transcript: { type: String, default: '' },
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
    return { tone: 'amber', text: 'Akses mikrofon tidak tersedia. Periksa perangkat dan pengaturan privasi browser.' }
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
  <div class="monitoring-shell">
    <Transition name="fade">
      <button
        v-if="mobileSidebarOpen"
        type="button"
        class="navigation-backdrop"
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
      <header class="monitoring-header">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="brand-kicker text-[10px]">Speak</p>
          <p class="mt-0.5 text-sm font-semibold">Hermes conversation</p>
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
          class="brand-focus ml-2 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-muted transition hover:bg-inset hover:text-copy"
          :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
          :title="theme === 'dark' ? 'Light mode' : 'Dark mode'"
          @click="$emit('toggle-theme')"
        >
          <Sun v-if="theme === 'dark'" :size="17" />
          <Moon v-else :size="17" />
        </button>

      </header>

      <AssistantModeSwitch mode="voice" />

      <main class="flex min-h-0 flex-1 flex-col items-center overflow-y-auto px-4 pb-[calc(5.5rem+env(safe-area-inset-bottom))] pt-5 text-center sm:px-8 lg:pb-8">
        <div class="comic-frame comic-paper my-auto flex w-full max-w-xl shrink-0 flex-col items-center px-4 pb-4 pt-5 sm:px-8 sm:pt-6">
          <div class="comic-mic-web relative mb-4 flex h-28 w-28 items-center justify-center sm:h-32 sm:w-32">
            <span
              v-if="isListening || isSpeaking"
              class="call-ring absolute inset-0 rounded-full border border-accent-600/60 dark:border-accent-400/55"
            />
            <span
              v-if="isListening || isSpeaking"
              class="call-ring call-ring-delayed absolute inset-3 rounded-full border border-accent-600/45 dark:border-accent-400/40"
            />
            <div
              class="relative flex h-20 w-20 items-center justify-center rounded-full border-2 shadow-panel transition sm:h-24 sm:w-24"
              :class="
                voiceError
                  ? 'border-red-200 bg-red-50 text-red-600 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300'
                  : isListening
                    ? 'border-brand-500 bg-brand-600 text-white dark:bg-brand-500'
                    : isSpeaking
                      ? 'border-brand-700 bg-brand-700 text-white'
                      : isProcessing
                        ? 'brand-accent border-accent-200 dark:border-accent-400/25'
                         : 'comic-mic-idle'
              "
            >
              <AudioLines v-if="isSpeaking" :size="42" class="voice-audio-icon" :stroke-width="1.5" />
              <Mic v-else-if="isListening" :size="40" :stroke-width="1.6" />
              <LoaderCircle v-else-if="isProcessing" :size="38" class="animate-spin" :stroke-width="1.5" />
              <MicOff v-else-if="callActive && isMuted" :size="38" :stroke-width="1.5" />
              <Mic v-else :size="40" :stroke-width="1.5" />
            </div>
          </div>

          <p class="comic-sticker comic-hermes-sticker inline-flex items-center gap-1.5 px-2.5 py-1 text-[10px] font-extrabold uppercase tracking-[0.12em]">
            <span class="spider-emblem" aria-hidden="true" /> Hermes AI
          </p>
          <h1 class="comic-title mt-2 text-3xl sm:text-4xl">Speak with Hermes</h1>
          <p class="mt-2 text-sm text-muted" aria-live="polite">{{ statusText }}</p>
          <span v-if="callActive" class="mt-1 font-mono text-[11px] text-muted" aria-label="Call duration">{{ formattedDuration }}</span>

          <div v-if="callActive && !voiceError" class="mt-2 flex h-7 items-center justify-center gap-1" aria-hidden="true">
            <span
              v-for="index in 7"
              :key="index"
              class="call-wave-bar w-1 rounded-full bg-accent-600 dark:bg-accent-400"
              :class="(isListening || isSpeaking) ? 'is-active' : ''"
              :style="{ animationDelay: `${index * 70}ms` }"
            />
          </div>

        <dl v-if="callActive && (transcript || lastAssistantMessage)" class="mt-3 w-full space-y-2 text-left text-sm">
          <div v-if="transcript" class="rounded-xl border border-line bg-inset px-3 py-2.5">
            <dt class="text-[10px] font-bold uppercase tracking-wider text-muted">You</dt>
            <dd class="mt-1 max-h-28 overflow-auto whitespace-pre-wrap break-words">{{ transcript }}</dd>
          </div>
          <div v-if="lastAssistantMessage" class="rounded-xl border border-line bg-panel px-3 py-2.5">
            <dt class="text-[10px] font-bold uppercase tracking-wider text-muted">Hermes</dt>
            <dd class="mt-1 max-h-36 overflow-auto whitespace-pre-wrap break-words" aria-live="polite">{{ lastAssistantMessage }}</dd>
          </div>
        </dl>

        <p v-if="callActive && (playbackError || !ttsSupported)" class="mt-3 text-xs text-amber-800 dark:text-amber-300" role="status">
          {{ !ttsSupported ? 'Audio playback is unavailable in this browser. You can still read the reply here.' : 'Audio did not play. Try Replay or read the reply above.' }}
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

        <p v-if="!voiceSupported && !callActive" class="mt-5 max-w-md text-sm text-muted">
          Voice recognition is unavailable in this browser. Use current Chrome or Edge, or return to text chat.
        </p>

        <div
          v-else-if="!callActive && !voiceError"
          class="mt-5 flex max-w-md items-start gap-2.5 rounded-xl border px-3.5 py-3 text-left text-xs leading-5"
          :class="microphoneNotice.tone === 'green'
            ? 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300'
            : microphoneNotice.tone === 'red'
              ? 'border-red-200 bg-red-50 text-red-800 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300'
              : microphoneNotice.tone === 'amber'
                ? 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300'
                : 'border-line bg-panel text-muted'"
          role="status"
        >
          <Mic :size="15" class="mt-0.5 shrink-0" />
          <span>{{ microphoneNotice.text }}</span>
        </div>

        <div class="mt-4 flex min-h-20 items-center justify-center gap-5">
          <button
            v-if="!callActive"
            type="button"
            :disabled="!voiceSupported || microphonePermissionPending || isProcessing"
            class="brand-button inline-flex h-14 items-center gap-2.5 rounded-full px-7 text-sm font-semibold shadow-lift disabled:cursor-not-allowed disabled:shadow-none"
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
                class="monitoring-control inline-flex h-12 w-12 items-center justify-center rounded-full shadow-sm transition hover:bg-inset disabled:cursor-not-allowed disabled:opacity-40"
                :aria-label="isListening ? 'Mute microphone' : isSpeaking ? 'Interrupt and speak' : 'Unmute microphone'"
                @click="$emit('toggle-microphone')"
              >
                <MicOff v-if="isListening" :size="19" />
                <Mic v-else :size="19" />
              </button>
              <span class="text-[10px] text-muted">
                {{ isListening ? 'Mute' : isSpeaking ? 'Interrupt' : 'Speak' }}
              </span>
            </div>

            <div class="flex flex-col items-center gap-2">
              <button
                type="button"
                class="brand-focus inline-flex h-16 w-16 items-center justify-center rounded-full bg-red-600 text-white shadow-lg shadow-red-900/20 transition hover:bg-red-700"
                aria-label="End voice call"
                @click="$emit('end-call')"
              >
                <PhoneOff :size="25" fill="currentColor" />
              </button>
              <span class="text-[10px] text-muted">End</span>
            </div>

            <div class="flex flex-col items-center gap-2">
              <button
                v-if="isSpeaking"
                type="button"
                class="monitoring-control inline-flex h-12 w-12 items-center justify-center rounded-full shadow-sm transition hover:bg-inset"
                aria-label="Stop Hermes audio"
                @click="$emit('stop-speaking')"
              >
                <Square :size="15" fill="currentColor" />
              </button>
              <button
                v-else
                type="button"
                :disabled="!lastAssistantMessage || !ttsSupported || isProcessing"
                class="monitoring-control inline-flex h-12 w-12 items-center justify-center rounded-full shadow-sm transition hover:bg-inset disabled:cursor-not-allowed disabled:opacity-40"
                aria-label="Replay last response"
                @click="$emit('replay')"
              >
                <RotateCcw :size="19" />
              </button>
              <span class="text-[10px] text-muted">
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
