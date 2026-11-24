<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  AlertCircle,
  Archive,
  Download,
  HardDriveDownload,
  LoaderCircle,
  Moon,
  RefreshCw,
  ShieldCheck,
  Sun,
} from '@lucide/vue'
import AccountMenu from '../components/AccountMenu.vue'
import ChatSidebar from '../components/ChatSidebar.vue'
import MobileBrandMark from '../components/MobileBrandMark.vue'
import { getBackupArchives, getBackupDownloadUrl } from '../services/api'
import { confirmAction } from '../utils/sweetAlert'

defineProps({
  conversations: { type: Array, default: () => [] },
  activeId: { type: String, default: null },
  appName: { type: String, default: 'IMAJIN' },
  theme: { type: String, default: 'light' },
  sidebarCollapsed: Boolean,
  mobileSidebarOpen: Boolean,
  currentUser: { type: Object, required: true },
})

defineEmits([
  'new-chat',
  'select-chat',
  'delete-chat',
  'toggle-theme',
  'toggle-sidebar',
  'open-sidebar',
  'close-sidebar',
  'open-chat',
  'open-voice',
  'open-devices',
  'open-network',
  'open-vps',
  'open-users',
  'open-security',
  'logout',
])

const backups = ref([])
const loading = ref(true)
const error = ref('')
const downloading = ref('')

const latestBackup = computed(() => backups.value[0] || null)
const routineCount = computed(
  () => backups.value.filter((backup) => backup.category === 'routine').length,
)
const emergencyCount = computed(
  () => backups.value.filter((backup) => backup.category === 'emergency').length,
)

function parseServerDate(value) {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

function formatDateTime(value) {
  const date = parseServerDate(value)
  if (!date) return 'Tidak tersedia'
  return new Intl.DateTimeFormat('id-ID', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'Asia/Jakarta',
  }).format(date)
}

function formatSize(bytes) {
  const value = Number(bytes)
  if (!Number.isFinite(value) || value < 0) return 'Tidak diketahui'
  if (value < 1024) return `${value} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let size = value / 1024
  let unit = units[0]
  for (let index = 1; index < units.length && size >= 1024; index += 1) {
    size /= 1024
    unit = units[index]
  }
  return `${size.toFixed(size >= 10 ? 1 : 2)} ${unit}`
}

function categoryLabel(category) {
  return category === 'emergency' ? 'Darurat' : 'Terjadwal'
}

async function loadBackups() {
  loading.value = true
  error.value = ''
  try {
    backups.value = await getBackupArchives()
  } catch (requestError) {
    error.value = requestError.message || 'Daftar backup tidak dapat dimuat.'
  } finally {
    loading.value = false
  }
}

async function downloadBackup(backup) {
  if (downloading.value) return
  const confirmed = await confirmAction({
    title: 'Download backup terenkripsi?',
    text: `${backup.filename} (${formatSize(backup.size)}) akan diunduh sebagai file .age. Simpan file dan private key secara terpisah.`,
    confirmText: 'Download',
  })
  if (!confirmed) return

  downloading.value = backup.filename
  const anchor = document.createElement('a')
  anchor.href = getBackupDownloadUrl(backup.category, backup.filename)
  anchor.download = backup.filename
  anchor.rel = 'noreferrer'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => {
    if (downloading.value === backup.filename) downloading.value = ''
  }, 1500)
}

onMounted(loadBackups)
</script>

<template>
  <div class="flex h-[100dvh] overflow-hidden bg-canvas text-copy dark:bg-[#17362b] dark:text-[#f2f5ea]">
    <Transition name="fade">
      <button
        v-if="mobileSidebarOpen"
        type="button"
        class="fixed inset-0 z-40 bg-[#1a4033]/35 backdrop-blur-[1px] lg:hidden"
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
      active-page="backups"
      @new-chat="$emit('new-chat')"
      @select="$emit('select-chat', $event)"
      @delete="$emit('delete-chat', $event)"
      @toggle-theme="$emit('toggle-theme')"
      @toggle-collapse="$emit('toggle-sidebar')"
      @close-mobile="$emit('close-sidebar')"
      @navigate-chat="$emit('open-chat')"
      @navigate-voice="$emit('open-voice')"
      @navigate-devices="$emit('open-devices')"
      @navigate-network="$emit('open-network')"
      @navigate-vps="$emit('open-vps')"
      @navigate-users="$emit('open-users')"
      @navigate-security="$emit('open-security', $event)"
      @logout="$emit('logout')"
    />

    <main class="min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
      <header class="sticky top-0 z-20 flex h-[68px] items-center border-b border-line bg-white/95 px-4 backdrop-blur-xl dark:border-[#315f45] dark:bg-[#16382c]/95 sm:px-6 lg:px-8">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#b3cb76]">Recovery</p>
          <h1 class="mt-0.5 text-sm font-semibold">Backup Downloads</h1>
        </div>
        <AccountMenu :user="currentUser" @logout="$emit('logout')" />
        <button
          type="button"
          class="ml-2 inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:text-[#adb9a4] dark:hover:bg-brand-600/10 dark:hover:text-[#c9de98]"
          :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
          @click="$emit('toggle-theme')"
        >
          <Sun v-if="theme === 'dark'" :size="17" />
          <Moon v-else :size="17" />
        </button>
      </header>

      <div class="mx-auto w-full max-w-7xl px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-5 sm:px-7 lg:px-8 lg:pb-10 lg:pt-6">
        <section class="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p class="text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#b3cb76]">Amazon S3</p>
            <h2 class="mt-1 text-xl font-semibold tracking-[-0.025em] text-copy dark:text-[#f3f6ec]">Encrypted backups</h2>
            <p class="mt-1 max-w-2xl text-xs leading-5 text-muted dark:text-[#acb9a4]">
              Download backup VPS langsung dari dashboard tanpa membuka AWS Console.
            </p>
          </div>
          <button
            type="button"
            :disabled="loading"
            class="inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-xl border border-line bg-white px-3.5 text-[10px] font-semibold text-muted transition hover:bg-brand-50 hover:text-brand-700 disabled:opacity-50 dark:border-[#426f4f] dark:bg-[#1d4436] dark:text-[#b0bda8] dark:hover:bg-brand-600/10 dark:hover:text-[#c9de98]"
            @click="loadBackups"
          >
            <RefreshCw :size="13" :class="loading ? 'animate-spin' : ''" /> Refresh
          </button>
        </section>

        <div class="mt-5 grid gap-3 sm:grid-cols-3">
          <article class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#356845] dark:bg-[#1d4436]">
            <div class="flex items-center gap-3">
              <span class="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#c1d78a]"><Archive :size="17" /></span>
              <div><p class="text-[9px] font-semibold uppercase tracking-[0.12em] text-muted">Total tersedia</p><p class="mt-0.5 text-lg font-semibold">{{ loading ? '—' : backups.length }}</p></div>
            </div>
          </article>
          <article class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#356845] dark:bg-[#1d4436]">
            <div class="flex items-center gap-3">
              <span class="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-50 text-blue-700 dark:bg-blue-950/30 dark:text-blue-300"><HardDriveDownload :size="17" /></span>
              <div><p class="text-[9px] font-semibold uppercase tracking-[0.12em] text-muted">Terjadwal / darurat</p><p class="mt-0.5 text-lg font-semibold">{{ loading ? '—' : `${routineCount} / ${emergencyCount}` }}</p></div>
            </div>
          </article>
          <article class="rounded-[18px] border border-line bg-white p-4 shadow-panel dark:border-[#356845] dark:bg-[#1d4436]">
            <div class="flex items-center gap-3">
              <span class="flex h-9 w-9 items-center justify-center rounded-xl bg-amber-50 text-amber-700 dark:bg-amber-950/30 dark:text-amber-300"><ShieldCheck :size="17" /></span>
              <div class="min-w-0"><p class="text-[9px] font-semibold uppercase tracking-[0.12em] text-muted">Backup terbaru</p><p class="mt-1 truncate text-[10px] font-semibold">{{ latestBackup ? formatDateTime(latestBackup.last_modified) : 'Tidak tersedia' }} WIB</p></div>
            </div>
          </article>
        </div>

        <div v-if="error" class="mt-5 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/25 dark:text-red-300" role="alert">
          <AlertCircle :size="15" class="mt-0.5 shrink-0" />
          <span class="flex-1">{{ error }}</span>
          <button type="button" class="font-semibold underline" @click="loadBackups">Coba lagi</button>
        </div>

        <div class="mt-5 overflow-hidden rounded-[18px] border border-line bg-white shadow-panel dark:border-[#356845] dark:bg-[#1d4436]">
          <div v-if="loading" class="flex min-h-48 items-center justify-center">
            <LoaderCircle :size="21" class="animate-spin text-brand-600" aria-label="Memuat backup" />
          </div>
          <div v-else-if="!backups.length" class="px-4 py-14 text-center">
            <Archive :size="24" class="mx-auto text-muted" />
            <p class="mt-3 text-xs font-semibold">Belum ada backup yang tersedia</p>
            <p class="mt-1 text-[10px] text-muted">Backup baru akan muncul setelah berhasil diunggah ke S3.</p>
          </div>
          <div v-else class="divide-y divide-line dark:divide-[#356845]">
            <article v-for="backup in backups" :key="`${backup.category}:${backup.filename}`" class="flex flex-col gap-4 p-4 sm:flex-row sm:items-center sm:px-5">
              <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-700 dark:bg-brand-600/10 dark:text-[#c1d78a]"><Archive :size="18" /></span>
              <div class="min-w-0 flex-1">
                <div class="flex flex-wrap items-center gap-2">
                  <p class="truncate text-xs font-semibold text-copy dark:text-[#f2f5ea]" :title="backup.filename">{{ backup.filename }}</p>
                  <span class="rounded-full px-2 py-1 text-[8px] font-semibold uppercase tracking-wide" :class="backup.category === 'emergency' ? 'bg-red-50 text-red-700 dark:bg-red-950/30 dark:text-red-300' : 'bg-brand-50 text-brand-700 dark:bg-brand-600/10 dark:text-[#c1d78a]'">{{ categoryLabel(backup.category) }}</span>
                </div>
                <p class="mt-1 text-[10px] text-muted dark:text-[#acb9a4]">{{ formatDateTime(backup.last_modified) }} WIB · {{ formatSize(backup.size) }}</p>
              </div>
              <button
                type="button"
                :disabled="Boolean(downloading)"
                class="inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-xl bg-brand-700 px-3.5 text-[10px] font-semibold text-white shadow-lift transition hover:bg-[#315c31] disabled:opacity-50"
                @click="downloadBackup(backup)"
              >
                <LoaderCircle v-if="downloading === backup.filename" :size="13" class="animate-spin" />
                <Download v-else :size="13" />
                Download .age
              </button>
            </article>
          </div>
        </div>

        <aside class="mt-5 rounded-[18px] border border-amber-200 bg-amber-50/80 p-4 text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/20 dark:text-amber-100 sm:p-5">
          <div class="flex items-start gap-3">
            <ShieldCheck :size="18" class="mt-0.5 shrink-0 text-amber-700 dark:text-amber-300" />
            <div>
              <p class="text-xs font-semibold">Private key tetap offline</p>
              <p class="mt-1 text-[10px] leading-5 opacity-80">Dashboard hanya mengirim arsip terenkripsi. Dekripsi pada perangkat admin dengan age identity, lalu simpan key terpisah dari file backup.</p>
              <code class="mt-3 block overflow-x-auto rounded-lg bg-white/70 px-3 py-2 text-[9px] dark:bg-black/20">age --decrypt --identity backup.agekey --output backup.tar.gz backup.age</code>
            </div>
          </div>
        </aside>
      </div>
    </main>
  </div>
</template>
