<script setup>
import {
  BookOpen,
  Cloud,
  MessageSquare,
  MessageCircle,
  Mic,
  Network,
  Plus,
  Radar,
  RadioTower,
  Server,
  ShieldCheck,
  Trash2,
  Users,
  X,
} from '@lucide/vue'

defineProps({
  conversations: {
    type: Array,
    default: () => [],
  },
  activeId: {
    type: String,
    default: null,
  },
  collapsed: Boolean,
  mobileOpen: Boolean,
  theme: {
    type: String,
    default: 'dark',
  },
  appName: {
    type: String,
    default: 'TI Junior App',
  },
  activePage: {
    type: String,
    default: 'chat',
  },
  currentUser: {
    type: Object,
    default: null,
  },
})

const emit = defineEmits([
  'new-chat',
  'select',
  'delete',
  'toggle-theme',
  'toggle-collapse',
  'close-mobile',
  'navigate-chat',
  'navigate-voice',
  'navigate-devices',
  'navigate-network',
  'navigate-vps',
  'navigate-users',
  'navigate-security',
  'logout',
])

function relativeTime(timestamp) {
  const elapsed = Date.now() - timestamp
  if (elapsed < 60_000) return 'Now'
  if (elapsed < 3_600_000) return `${Math.floor(elapsed / 60_000)}m`
  if (elapsed < 86_400_000) return `${Math.floor(elapsed / 3_600_000)}h`
  if (elapsed < 604_800_000) return `${Math.floor(elapsed / 86_400_000)}d`
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(timestamp)
}
</script>

<template>
  <aside
    class="fixed inset-y-0 left-0 z-50 flex w-[min(20rem,88vw)] shrink-0 flex-col overflow-y-auto border-r border-line bg-white shadow-soft transition-[transform,width] duration-200 dark:border-[#24352d] dark:bg-[#0d1612] lg:relative lg:z-20 lg:w-[248px] lg:translate-x-0 lg:shadow-none"
    :class="mobileOpen ? 'translate-x-0' : '-translate-x-full'"
    aria-label="Application navigation"
  >
    <div class="sticky top-0 z-10 flex h-[68px] shrink-0 items-center gap-3 border-b border-line bg-white px-4 dark:border-[#24352d] dark:bg-[#0d1612] lg:px-[18px]">
      <div class="flex min-w-0 flex-1 items-center gap-3">
        <div
          class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-600 text-white shadow-[0_6px_16px_rgba(22,139,98,0.18)]"
          aria-hidden="true"
        >
          <Cloud :size="21" :stroke-width="1.9" />
        </div>
        <div class="min-w-0 flex-1">
          <p class="truncate text-sm font-semibold tracking-[-0.01em] text-copy dark:text-[#f0f6f2]">
            {{ appName }}
          </p>
          <p class="mt-0.5 text-[10px] font-medium uppercase tracking-[0.14em] text-muted dark:text-[#7f9589]">
            Monitoring System
          </p>
        </div>
      </div>
      <button
        type="button"
        class="ml-auto inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted transition hover:bg-canvas hover:text-copy focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:hover:bg-[#17241e] dark:hover:text-white lg:hidden"
        aria-label="Close navigation"
        @click="emit('close-mobile')"
      >
        <X :size="19" />
      </button>
    </div>

    <nav class="space-y-1 px-3 pb-5 pt-2" aria-label="Main navigation">
      <p class="px-3 pb-1 pt-4 text-[9px] font-semibold uppercase tracking-[0.16em] text-muted/75 dark:text-[#71857a]">Infrastructure</p>
      <button
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus:outline-none focus:ring-2 focus:ring-brand-600/30"
        :class="activePage === 'network'
          ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]'
          : 'text-[#65736c] hover:bg-canvas hover:text-copy dark:text-[#8ea097] dark:hover:bg-[#17241e] dark:hover:text-white'"
        title="Network Monitoring"
        @click="emit('navigate-network')"
      >
        <Network :size="17" class="shrink-0" />
        <span>Network Monitoring</span>
      </button>
      <button
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus:outline-none focus:ring-2 focus:ring-brand-600/30"
        :class="activePage === 'vps'
          ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]'
          : 'text-[#65736c] hover:bg-canvas hover:text-copy dark:text-[#8ea097] dark:hover:bg-[#17241e] dark:hover:text-white'"
        title="VPS Monitoring"
        @click="emit('navigate-vps')"
      >
        <Server :size="17" class="shrink-0" />
        <span>VPS Monitoring</span>
      </button>
      <button
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus:outline-none focus:ring-2 focus:ring-brand-600/30"
        :class="activePage === 'iot'
          ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]'
          : 'text-[#65736c] hover:bg-canvas hover:text-copy dark:text-[#8ea097] dark:hover:bg-[#17241e] dark:hover:text-white'"
        title="IoT Monitoring"
        @click="emit('navigate-devices')"
      >
        <RadioTower :size="17" class="shrink-0" />
        <span>IoT Monitoring</span>
      </button>
      <p v-if="currentUser?.role === 'admin'" class="px-3 pb-1 pt-4 text-[9px] font-semibold uppercase tracking-[0.16em] text-muted/75 dark:text-[#71857a]">Security</p>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-9 w-full items-center gap-3 rounded-xl px-3 text-[11px] font-medium transition focus:outline-none focus:ring-2 focus:ring-brand-600/30"
        :class="activePage === 'security-overview' ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]' : 'text-[#65736c] hover:bg-canvas hover:text-copy dark:text-[#8ea097] dark:hover:bg-[#17241e] dark:hover:text-white'"
        @click="emit('navigate-security', 'security-overview')"
      ><ShieldCheck :size="16" /><span>Security Overview</span></button>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-9 w-full items-center gap-3 rounded-xl px-3 text-[11px] font-medium transition focus:outline-none focus:ring-2 focus:ring-brand-600/30"
        :class="activePage === 'security-threats' ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]' : 'text-[#65736c] hover:bg-canvas hover:text-copy dark:text-[#8ea097] dark:hover:bg-[#17241e] dark:hover:text-white'"
        @click="emit('navigate-security', 'security-threats')"
      ><Radar :size="16" /><span>Threat Detection</span></button>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-9 w-full items-center gap-3 rounded-xl px-3 text-[11px] font-medium transition focus:outline-none focus:ring-2 focus:ring-brand-600/30"
        :class="activePage === 'security-logs' ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]' : 'text-[#65736c] hover:bg-canvas hover:text-copy dark:text-[#8ea097] dark:hover:bg-[#17241e] dark:hover:text-white'"
        @click="emit('navigate-security', 'security-logs')"
      ><BookOpen :size="16" /><span>Security Logs</span></button>
      <p v-if="currentUser?.role === 'admin'" class="px-3 pb-1 pt-4 text-[9px] font-semibold uppercase tracking-[0.16em] text-muted/75 dark:text-[#71857a]">Intelligence</p>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-11 w-full items-center gap-3 rounded-xl px-3 text-sm font-medium transition focus:outline-none focus:ring-2 focus:ring-brand-600/30"
        :class="activePage === 'chat'
          ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]'
          : 'text-[#65736c] hover:bg-canvas hover:text-copy dark:text-[#8ea097] dark:hover:bg-[#17241e] dark:hover:text-white'"
        title="Chat"
        @click="emit('navigate-chat')"
      >
        <MessageCircle :size="18" class="shrink-0" />
        <span>Hermes Chat</span>
      </button>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-11 w-full items-center gap-3 rounded-xl px-3 text-sm font-medium transition focus:outline-none focus:ring-2 focus:ring-brand-600/30"
        :class="activePage === 'voice'
          ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]'
          : 'text-[#65736c] hover:bg-canvas hover:text-copy dark:text-[#8ea097] dark:hover:bg-[#17241e] dark:hover:text-white'"
        title="Voice"
        @click="emit('navigate-voice')"
      >
        <Mic :size="18" class="shrink-0" />
        <span>Voice Assistant</span>
      </button>
      <p v-if="currentUser?.role === 'admin'" class="px-3 pb-1 pt-4 text-[9px] font-semibold uppercase tracking-[0.16em] text-muted/75 dark:text-[#71857a]">System</p>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-11 w-full items-center gap-3 rounded-xl px-3 text-sm font-medium transition focus:outline-none focus:ring-2 focus:ring-brand-600/30"
        :class="activePage === 'users'
          ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]'
          : 'text-[#65736c] hover:bg-canvas hover:text-copy dark:text-[#8ea097] dark:hover:bg-[#17241e] dark:hover:text-white'"
        title="User Management"
        @click="emit('navigate-users')"
      >
        <Users :size="18" class="shrink-0" />
        <span>User Management</span>
      </button>
    </nav>

    <div v-if="currentUser?.role === 'admin'" class="px-3 pb-3 pt-2 lg:pt-0">
      <button
        type="button"
        class="flex h-11 w-full items-center gap-3 rounded-xl border border-line bg-white px-3 text-sm font-medium text-copy shadow-[0_1px_2px_rgba(23,35,30,0.03)] transition hover:border-[#cddbd3] hover:bg-brand-50 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:border-[#293b32] dark:bg-[#14201b] dark:text-[#e8f0eb] dark:hover:border-[#375044] dark:hover:bg-[#182820]"
        title="New chat"
        @click="emit('new-chat')"
      >
        <Plus :size="18" class="shrink-0" />
        <span>New chat</span>
      </button>
    </div>

    <div v-if="currentUser?.role === 'admin'" class="px-2 pb-3">
      <p
        v-if="conversations.length"
        class="px-3 pb-2 pt-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted/80 dark:text-[#71857a]"
      >
        Recent conversations
      </p>
      <div class="space-y-1">
        <div
          v-for="conversation in conversations"
          :key="conversation.id"
          class="group/item relative"
        >
          <button
            type="button"
            class="flex h-11 w-full items-center gap-3 rounded-xl px-3 text-left text-sm transition focus:outline-none focus:ring-2 focus:ring-brand-600/30"
            :class="conversation.id === activeId
              ? 'bg-brand-50 text-brand-700 dark:bg-brand-600/10 dark:text-[#a0dcc5]'
              : 'text-[#65736c] hover:bg-canvas hover:text-copy dark:text-[#8ea097] dark:hover:bg-[#17241e] dark:hover:text-white'"
            :title="conversation.title"
            @click="emit('select', conversation.id)"
          >
            <MessageSquare :size="17" class="shrink-0" />
            <span
              class="min-w-0 flex-1 truncate pr-10"
            >
              {{ conversation.title }}
            </span>
            <span
              class="absolute right-3 shrink-0 text-[10px] text-muted/70 transition-opacity group-hover/item:opacity-0 dark:text-[#60736a]"
            >
              {{ relativeTime(conversation.updatedAt) }}
            </span>
          </button>
          <button
            type="button"
            class="absolute right-2 top-2 inline-flex h-7 w-7 items-center justify-center rounded-lg text-muted/70 opacity-100 transition hover:bg-red-50 hover:text-red-600 focus:outline-none focus:ring-2 focus:ring-red-300 dark:hover:bg-red-950/30 dark:hover:text-red-400 sm:opacity-0 sm:group-hover/item:opacity-100 sm:focus:opacity-100"
            aria-label="Delete conversation"
            @click="emit('delete', conversation.id)"
          >
            <Trash2 :size="14" />
          </button>
        </div>
      </div>
    </div>

    <div v-else class="pb-3" />

  </aside>
</template>
