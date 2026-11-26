<script setup>
import { computed } from 'vue'
import {
  AlertCircle,
  BellRing,
  CheckCircle2,
  HelpCircle,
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
import { iotReading, statusDot, statusSurface, statusText } from '../utils/monitoringStatus'

const props = defineProps({
  conversations: { type: Array, default: () => [] },
  activeId: { type: String, default: null },
  appName: { type: String, default: 'IMAJIN' },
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
  if (props.deviceOnline) return { label: 'Online', tone: 'normal', icon: Wifi }
  if (props.status.connection === 'offline') {
    return { label: 'Perangkat offline', tone: 'neutral', icon: WifiOff }
  }
  if (props.socketState === 'connecting' || props.status.mqtt_connection === 'connecting') {
    return { label: 'Menghubungkan', tone: 'neutral', icon: WifiOff }
  }
  return { label: 'Status koneksi belum tersedia', tone: 'neutral', icon: WifiOff }
})

const lastUpdated = computed(() => {
  if (!props.status.last_updated) return ''
  const date = new Date(props.status.last_updated)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat('id-ID', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
})

const reading = computed(() => iotReading(props.status))
const securityEvent = computed(() => reading.value.event)

const activity = computed(() => {
  if (props.deviceOnline && reading.value.activity === 'ABNORMAL') {
    return {
      label: 'ABNORMAL',
      title: 'Aktivitas abnormal terdeteksi',
      description:
        securityEvent.value?.message ||
        'Perangkat melaporkan aktivitas abnormal dan alarm aktif.',
      tone: 'alert',
      icon: BellRing,
    }
  }
  if (props.deviceOnline && reading.value.activity === 'NORMAL') {
    return {
      label: 'NORMAL',
      title: 'Area dalam kondisi normal',
      description: 'Perangkat tidak melaporkan alarm aktif.',
      tone: 'normal',
      icon: CheckCircle2,
    }
  }
  return {
    label: 'BELUM DIKETAHUI',
    title: 'Status aktivitas belum tersedia',
    description: reading.value.activity === 'ABNORMAL'
      ? 'Status terakhir: ABNORMAL. Belum ada konfirmasi alarm sudah berakhir.'
      : 'Menunggu status terbaru dari perangkat. Kondisi saat ini belum bisa dipastikan.',
    tone: 'neutral',
    icon: HelpCircle,
  }
})

const outputs = computed(() => [
  {
    key: 'red-led',
    label: 'LED merah',
    description: 'Indikator aktivitas abnormal',
    pin: 'D4',
    state: props.deviceOnline ? props.status.red_led : 'UNKNOWN',
    tone: 'alert',
    icon: Lightbulb,
  },
  {
    key: 'green-led',
    label: 'LED hijau',
    description: 'Indikator aktivitas normal',
    pin: 'D8',
    state: props.deviceOnline ? props.status.green_led : 'UNKNOWN',
    tone: 'normal',
    icon: Lightbulb,
  },
  {
    key: 'buzzer',
    label: 'Buzzer',
    description: 'Alarm suara aktivitas abnormal',
    pin: 'D5',
    state: props.deviceOnline ? props.status.buzzer : 'UNKNOWN',
    tone: 'alert',
    icon: Volume2,
  },
])

</script>

<template>
  <div class="monitoring-shell">
    <Transition name="fade">
      <button
        v-if="mobileSidebarOpen"
        type="button"
        class="fixed inset-0 z-40 bg-slate-950/40 backdrop-blur-[1px] lg:hidden"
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

    <main class="min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
      <header class="monitoring-header justify-end">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="monitoring-muted text-[10px] font-semibold uppercase tracking-[0.14em]">Infrastructure</p>
          <h1 class="mt-0.5 text-sm font-semibold">IoT Monitoring</h1>
        </div>
        <AccountMenu :user="currentUser" @manage-users="$emit('open-users')" @logout="$emit('logout')" />
        <button
          type="button"
          class="monitoring-muted ml-2 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg transition hover:bg-slate-100 focus-visible:ring-2 focus-visible:ring-sky-500/50 dark:hover:bg-slate-800"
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
            <p class="monitoring-muted text-[10px] font-semibold uppercase tracking-[0.16em]">Infrastructure</p>
            <h2 class="mt-1 text-xl font-semibold tracking-[-0.025em]">IoT Monitoring</h2>
            <p class="monitoring-muted mt-1 text-xs">Status perangkat, output fisik, dan event keamanan secara real-time.</p>
          </div>
        </section>

        <div
          v-if="error"
          class="mt-4 flex items-start gap-3 rounded-xl border px-4 py-3 text-sm"
          :class="statusSurface.warning"
          role="alert"
        >
          <AlertCircle :size="17" class="mt-0.5 shrink-0" />
          <span class="min-w-0 flex-1">{{ error }}</span>
          <button type="button" class="text-xs font-medium underline underline-offset-2" @click="$emit('clear-error')">Tutup</button>
        </div>

        <div class="mt-4">
          <section
            class="monitoring-card p-4"
            aria-labelledby="iot-security-heading"
          >
            <div class="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p class="monitoring-muted text-[10px] font-semibold uppercase tracking-[0.14em]">Live device</p>
                <h3 id="iot-security-heading" class="mt-0.5 text-sm font-semibold">IoT & security</h3>
              </div>
              <span
                class="inline-flex items-center gap-1.5 text-[10px] font-semibold"
                :class="statusText[connection.tone]"
              >
                <component :is="connection.icon" :size="13" />
                {{ connection.label }}
              </span>
            </div>

            <div
              class="mt-3 rounded-xl border p-3"
              :class="statusSurface[activity.tone]"
              :role="activity.tone === 'alert' ? 'alert' : 'status'"
            >
              <div class="flex items-start gap-3">
                <span
                  class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-current/20"
                >
                  <component :is="activity.icon" :size="18" />
                </span>
                <div class="min-w-0 flex-1">
                  <div class="flex items-center gap-2">
                    <span class="text-[9px] font-bold tracking-[0.15em]">{{ activity.label }}</span>
                    <span v-if="activity.tone === 'alert'" class="h-1.5 w-1.5 rounded-full motion-safe:animate-pulse" :class="statusDot.alert" aria-hidden="true" />
                  </div>
                  <p class="mt-0.5 text-sm font-semibold leading-5">{{ activity.title }}</p>
                  <p v-if="activity.description" class="mt-0.5 text-[11px] leading-4 opacity-80">{{ activity.description }}</p>
                </div>
              </div>
              <div v-if="reading.area && activity.tone !== 'neutral'" class="mt-2 flex items-center gap-1.5 border-t border-current/10 pt-2 text-[10px] font-medium">
                <MapPin :size="12" />
                <span class="truncate">{{ reading.area }}</span>
              </div>
            </div>

            <div class="mt-3 grid grid-cols-3 divide-x divide-slate-200 overflow-hidden rounded-xl border border-slate-200 dark:divide-slate-800 dark:border-slate-800" aria-label="Status output perangkat">
              <div
                v-for="output in outputs"
                :key="output.key"
                class="min-w-0 p-2.5"
              >
                <div class="flex items-center justify-between gap-1">
                  <component
                    :is="output.icon"
                    :size="15"
                    :class="statusText[output.state === 'ON' ? output.tone : 'neutral']"
                  />
                  <span class="monitoring-muted font-mono text-[8px]">{{ output.pin }}</span>
                </div>
                <p class="monitoring-muted mt-2 truncate text-[9px] font-medium" :title="output.description">{{ output.label }}</p>
                <p class="mt-0.5 inline-flex items-center gap-1 text-[10px] font-semibold">
                  <span
                    class="h-1.5 w-1.5 rounded-full"
                    :class="statusDot[output.state === 'ON' ? output.tone : 'neutral']"
                  />
                  {{ ['ON', 'OFF'].includes(output.state) ? output.state : 'N/A' }}
                </p>
              </div>
            </div>
            <p v-if="lastUpdated" class="monitoring-muted mt-2 text-[10px]">Pembaruan terakhir perangkat: {{ lastUpdated }}</p>

            <div v-if="securityEvent && activity.tone === 'alert'" class="mt-3 grid grid-cols-3 overflow-hidden rounded-xl border border-slate-200 dark:border-slate-800">
              <div class="min-w-0 p-2.5">
                <p class="monitoring-muted text-[9px] font-medium">Sumber</p>
                <p class="mt-0.5 truncate text-[10px] font-semibold" :title="securityEvent.source">
                  {{ securityEvent.source }}
                </p>
              </div>
              <div class="min-w-0 border-l border-slate-200 p-2.5 dark:border-slate-800">
                <p class="monitoring-muted text-[9px] font-medium">Event terkait terakhir</p>
                <p class="mt-0.5 truncate text-[10px] font-semibold" :title="securityEvent.event_type">
                  {{ securityEvent.event_type }}
                </p>
              </div>
              <div class="min-w-0 border-l border-slate-200 p-2.5 dark:border-slate-800">
                <p class="monitoring-muted text-[9px] font-medium">Severity</p>
                <p class="mt-0.5 truncate text-[10px] font-semibold uppercase">
                  {{ securityEvent.severity }}
                </p>
              </div>
              <div v-if="securityEvent.source_ip" class="col-span-3 min-w-0 border-t border-slate-200 p-2.5 dark:border-slate-800">
                <p class="monitoring-muted text-[9px] font-medium">IP sumber</p>
                <p class="mt-0.5 truncate font-mono text-[10px] font-semibold">
                  {{ securityEvent.source_ip }}
                </p>
              </div>
            </div>

            <button
              v-if="reading.activity === 'ABNORMAL' && currentUser?.role === 'admin'"
              type="button"
              :disabled="resetPending"
              class="monitoring-control mt-3 inline-flex h-8 items-center gap-2 rounded-lg px-3 text-[10px] font-semibold transition hover:bg-slate-100 disabled:cursor-wait disabled:opacity-60 dark:hover:bg-slate-800"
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
