<script setup>
import { computed } from 'vue'
import {
  AlertCircle,
  BellRing,
  CheckCircle2,
  Lightbulb,
  LoaderCircle,
  MapPin,
  Moon,
  RotateCcw,
  Sun,
  Volume2,
  Wifi,
  WifiOff,
} from '@lucide/vue'
import ChatSidebar from '../components/ChatSidebar.vue'
import AccountMenu from '../components/AccountMenu.vue'
import MobileBrandMark from '../components/MobileBrandMark.vue'

const props = defineProps({
  conversations: { type: Array, default: () => [] },
  activeId: { type: String, default: null },
  appName: { type: String, default: 'TI Junior App' },
  theme: { type: String, default: 'dark' },
  sidebarCollapsed: Boolean,
  mobileSidebarOpen: Boolean,
  status: { type: Object, required: true },
  deviceOnline: Boolean,
  resetPending: Boolean,
  socketState: { type: String, default: 'disconnected' },
  error: { type: String, default: '' },
  currentUser: { type: Object, default: null },
})

defineEmits([
  'open-sidebar',
  'close-sidebar',
  'new-chat',
  'select-chat',
  'delete-chat',
  'toggle-theme',
  'toggle-sidebar',
  'open-chat',
  'open-voice',
  'open-vps',
  'open-network',
  'refresh',
  'reset-demo',
  'clear-error',
  'open-users',
  'open-security',
  'logout',
])

const connection = computed(() => {
  if (props.status.connection === 'offline') {
    return { label: 'Offline', tone: 'red', icon: WifiOff }
  }
  if (props.status.mqtt_connection !== 'connected') {
    const label = props.status.mqtt_connection === 'connecting' ? 'Menghubungkan' : 'Status tidak tersedia'
    return { label, tone: 'amber', icon: WifiOff }
  }
  if (props.status.connection === 'online') {
    return { label: 'Online', tone: 'green', icon: Wifi }
  }
  return { label: 'Menunggu status', tone: 'zinc', icon: Wifi }
})

const lastUpdated = computed(() => {
  if (!props.status.last_updated) return 'Belum ada status'
  const date = new Date(props.status.last_updated)
  if (Number.isNaN(date.getTime())) return 'Belum ada status'
  return new Intl.DateTimeFormat('id-ID', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
})

const securityEvent = computed(() => props.status.security_event || null)
const isInitialNormalSecurityState = computed(
  () =>
    securityEvent.value?.activity === 'NORMAL' &&
    securityEvent.value?.action === 'STATE' &&
    securityEvent.value?.active_incidents === 0,
)
const effectiveActivity = computed(
  () => securityEvent.value?.activity || props.status.activity,
)
const areaLabel = computed(
  () => securityEvent.value?.area || props.status.area || 'Area belum diketahui',
)

const activity = computed(() => {
  if (effectiveActivity.value === 'ABNORMAL') {
    return {
      label: 'ABNORMAL',
      title: 'Aktivitas mencurigakan terdeteksi',
      description:
        securityEvent.value?.message ||
        `Peringatan aktif di ${areaLabel.value}. LED merah dan buzzer telah dinyalakan.`,
      tone: 'red',
      icon: BellRing,
    }
  }
  if (effectiveActivity.value === 'NORMAL') {
    return {
      label: 'NORMAL',
      title: 'Area dalam kondisi normal',
      description: isInitialNormalSecurityState.value
        ? ''
        : securityEvent.value?.message ||
          `${areaLabel.value} terpantau aman. LED hijau sedang menyala.`,
      tone: 'green',
      icon: CheckCircle2,
    }
  }
  return {
    label: 'MENUNGGU',
    title: 'Status aktivitas belum tersedia',
    description: 'Menunggu status NORMAL atau ABNORMAL dari ESP8266.',
    tone: 'amber',
    icon: AlertCircle,
  }
})

const outputs = computed(() => [
  {
    key: 'red-led',
    label: 'LED merah',
    description: 'Indikator aktivitas abnormal',
    pin: 'D4',
    state: props.status.red_led,
    tone: 'red',
    icon: Lightbulb,
  },
  {
    key: 'green-led',
    label: 'LED hijau',
    description: 'Indikator aktivitas normal',
    pin: 'D8',
    state: props.status.green_led,
    tone: 'green',
    icon: Lightbulb,
  },
  {
    key: 'buzzer',
    label: 'Buzzer',
    description: 'Alarm suara aktivitas abnormal',
    pin: 'D5',
    state: props.status.buzzer,
    tone: 'red',
    icon: Volume2,
  },
])

</script>

<template>
  <div class="flex h-[100dvh] overflow-hidden bg-canvas text-copy dark:bg-[#0b1210] dark:text-[#edf4f0]">
    <Transition name="fade">
      <button
        v-if="mobileSidebarOpen"
        type="button"
        class="fixed inset-0 z-40 bg-[#101a15]/35 backdrop-blur-[1px] lg:hidden"
        aria-label="Tutup navigasi"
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
      active-page="iot"
      @new-chat="$emit('new-chat')"
      @select="$emit('select-chat', $event)"
      @delete="$emit('delete-chat', $event)"
      @toggle-theme="$emit('toggle-theme')"
      @toggle-collapse="$emit('toggle-sidebar')"
      @close-mobile="$emit('close-sidebar')"
      @navigate-chat="$emit('open-chat')"
      @navigate-voice="$emit('open-voice')"
      @navigate-network="$emit('open-network')"
      @navigate-vps="$emit('open-vps')"
      @navigate-users="$emit('open-users')"
      @navigate-security="$emit('open-security', $event)"
      @logout="$emit('logout')"
    />

    <main class="min-w-0 flex-1 overflow-y-auto overflow-x-hidden bg-canvas dark:bg-[#0b1210]">
      <header class="sticky top-0 z-20 flex h-[68px] items-center justify-end border-b border-line bg-white/95 px-3 backdrop-blur-xl dark:border-[#24352d] dark:bg-[#0d1612]/95 sm:px-6 lg:px-8">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#7ec9ad]">Infrastructure</p>
          <h1 class="mt-0.5 text-sm font-semibold text-copy dark:text-[#edf4f0]">IoT Monitoring</h1>
        </div>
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

      <div class="mx-auto w-full max-w-7xl px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-5 sm:px-7 lg:px-8 lg:pb-8 lg:pt-6">
        <section>
          <div class="min-w-0">
            <p class="text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#7ec9ad]">Infrastructure</p>
            <h2 class="mt-1 text-xl font-semibold tracking-[-0.025em] text-copy dark:text-[#f0f6f2]">IoT Monitoring</h2>
            <p class="mt-1 text-xs text-muted dark:text-[#81958a]">Status perangkat, output fisik, dan event keamanan secara real-time.</p>
          </div>
        </section>

        <div
          v-if="error"
          class="mt-4 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-950 dark:bg-red-950/30 dark:text-red-300"
          role="alert"
        >
          <AlertCircle :size="17" class="mt-0.5 shrink-0" />
          <span class="min-w-0 flex-1">{{ error }}</span>
          <button type="button" class="text-xs font-medium underline underline-offset-2" @click="$emit('clear-error')">Tutup</button>
        </div>

        <div class="mt-4">
          <section
            class="min-w-0 rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#293b32] dark:bg-[#111c17]"
            aria-labelledby="iot-security-heading"
          >
            <div class="flex items-center justify-between gap-3">
              <div>
                <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#7ec9ad]">Live device</p>
                <h3 id="iot-security-heading" class="mt-0.5 text-sm font-semibold text-copy dark:text-[#edf4f0]">IoT & security</h3>
              </div>
              <span
                class="inline-flex items-center gap-1.5 text-[10px] font-semibold"
                :class="{
                  'text-brand-700 dark:text-[#8ed6bb]': connection.tone === 'green',
                  'text-red-700 dark:text-red-400': connection.tone === 'red',
                  'text-amber-700 dark:text-amber-400': connection.tone === 'amber',
                  'text-muted dark:text-[#81958a]': connection.tone === 'zinc',
                }"
              >
                <component :is="connection.icon" :size="13" />
                {{ connection.label }}
              </span>
            </div>

            <div
              class="mt-3 rounded-xl border p-3"
              :class="{
                'border-red-200 bg-red-50 text-red-950 dark:border-red-900 dark:bg-red-950/25 dark:text-red-100': activity.tone === 'red',
                'border-[#d7ebe1] bg-brand-50 text-[#174a37] dark:border-brand-600/20 dark:bg-brand-600/10 dark:text-[#d9f0e7]': activity.tone === 'green',
                'border-amber-200 bg-amber-50 text-amber-950 dark:border-amber-900 dark:bg-amber-950/25 dark:text-amber-100': activity.tone === 'amber',
              }"
              :role="activity.tone === 'red' ? 'alert' : 'status'"
              aria-live="assertive"
            >
              <div class="flex items-start gap-3">
                <span
                  class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg"
                  :class="activity.tone === 'red' ? 'bg-red-600 text-white' : activity.tone === 'green' ? 'bg-brand-600 text-white' : 'bg-amber-500 text-white'"
                >
                  <component :is="activity.icon" :size="18" />
                </span>
                <div class="min-w-0 flex-1">
                  <div class="flex items-center gap-2">
                    <span class="text-[9px] font-bold tracking-[0.15em]">{{ activity.label }}</span>
                    <span v-if="activity.tone === 'red'" class="h-1.5 w-1.5 animate-pulse rounded-full bg-red-600" />
                  </div>
                  <p class="mt-0.5 text-sm font-semibold leading-5">{{ activity.title }}</p>
                  <p v-if="activity.description" class="mt-0.5 text-[11px] leading-4 opacity-80">{{ activity.description }}</p>
                </div>
              </div>
              <div class="mt-2 flex items-center gap-1.5 border-t border-current/10 pt-2 text-[10px] font-medium">
                <MapPin :size="12" />
                <span class="truncate">{{ areaLabel }}</span>
              </div>
            </div>

            <div class="mt-3 grid grid-cols-3 overflow-hidden rounded-xl border border-line dark:border-[#293b32]" aria-label="Status output perangkat">
              <div
                v-for="(output, index) in outputs"
                :key="output.key"
                class="min-w-0 p-2.5"
                :class="index ? 'border-l border-line dark:border-[#293b32]' : ''"
              >
                <div class="flex items-center justify-between gap-1">
                  <component
                    :is="output.icon"
                    :size="15"
                    :class="output.state === 'ON' && output.tone === 'red' ? 'text-red-600' : output.state === 'ON' && output.tone === 'green' ? 'text-brand-600' : 'text-muted'"
                  />
                  <span class="font-mono text-[8px] text-muted dark:text-[#81958a]">{{ output.pin }}</span>
                </div>
                <p class="mt-2 truncate text-[9px] font-medium text-muted dark:text-[#81958a]" :title="output.description">{{ output.label }}</p>
                <p class="mt-0.5 inline-flex items-center gap-1 text-[10px] font-semibold text-copy dark:text-[#edf4f0]">
                  <span
                    class="h-1.5 w-1.5 rounded-full"
                    :class="{
                      'bg-red-500': output.state === 'ON' && output.tone === 'red',
                      'bg-brand-600': output.state === 'ON' && output.tone === 'green',
                      'bg-[#a7b2ac]': output.state === 'OFF',
                      'bg-amber-500': !['ON', 'OFF'].includes(output.state),
                    }"
                  />
                  {{ ['ON', 'OFF'].includes(output.state) ? output.state : 'N/A' }}
                </p>
              </div>
            </div>

            <div v-if="securityEvent" class="mt-3 grid grid-cols-3 overflow-hidden rounded-xl border border-line dark:border-[#293b32]">
              <div class="min-w-0 p-2.5">
                <p class="text-[9px] font-medium text-muted dark:text-[#81958a]">Sumber</p>
                <p class="mt-0.5 truncate text-[10px] font-semibold text-copy dark:text-[#edf4f0]" :title="securityEvent.source">
                  {{ securityEvent.source }}
                </p>
              </div>
              <div class="min-w-0 border-l border-line p-2.5 dark:border-[#293b32]">
                <p class="text-[9px] font-medium text-muted dark:text-[#81958a]">Event</p>
                <p class="mt-0.5 truncate text-[10px] font-semibold text-copy dark:text-[#edf4f0]" :title="securityEvent.event_type">
                  {{ securityEvent.event_type }}
                </p>
              </div>
              <div class="min-w-0 border-l border-line p-2.5 dark:border-[#293b32]">
                <p class="text-[9px] font-medium text-muted dark:text-[#81958a]">Severity</p>
                <p class="mt-0.5 truncate text-[10px] font-semibold uppercase text-copy dark:text-[#edf4f0]">
                  {{ securityEvent.severity }}
                </p>
              </div>
              <div v-if="securityEvent.source_ip" class="col-span-3 min-w-0 border-t border-line p-2.5 dark:border-[#293b32]">
                <p class="text-[9px] font-medium text-muted dark:text-[#81958a]">IP sumber</p>
                <p class="mt-0.5 truncate font-mono text-[10px] font-semibold text-copy dark:text-[#edf4f0]">
                  {{ securityEvent.source_ip }}
                </p>
              </div>
            </div>

            <button
              v-if="activity.tone === 'red' && currentUser?.role === 'admin'"
              type="button"
              :disabled="resetPending"
              class="mt-3 inline-flex h-8 items-center gap-2 rounded-lg border border-red-300 bg-white px-3 text-[10px] font-semibold text-red-800 transition hover:bg-red-50 focus:outline-none focus:ring-2 focus:ring-red-400 disabled:cursor-wait disabled:opacity-60 dark:border-red-800 dark:bg-red-950/40 dark:text-red-100"
              @click="$emit('reset-demo')"
            >
              <LoaderCircle v-if="resetPending" :size="12" class="animate-spin" />
              <RotateCcw v-else :size="12" />
              {{ resetPending ? 'Mengirim reset...' : 'Reset demo ke NORMAL' }}
            </button>

          </section>
        </div>
      </div>
    </main>
  </div>
</template>
