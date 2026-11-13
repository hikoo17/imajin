<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  AlertCircle,
  Clock3,
  Edit3,
  Laptop,
  LoaderCircle,
  LogOut,
  Moon,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sun,
  Trash2,
} from '@lucide/vue'
import AccountMenu from '../components/AccountMenu.vue'
import ChatSidebar from '../components/ChatSidebar.vue'
import MobileBrandMark from '../components/MobileBrandMark.vue'
import { confirmAction, showAlert } from '../utils/sweetAlert'
import {
  createUser,
  deleteUser,
  getActiveSessions,
  getUsers,
  resetUserPassword,
  revokeActiveSession,
  revokeUserActiveSessions,
  updateUser,
} from '../services/api'

const props = defineProps({
  conversations: { type: Array, default: () => [] },
  activeId: { type: String, default: null },
  appName: { type: String, default: 'TI Junior App' },
  theme: { type: String, default: 'light' },
  sidebarCollapsed: Boolean,
  mobileSidebarOpen: Boolean,
  currentUser: { type: Object, required: true },
})

const emit = defineEmits([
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
  'open-security',
  'logout',
  'current-user-updated',
])

const users = ref([])
const loading = ref(true)
const savingId = ref(null)
const error = ref('')
const sessions = ref([])
const sessionsLoading = ref(true)
const sessionSavingId = ref(null)
const sessionError = ref('')
let sessionLoadPending = false
let sessionRefreshTimer = null

const sessionGroups = computed(() => {
  const grouped = new Map()
  for (const session of sessions.value) {
    if (!grouped.has(session.user_id)) {
      grouped.set(session.user_id, {
        userId: session.user_id,
        username: session.username,
        fullName: session.full_name,
        role: session.role,
        sessions: [],
      })
    }
    grouped.get(session.user_id).sessions.push(session)
  }

  return [...grouped.values()]
    .map((group) => ({
      ...group,
      isCurrentUser: group.userId === props.currentUser.id,
      revocableCount: group.sessions.filter((session) => !session.is_current).length,
    }))
    .sort((left, right) => Number(right.isCurrentUser) - Number(left.isCurrentUser))
})

function showSuccessAlert(title, text) {
  return showAlert({
    title,
    text,
    icon: 'success',
    confirmButtonText: 'OK',
  })
}

async function loadUsers() {
  loading.value = true
  error.value = ''
  try {
    users.value = await getUsers()
  } catch (requestError) {
    error.value = requestError.message
  } finally {
    loading.value = false
  }
}

async function loadSessions({ quiet = false } = {}) {
  if (sessionLoadPending) return
  sessionLoadPending = true
  if (!quiet) sessionsLoading.value = true
  sessionError.value = ''
  try {
    sessions.value = await getActiveSessions()
  } catch (requestError) {
    sessionError.value = requestError.message
  } finally {
    sessionLoadPending = false
    sessionsLoading.value = false
  }
}

function parseServerDate(value) {
  if (!value) return null
  const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`
  const parsed = new Date(normalized)
  return Number.isNaN(parsed.getTime()) ? null : parsed
}

function formatDateTime(value) {
  const date = parseServerDate(value)
  if (!date) return 'Tidak tersedia'
  return new Intl.DateTimeFormat('id-ID', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

function formatRelativeTime(value) {
  const date = parseServerDate(value)
  if (!date) return 'Tidak diketahui'
  const elapsedSeconds = Math.round((date.getTime() - Date.now()) / 1000)
  const formatter = new Intl.RelativeTimeFormat('id-ID', { numeric: 'auto' })
  if (Math.abs(elapsedSeconds) < 60) return formatter.format(elapsedSeconds, 'second')
  const elapsedMinutes = Math.round(elapsedSeconds / 60)
  if (Math.abs(elapsedMinutes) < 60) return formatter.format(elapsedMinutes, 'minute')
  const elapsedHours = Math.round(elapsedMinutes / 60)
  if (Math.abs(elapsedHours) < 24) return formatter.format(elapsedHours, 'hour')
  return formatter.format(Math.round(elapsedHours / 24), 'day')
}

function deviceLabel(userAgent) {
  const value = userAgent || ''
  let browser = 'Browser tidak dikenal'
  if (/Edg\//i.test(value)) browser = 'Microsoft Edge'
  else if (/OPR\//i.test(value)) browser = 'Opera'
  else if (/Chrome\//i.test(value)) browser = 'Google Chrome'
  else if (/Firefox\//i.test(value)) browser = 'Mozilla Firefox'
  else if (/Safari\//i.test(value)) browser = 'Safari'
  else if (/curl\//i.test(value)) browser = 'cURL'
  else if (/httpx\//i.test(value)) browser = 'HTTPX'

  let system = ''
  if (/Windows/i.test(value)) system = 'Windows'
  else if (/Android/i.test(value)) system = 'Android'
  else if (/iPhone|iPad|iPod/i.test(value)) system = 'iOS'
  else if (/Macintosh|Mac OS/i.test(value)) system = 'macOS'
  else if (/Linux/i.test(value)) system = 'Linux'
  return system ? `${browser} · ${system}` : browser
}

function sessionIp(session) {
  if (!session.ip_address) return 'IP tidak tersedia'
  if (['127.0.0.1', '::1'].includes(session.ip_address)) return `Lokal · ${session.ip_address}`
  return session.ip_address
}

function userFormMarkup({ editing, isSelf }) {
  return `
    <div class="vistra-swal-form">
      <div class="vistra-swal-grid">
        <label class="vistra-swal-field" for="vistra-user-username">
          <span>Username</span>
          <input id="vistra-user-username" type="text" minlength="3" maxlength="64" autocomplete="off" ${editing ? 'disabled' : ''}>
        </label>
        <label class="vistra-swal-field" for="vistra-user-role">
          <span>Role</span>
          <select id="vistra-user-role" ${isSelf ? 'disabled' : ''}>
            <option value="pegawai">Pegawai</option>
            <option value="admin">Admin</option>
          </select>
        </label>
      </div>
      <label class="vistra-swal-field" for="vistra-user-full-name">
        <span>Full name</span>
        <input id="vistra-user-full-name" type="text" maxlength="120" autocomplete="name">
      </label>
      <label class="vistra-swal-field" for="vistra-user-password">
        <span>${editing ? 'New password (optional)' : 'Password'}</span>
        <input id="vistra-user-password" type="password" minlength="10" maxlength="128" autocomplete="new-password" placeholder="Minimum 10 characters">
      </label>
      ${editing ? `
        <label class="vistra-swal-check" for="vistra-user-active">
          <input id="vistra-user-active" type="checkbox" ${isSelf ? 'disabled' : ''}>
          <span>Active account</span>
        </label>
      ` : ''}
    </div>
  `
}

async function showUserForm({ mode, user = null }) {
  const editing = mode === 'edit'
  const isSelf = editing && user.id === props.currentUser.id

  return showAlert((Swal) => ({
    title: editing ? 'Edit user' : 'Add user',
    html: userFormMarkup({ editing, isSelf }),
    width: '32rem',
    customClass: {
      popup: 'vistra-swal-user-modal',
      title: 'vistra-swal-user-modal-title',
      htmlContainer: 'vistra-swal-user-modal-body',
      actions: 'vistra-swal-user-modal-actions',
    },
    showCancelButton: true,
    focusConfirm: false,
    showLoaderOnConfirm: true,
    reverseButtons: true,
    confirmButtonText: editing ? 'Save changes' : 'Create user',
    cancelButtonText: 'Cancel',
    allowOutsideClick: () => !Swal.isLoading(),
    allowEscapeKey: () => !Swal.isLoading(),
    didOpen: (popup) => {
      const username = popup.querySelector('#vistra-user-username')
      const fullName = popup.querySelector('#vistra-user-full-name')
      const password = popup.querySelector('#vistra-user-password')
      const role = popup.querySelector('#vistra-user-role')
      username.value = user?.username || ''
      fullName.value = user?.full_name || ''
      role.value = user?.role || 'pegawai'
      if (editing) popup.querySelector('#vistra-user-active').checked = user.is_active
      password.value = ''
      const initialField = editing ? fullName : username
      initialField.focus()
    },
    preConfirm: async () => {
      const popup = Swal.getPopup()
      const username = popup.querySelector('#vistra-user-username').value.trim().toLowerCase()
      const fullName = popup.querySelector('#vistra-user-full-name').value.trim()
      const password = popup.querySelector('#vistra-user-password').value
      const role = popup.querySelector('#vistra-user-role').value
      const isActive = editing
        ? popup.querySelector('#vistra-user-active').checked
        : true

      if (!/^[A-Za-z0-9._-]{3,64}$/.test(username)) {
        Swal.showValidationMessage('Username harus 3–64 karakter dan hanya boleh berisi huruf, angka, titik, garis bawah, atau tanda minus.')
        return false
      }
      if (!fullName || fullName.length > 120) {
        Swal.showValidationMessage('Full name wajib diisi, maksimal 120 karakter.')
        return false
      }
      if ((!editing && password.length < 10) || password.length > 128 || (editing && password && password.length < 10)) {
        Swal.showValidationMessage('Password harus berisi 10–128 karakter.')
        return false
      }

      savingId.value = editing ? user.id : 'create'
      try {
        if (!editing) {
          const created = await createUser({
            username,
            full_name: fullName,
            password,
            role,
          })
          return { user: created, passwordChanged: false }
        }

        const updated = await updateUser(user.id, {
          full_name: fullName,
          role,
          is_active: isActive,
        })
        const passwordChanged = password.length >= 10
        if (passwordChanged) await resetUserPassword(updated.id, password)
        return { user: updated, passwordChanged }
      } catch (requestError) {
        Swal.showValidationMessage(requestError.message || 'Permintaan gagal diproses.')
        return false
      } finally {
        savingId.value = null
      }
    },
  }))
}

async function openCreateModal() {
  error.value = ''
  const result = await showUserForm({ mode: 'create' })
  if (!result.isConfirmed) return
  users.value.push(result.value.user)
  await showSuccessAlert(
    'User berhasil ditambahkan',
    `Akun “${result.value.user.username}” berhasil dibuat.`,
  )
}

async function openEditModal(user) {
  error.value = ''
  const result = await showUserForm({ mode: 'edit', user })
  if (!result.isConfirmed) return

  const updated = result.value.user
  const index = users.value.findIndex((item) => item.id === updated.id)
  if (index >= 0) users.value.splice(index, 1, updated)
  if (updated.id === props.currentUser.id) emit('current-user-updated', updated)
  sessions.value = sessions.value.map((session) =>
    session.user_id === updated.id
      ? { ...session, full_name: updated.full_name, role: updated.role }
      : session,
  )
  await showSuccessAlert(
    'User berhasil diperbarui',
    `Data akun “${updated.username}” berhasil disimpan.`,
  )
  if (result.value.passwordChanged && updated.id === props.currentUser.id) {
    emit('logout')
    return
  }
  await loadSessions({ quiet: true })
}

async function removeUser(user) {
  const confirmed = await confirmAction({
    title: 'Hapus user?',
    text: `User “${user.username}” akan dihapus permanen.`,
    confirmText: 'Hapus',
    danger: true,
  })
  if (!confirmed) return
  savingId.value = user.id
  error.value = ''
  try {
    await deleteUser(user.id)
    users.value = users.value.filter((item) => item.id !== user.id)
    sessions.value = sessions.value.filter((session) => session.user_id !== user.id)
    await showSuccessAlert(
      'User berhasil dihapus',
      `Akun “${user.username}” telah dihapus.`,
    )
  } catch (requestError) {
    error.value = requestError.message
  } finally {
    savingId.value = null
  }
}

async function forceLogoutSession(session) {
  if (session.is_current || sessionSavingId.value) return
  const confirmed = await confirmAction({
    title: 'Paksa logout sesi ini?',
    text: `Sesi @${session.username} di ${deviceLabel(session.user_agent)} akan diputus.`,
    confirmText: 'Paksa logout',
    danger: true,
  })
  if (!confirmed) return

  sessionSavingId.value = `session-${session.id}`
  sessionError.value = ''
  try {
    await revokeActiveSession(session.id)
    sessions.value = sessions.value.filter((item) => item.id !== session.id)
    await showSuccessAlert(
      'Sesi berhasil diputus',
      `@${session.username} akan kembali ke halaman login.`,
    )
  } catch (requestError) {
    sessionError.value = requestError.message
  } finally {
    sessionSavingId.value = null
  }
}

async function forceLogoutUser(group) {
  if (!group.revocableCount || sessionSavingId.value) return
  const ownAccount = group.isCurrentUser
  const confirmed = await confirmAction({
    title: ownAccount ? 'Logout perangkat lain?' : `Logout semua sesi @${group.username}?`,
    text: ownAccount
      ? 'Semua sesi akun Anda selain perangkat ini akan diputus.'
      : `${group.sessions.length} sesi aktif akan diputus dari semua perangkat.`,
    confirmText: ownAccount ? 'Logout perangkat lain' : 'Logout semua',
    danger: true,
  })
  if (!confirmed) return

  sessionSavingId.value = `user-${group.userId}`
  sessionError.value = ''
  try {
    const result = await revokeUserActiveSessions(group.userId)
    sessions.value = sessions.value.filter((session) =>
      ownAccount ? session.user_id !== group.userId || session.is_current : session.user_id !== group.userId,
    )
    const count = result.revoked ?? group.revocableCount
    await showSuccessAlert(
      'Sesi berhasil diputus',
      `${count} sesi @${group.username} telah dinonaktifkan.`,
    )
  } catch (requestError) {
    sessionError.value = requestError.message
  } finally {
    sessionSavingId.value = null
  }
}

onMounted(() => {
  loadUsers()
  loadSessions()
  sessionRefreshTimer = window.setInterval(() => loadSessions({ quiet: true }), 30_000)
})

onBeforeUnmount(() => window.clearInterval(sessionRefreshTimer))
</script>

<template>
  <div class="flex h-[100dvh] overflow-hidden bg-canvas text-copy dark:bg-[#0b1210] dark:text-[#edf4f0]">
    <Transition name="fade">
      <button
        v-if="mobileSidebarOpen"
        type="button"
        class="fixed inset-0 z-40 bg-[#101a15]/35 backdrop-blur-[1px] lg:hidden"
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
      active-page="users"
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
      @navigate-security="$emit('open-security', $event)"
      @logout="$emit('logout')"
    />

    <main class="min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
      <header class="sticky top-0 z-20 flex h-[68px] items-center border-b border-line bg-white/95 px-4 backdrop-blur-xl dark:border-[#24352d] dark:bg-[#0d1612]/95 sm:px-6 lg:px-8">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#7ec9ad]">Overview</p>
          <h1 class="mt-0.5 text-sm font-semibold">Users</h1>
        </div>
        <AccountMenu :user="currentUser" @manage-users="() => {}" @logout="$emit('logout')" />
        <button
          type="button"
          class="ml-2 inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:text-[#8ea097] dark:hover:bg-brand-600/10 dark:hover:text-[#9edbc4]"
          :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
          @click="$emit('toggle-theme')"
        >
          <Sun v-if="theme === 'dark'" :size="17" />
          <Moon v-else :size="17" />
        </button>
      </header>

      <div class="mx-auto w-full max-w-7xl px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-5 sm:px-7 lg:px-8 lg:pb-10 lg:pt-6">
        <section class="flex items-end justify-between gap-4">
          <div>
            <p class="text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#7ec9ad]">Administration</p>
            <h2 class="mt-1 text-xl font-semibold tracking-[-0.025em] text-copy dark:text-[#f0f6f2]">Users</h2>
          </div>
          <button type="button" class="inline-flex h-9 shrink-0 items-center gap-2 rounded-xl bg-brand-700 px-3.5 text-[10px] font-semibold text-white shadow-lift hover:bg-[#0e6044]" @click="openCreateModal">
            <Plus :size="14" /> Add user
          </button>
        </section>

        <div v-if="error" class="mt-5 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/25 dark:text-red-300" role="alert">
          <AlertCircle :size="15" class="mt-0.5 shrink-0" />
          {{ error }}
        </div>

        <div class="mt-5 lg:overflow-hidden lg:rounded-[18px] lg:border lg:border-line lg:bg-white lg:shadow-panel dark:lg:border-[#293b32] dark:lg:bg-[#111c17]">
          <div v-if="loading" class="flex min-h-40 items-center justify-center rounded-[18px] border border-line bg-white shadow-panel dark:border-[#293b32] dark:bg-[#111c17] lg:rounded-none lg:border-0 lg:bg-transparent lg:shadow-none dark:lg:bg-transparent">
            <LoaderCircle :size="20" class="animate-spin text-brand-600" />
          </div>

          <template v-else>
            <div v-if="users.length" class="grid gap-3 sm:grid-cols-2 lg:hidden">
              <article v-for="user in users" :key="user.id" class="overflow-hidden rounded-[18px] border border-line bg-white shadow-panel dark:border-[#293b32] dark:bg-[#111c17]">
                <div class="p-4">
                  <div class="flex items-start gap-3">
                    <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-100 text-xs font-semibold uppercase text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]">
                      {{ user.full_name?.charAt(0) || user.username.charAt(0) }}
                    </span>
                    <div class="min-w-0 flex-1">
                      <p class="truncate text-sm font-semibold text-copy dark:text-[#edf4f0]">{{ user.full_name }}</p>
                      <p class="mt-0.5 truncate text-[10px] text-muted dark:text-[#81958a]">@{{ user.username }}</p>
                    </div>
                    <span
                      class="inline-flex shrink-0 items-center gap-1.5 rounded-full px-2 py-1 text-[9px] font-semibold"
                      :class="user.is_active
                        ? 'bg-brand-50 text-brand-700 dark:bg-brand-600/10 dark:text-[#8ed6bb]'
                        : 'bg-canvas text-muted dark:bg-[#14201b] dark:text-[#81958a]'"
                    >
                      <span class="h-1.5 w-1.5 rounded-full" :class="user.is_active ? 'bg-brand-600' : 'bg-[#a7b2ac]'" />
                      {{ user.is_active ? 'Active' : 'Inactive' }}
                    </span>
                  </div>

                  <div class="mt-4 flex items-center justify-between rounded-xl bg-canvas px-3 py-2.5 dark:bg-[#14201b]">
                    <span class="text-[9px] font-semibold uppercase tracking-[0.12em] text-muted dark:text-[#81958a]">Role</span>
                    <span class="text-[10px] font-semibold capitalize text-copy dark:text-[#dce7e1]">{{ user.role }}</span>
                  </div>
                </div>

                <div class="flex gap-2 border-t border-line px-3 py-3 dark:border-[#293b32]">
                  <button type="button" :disabled="savingId === user.id" class="inline-flex h-9 flex-1 items-center justify-center gap-1.5 rounded-xl border border-line text-[10px] font-semibold transition hover:bg-brand-50 hover:text-brand-700 disabled:opacity-50 dark:border-[#304239]" @click="openEditModal(user)">
                    <Edit3 :size="13" /> Edit
                  </button>
                  <button v-if="user.id !== currentUser.id" type="button" :disabled="savingId === user.id" class="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-line text-muted transition hover:border-red-200 hover:bg-red-50 hover:text-red-700 disabled:opacity-50 dark:border-[#304239] dark:hover:border-red-900 dark:hover:bg-red-950/25 dark:hover:text-red-300" aria-label="Delete user" @click="removeUser(user)">
                    <Trash2 :size="14" />
                  </button>
                </div>
              </article>
            </div>

            <div v-else class="rounded-[18px] border border-line bg-white px-4 py-10 text-center text-xs text-muted shadow-panel dark:border-[#293b32] dark:bg-[#111c17] dark:text-[#81958a] lg:hidden">
              No users found.
            </div>

            <div class="hidden overflow-x-auto lg:block">
              <table class="w-full min-w-[780px] border-collapse text-left">
                <thead>
                  <tr class="border-b border-line bg-canvas text-[9px] font-semibold uppercase tracking-[0.13em] text-muted dark:border-[#293b32] dark:bg-[#14201b] dark:text-[#81958a]">
                    <th class="px-4 py-3">User</th>
                    <th class="w-36 px-4 py-3">Role</th>
                    <th class="w-28 px-4 py-3">Status</th>
                    <th class="w-64 px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  <template v-for="user in users" :key="user.id">
                    <tr class="border-b border-line last:border-b-0 dark:border-[#293b32]">
                      <td class="px-4 py-3">
                        <div class="flex items-center gap-3">
                          <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand-100 text-[10px] font-semibold uppercase text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]">
                            {{ user.full_name?.charAt(0) || user.username.charAt(0) }}
                          </span>
                          <div class="min-w-0 flex-1">
                            <p class="truncate text-xs font-semibold text-copy dark:text-[#edf4f0]">{{ user.full_name }}</p>
                            <p class="mt-0.5 text-[9px] text-muted dark:text-[#81958a]">@{{ user.username }}</p>
                          </div>
                        </div>
                      </td>
                      <td class="px-4 py-3">
                        <span class="inline-flex rounded-lg px-2 py-1 text-[9px] font-semibold capitalize" :class="user.role === 'admin' ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]' : 'bg-canvas text-muted dark:bg-[#14201b] dark:text-[#91a49a]'">{{ user.role }}</span>
                      </td>
                      <td class="px-4 py-3">
                        <span class="inline-flex items-center gap-1.5 text-[10px] font-medium" :class="user.is_active ? 'text-brand-700 dark:text-[#8ed6bb]' : 'text-muted dark:text-[#81958a]'">
                          <span class="h-1.5 w-1.5 rounded-full" :class="user.is_active ? 'bg-brand-600' : 'bg-[#a7b2ac]'" />
                          {{ user.is_active ? 'Active' : 'Inactive' }}
                        </span>
                      </td>
                      <td class="px-4 py-3">
                        <div class="flex justify-end gap-2">
                          <button type="button" :disabled="savingId === user.id" class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line px-2.5 text-[9px] font-semibold hover:bg-brand-50 hover:text-brand-700 disabled:opacity-50 dark:border-[#304239]" @click="openEditModal(user)">
                            <Edit3 :size="12" /> Edit
                          </button>
                          <button v-if="user.id !== currentUser.id" type="button" :disabled="savingId === user.id" class="inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted hover:bg-red-50 hover:text-red-700 disabled:opacity-50" aria-label="Delete user" @click="removeUser(user)">
                            <Trash2 :size="13" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  </template>
                  <tr v-if="!users.length">
                    <td colspan="4" class="px-4 py-10 text-center text-xs text-muted dark:text-[#81958a]">No users found.</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
        </div>

        <section class="mt-9 flex items-end justify-between gap-4">
          <div>
            <p class="text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#7ec9ad]">Security</p>
            <div class="mt-1 flex flex-wrap items-center gap-2">
              <h2 class="text-xl font-semibold tracking-[-0.025em] text-copy dark:text-[#f0f6f2]">Active sessions</h2>
              <span v-if="!sessionsLoading" class="inline-flex rounded-full bg-brand-50 px-2 py-1 text-[9px] font-semibold text-brand-700 dark:bg-brand-600/10 dark:text-[#8ed6bb]">
                {{ sessions.length }} active
              </span>
            </div>
          </div>
          <button
            type="button"
            :disabled="sessionsLoading"
            class="inline-flex h-9 shrink-0 items-center gap-2 rounded-xl border border-line bg-white px-3 text-[10px] font-semibold text-muted transition hover:bg-brand-50 hover:text-brand-700 disabled:opacity-50 dark:border-[#304239] dark:bg-[#111c17] dark:text-[#91a49a] dark:hover:bg-brand-600/10 dark:hover:text-[#9edbc4]"
            @click="loadSessions()"
          >
            <RefreshCw :size="13" :class="sessionsLoading ? 'animate-spin' : ''" /> Refresh
          </button>
        </section>

        <div v-if="sessionError" class="mt-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/25 dark:text-red-300" role="alert">
          <AlertCircle :size="15" class="mt-0.5 shrink-0" />
          {{ sessionError }}
        </div>

        <div v-if="sessionsLoading" class="mt-4 flex min-h-32 items-center justify-center rounded-[18px] border border-line bg-white shadow-panel dark:border-[#293b32] dark:bg-[#111c17]">
          <LoaderCircle :size="20" class="animate-spin text-brand-600" />
        </div>

        <div v-else-if="!sessionGroups.length" class="mt-4 rounded-[18px] border border-line bg-white px-4 py-10 text-center shadow-panel dark:border-[#293b32] dark:bg-[#111c17]">
          <ShieldCheck :size="22" class="mx-auto text-brand-600" />
          <p class="mt-2 text-xs font-semibold">Tidak ada sesi aktif</p>
          <p class="mt-1 text-[10px] text-muted dark:text-[#81958a]">Sesi login baru akan muncul di sini.</p>
        </div>

        <div v-else class="mt-4 space-y-3">
          <article v-for="group in sessionGroups" :key="group.userId" class="overflow-hidden rounded-[18px] border border-line bg-white shadow-panel dark:border-[#293b32] dark:bg-[#111c17]">
            <header class="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-canvas/70 px-4 py-3 dark:border-[#293b32] dark:bg-[#14201b] sm:px-5">
              <div class="flex min-w-0 items-center gap-3">
                <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand-100 text-[11px] font-semibold uppercase text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]">
                  {{ group.fullName?.charAt(0) || group.username.charAt(0) }}
                </span>
                <div class="min-w-0">
                  <div class="flex flex-wrap items-center gap-2">
                    <p class="truncate text-xs font-semibold text-copy dark:text-[#edf4f0]">{{ group.fullName }}</p>
                    <span class="rounded-md bg-white px-1.5 py-0.5 text-[8px] font-semibold uppercase tracking-wide text-muted dark:bg-[#111c17] dark:text-[#91a49a]">{{ group.role }}</span>
                  </div>
                  <p class="mt-0.5 text-[9px] text-muted dark:text-[#81958a]">@{{ group.username }} · {{ group.sessions.length }} sesi</p>
                </div>
              </div>
              <button
                v-if="group.revocableCount"
                type="button"
                :disabled="Boolean(sessionSavingId)"
                class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-red-200 px-2.5 text-[9px] font-semibold text-red-700 transition hover:bg-red-50 disabled:opacity-50 dark:border-red-900 dark:text-red-300 dark:hover:bg-red-950/25"
                @click="forceLogoutUser(group)"
              >
                <LoaderCircle v-if="sessionSavingId === `user-${group.userId}`" :size="12" class="animate-spin" />
                <LogOut v-else :size="12" />
                {{ group.isCurrentUser ? 'Logout perangkat lain' : 'Logout semua' }}
              </button>
            </header>

            <div class="divide-y divide-line dark:divide-[#293b32]">
              <div v-for="session in group.sessions" :key="session.id" class="flex flex-col gap-4 px-4 py-4 sm:px-5 lg:flex-row lg:items-center">
                <div class="flex min-w-0 flex-1 items-start gap-3">
                  <span class="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-700 dark:bg-brand-600/10 dark:text-[#8ed6bb]">
                    <Laptop :size="16" />
                  </span>
                  <div class="min-w-0 flex-1">
                    <div class="flex flex-wrap items-center gap-2">
                      <p class="truncate text-xs font-semibold text-copy dark:text-[#edf4f0]" :title="session.user_agent || ''">{{ deviceLabel(session.user_agent) }}</p>
                      <span v-if="session.is_current" class="inline-flex items-center gap-1 rounded-full bg-brand-50 px-2 py-1 text-[8px] font-semibold text-brand-700 dark:bg-brand-600/10 dark:text-[#8ed6bb]">
                        <ShieldCheck :size="10" /> Perangkat ini
                      </span>
                    </div>
                    <p class="mt-1 text-[9px] text-muted dark:text-[#81958a]">{{ sessionIp(session) }}</p>
                  </div>
                </div>

                <div class="grid grid-cols-1 gap-2 text-[9px] sm:grid-cols-3 lg:w-[31rem]">
                  <div class="rounded-xl bg-canvas px-3 py-2 dark:bg-[#14201b]">
                    <p class="font-semibold uppercase tracking-[0.1em] text-muted dark:text-[#81958a]">Login</p>
                    <time class="mt-1 block font-medium text-copy dark:text-[#dce7e1]" :datetime="session.created_at">{{ formatDateTime(session.created_at) }}</time>
                  </div>
                  <div class="rounded-xl bg-canvas px-3 py-2 dark:bg-[#14201b]">
                    <p class="flex items-center gap-1 font-semibold uppercase tracking-[0.1em] text-muted dark:text-[#81958a]"><Clock3 :size="10" /> Aktivitas</p>
                    <time class="mt-1 block font-medium text-copy dark:text-[#dce7e1]" :datetime="session.last_seen_at" :title="formatDateTime(session.last_seen_at)">{{ formatRelativeTime(session.last_seen_at) }}</time>
                  </div>
                  <div class="rounded-xl bg-canvas px-3 py-2 dark:bg-[#14201b]">
                    <p class="font-semibold uppercase tracking-[0.1em] text-muted dark:text-[#81958a]">Berakhir</p>
                    <time class="mt-1 block font-medium text-copy dark:text-[#dce7e1]" :datetime="session.expires_at">{{ formatDateTime(session.expires_at) }}</time>
                  </div>
                </div>

                <button
                  v-if="!session.is_current"
                  type="button"
                  :disabled="Boolean(sessionSavingId)"
                  class="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-xl border border-line px-3 text-[9px] font-semibold text-muted transition hover:border-red-200 hover:bg-red-50 hover:text-red-700 disabled:opacity-50 dark:border-[#304239] dark:text-[#91a49a] dark:hover:border-red-900 dark:hover:bg-red-950/25 dark:hover:text-red-300"
                  @click="forceLogoutSession(session)"
                >
                  <LoaderCircle v-if="sessionSavingId === `session-${session.id}`" :size="12" class="animate-spin" />
                  <LogOut v-else :size="12" /> Paksa logout
                </button>
                <span v-else class="inline-flex h-9 shrink-0 items-center justify-center px-3 text-[9px] font-semibold text-brand-700 dark:text-[#8ed6bb]">Sedang digunakan</span>
              </div>
            </div>
          </article>
        </div>
      </div>
    </main>

  </div>
</template>
