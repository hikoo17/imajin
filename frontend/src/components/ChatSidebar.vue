<script setup>
import {
  BookOpen,
  HardDriveDownload,
  MessageSquare,
  MessageCircle,
  Mic,
  Moon,
  Network,
  Plus,
  Radar,
  RadioTower,
  Server,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Users,
  X,
} from '@lucide/vue'
import imajinLogo from '@imajin-logo'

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
    default: 'IMAJIN',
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

const selectedLink = 'bg-sky-50 text-sky-800 dark:bg-sky-950/60 dark:text-sky-200'
const idleLink = 'text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-white'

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
    class="fixed inset-y-0 left-0 z-50 flex w-[min(20rem,88vw)] shrink-0 flex-col overflow-hidden border-r border-slate-200 bg-white text-slate-900 shadow-soft transition-[transform,width] duration-200 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-100 lg:relative lg:z-20 lg:w-[248px] lg:translate-x-0 lg:shadow-none"
    :class="mobileOpen ? 'translate-x-0' : '-translate-x-full'"
    aria-label="Application navigation"
  >
    <div class="relative z-10 flex h-[68px] shrink-0 items-center justify-center border-b border-slate-200 px-14 dark:border-slate-800">
      <div class="flex min-w-0 items-center justify-center">
        <img
          :src="imajinLogo"
          :alt="`${appName} logo`"
          class="block h-auto w-[126px] max-w-full object-contain"
        />
      </div>
      <button
        type="button"
        class="absolute right-3 inline-flex h-9 w-9 items-center justify-center rounded-lg transition focus-visible:ring-2 focus-visible:ring-sky-500/50 lg:hidden"
        :class="idleLink"
        aria-label="Close navigation"
        @click="emit('close-mobile')"
      >
        <X :size="19" />
      </button>
    </div>

    <div class="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <nav class="space-y-1 px-3 pb-5 pt-2" aria-label="Main navigation">
      <p class="monitoring-muted px-3 pb-1 pt-4 text-[9px] font-semibold uppercase tracking-[0.16em]">Infrastructure</p>
      <button
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'network' ? selectedLink : idleLink"
        :aria-current="activePage === 'network' ? 'page' : undefined"
        title="Network Monitoring"
        @click="emit('navigate-network')"
      >
        <Network :size="17" class="shrink-0" />
        <span>Network Monitoring</span>
      </button>
      <button
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'vps' ? selectedLink : idleLink"
        :aria-current="activePage === 'vps' ? 'page' : undefined"
        title="VPS Monitoring"
        @click="emit('navigate-vps')"
      >
        <Server :size="17" class="shrink-0" />
        <span>VPS Monitoring</span>
      </button>
      <button
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'iot' ? selectedLink : idleLink"
        :aria-current="activePage === 'iot' ? 'page' : undefined"
        title="IoT Monitoring"
        @click="emit('navigate-devices')"
      >
        <RadioTower :size="17" class="shrink-0" />
        <span>IoT Monitoring</span>
      </button>
      <p v-if="currentUser?.role === 'admin'" class="monitoring-muted px-3 pb-1 pt-4 text-[9px] font-semibold uppercase tracking-[0.16em]">Security</p>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'security-overview' ? selectedLink : idleLink"
        :aria-current="activePage === 'security-overview' ? 'page' : undefined"
        @click="emit('navigate-security', 'security-overview')"
      ><ShieldCheck :size="17" /><span>Overview</span></button>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'security-incidents' ? selectedLink : idleLink"
        :aria-current="activePage === 'security-incidents' ? 'page' : undefined"
        @click="emit('navigate-security', 'security-incidents')"
      ><ShieldAlert :size="17" /><span>Incidents</span></button>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'security-threats' ? selectedLink : idleLink"
        :aria-current="activePage === 'security-threats' ? 'page' : undefined"
        @click="emit('navigate-security', 'security-threats')"
      ><Radar :size="17" /><span>Threat Detection</span></button>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'security-logs' ? selectedLink : idleLink"
        :aria-current="activePage === 'security-logs' ? 'page' : undefined"
        @click="emit('navigate-security', 'security-logs')"
      ><BookOpen :size="17" /><span>Logs</span></button>
      <p class="monitoring-muted px-3 pb-1 pt-4 text-[9px] font-semibold uppercase tracking-[0.16em]">System</p>
      <a
        v-if="currentUser?.role === 'admin'"
        href="#/backups"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'backups' ? selectedLink : idleLink"
        :aria-current="activePage === 'backups' ? 'page' : undefined"
        title="Backup Downloads"
        @click="emit('close-mobile')"
      >
        <HardDriveDownload :size="17" class="shrink-0" />
        <span>Backups</span>
      </a>
      <button
        v-if="currentUser?.role === 'admin'"
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'users' ? selectedLink : idleLink"
        :aria-current="activePage === 'users' ? 'page' : undefined"
        title="User Management"
        @click="emit('navigate-users')"
      >
        <Users :size="17" class="shrink-0" />
        <span>Users</span>
      </button>
      <button
        type="button"
        role="switch"
        :aria-checked="theme === 'dark'"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="idleLink"
        title="Toggle dark mode"
        @click="emit('toggle-theme')"
      >
        <Moon :size="17" class="shrink-0" />
        <span class="flex-1 text-left">Dark mode</span>
        <span
          class="relative h-5 w-9 shrink-0 rounded-full transition-colors"
          :class="theme === 'dark' ? 'bg-sky-700' : 'bg-slate-400'"
          aria-hidden="true"
        >
          <span
            class="absolute left-0.5 top-0.5 h-4 w-4 rounded-full bg-white shadow-sm transition-transform"
            :class="theme === 'dark' ? 'translate-x-4' : 'translate-x-0'"
          />
        </span>
      </button>
      </nav>

      <section v-if="currentUser?.role === 'admin'" class="mt-auto px-3 pb-3 pt-4" aria-labelledby="intelligence-navigation-heading">
      <p id="intelligence-navigation-heading" class="monitoring-muted px-3 pb-2 text-[9px] font-semibold uppercase tracking-[0.16em]">Intelligence</p>
      <button
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'voice' ? selectedLink : idleLink"
        :aria-current="activePage === 'voice' ? 'page' : undefined"
        title="Voice"
        @click="emit('navigate-voice')"
      >
        <Mic :size="17" class="shrink-0" />
        <span>Voice</span>
      </button>
      <button
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
        :class="activePage === 'chat' ? selectedLink : idleLink"
        :aria-current="activePage === 'chat' ? 'page' : undefined"
        title="Chat"
        @click="emit('navigate-chat')"
      >
        <MessageCircle :size="17" class="shrink-0" />
        <span>Chat</span>
      </button>

      <button
        type="button"
        class="monitoring-control mt-3 flex h-10 w-full items-center gap-3 rounded-xl px-3 text-[12px] font-medium transition hover:bg-slate-100 dark:hover:bg-slate-800"
        title="New chat"
        @click="emit('new-chat')"
      >
        <Plus :size="17" class="shrink-0" />
        <span>New chat</span>
      </button>

      <p
        v-if="conversations.length"
        class="monitoring-muted px-3 pb-2 pt-3 text-[10px] font-semibold uppercase tracking-[0.14em]"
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
            class="flex h-11 w-full items-center gap-3 rounded-xl px-3 text-left text-sm transition focus-visible:ring-2 focus-visible:ring-sky-500/50"
            :class="conversation.id === activeId ? selectedLink : idleLink"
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
              class="monitoring-muted absolute right-3 shrink-0 text-[10px] transition-opacity group-hover/item:opacity-0"
            >
              {{ relativeTime(conversation.updatedAt) }}
            </span>
          </button>
          <button
            type="button"
            class="monitoring-muted absolute right-2 top-2 inline-flex h-7 w-7 items-center justify-center rounded-lg opacity-100 transition hover:bg-red-50 hover:text-red-600 focus:outline-none focus:ring-2 focus:ring-red-300 dark:hover:bg-red-950/30 dark:hover:text-red-400 sm:opacity-0 sm:group-hover/item:opacity-100 sm:focus:opacity-100"
            aria-label="Delete conversation"
            @click="emit('delete', conversation.id)"
          >
            <Trash2 :size="14" />
          </button>
        </div>
      </div>
      </section>

      <div v-else class="mt-auto pb-3" />
    </div>
  </aside>
</template>
