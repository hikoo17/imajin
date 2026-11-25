<script setup>
import { computed, ref } from 'vue'
import { AlertCircle, BookOpen, Moon, Radar, RefreshCw, ShieldAlert, ShieldCheck, Sun } from '@lucide/vue'
import AccountMenu from '../components/AccountMenu.vue'
import ChatSidebar from '../components/ChatSidebar.vue'
import IncidentManagementPanel from '../components/IncidentManagementPanel.vue'
import MobileBrandMark from '../components/MobileBrandMark.vue'
import SecurityLogsPanel from '../components/SecurityLogsPanel.vue'
import SecurityOverviewPanel from '../components/SecurityOverviewPanel.vue'
import ThreatDetectionPanel from '../components/ThreatDetectionPanel.vue'
import { useSecurity } from '../composables/useSecurity'

const props = defineProps({
  section: { type: String, default: 'security-overview' },
  conversations: { type: Array, default: () => [] },
  activeId: { type: String, default: null },
  appName: { type: String, default: 'IMAJIN' },
  theme: { type: String, default: 'dark' },
  sidebarCollapsed: Boolean,
  mobileSidebarOpen: Boolean,
  currentUser: { type: Object, required: true },
})

const emit = defineEmits([
  'open-sidebar',
  'close-sidebar',
  'new-chat',
  'select-chat',
  'delete-chat',
  'toggle-theme',
  'toggle-sidebar',
  'open-chat',
  'open-voice',
  'open-devices',
  'open-network',
  'open-vps',
  'open-users',
  'open-security',
  'logout',
])

const {
  overview,
  rules,
  health,
  loading,
  error,
  socketState,
  revision,
  savingRuleId,
  refresh,
  saveRule,
  clearError,
} = useSecurity()

const tabs = [
  { id: 'security-overview', label: 'Overview', icon: ShieldCheck },
  { id: 'security-incidents', label: 'Insiden', icon: ShieldAlert },
  { id: 'security-threats', label: 'Threat detection', icon: Radar },
  { id: 'security-logs', label: 'Security logs', icon: BookOpen },
]

const logPreset = ref(null)
const effectiveSection = computed(() => props.section)
const title = computed(() => tabs.find((tab) => tab.id === effectiveSection.value)?.label || 'Security')
const description = computed(() => ({
  'security-overview': 'Ringkasan ancaman aktif dan panduan penanganan dari Hermes',
  'security-incidents': 'Investigasi, evidence, dan status penanganan seluruh insiden',
  'security-threats': 'Deterministic rules and collector synchronization',
  'security-logs': 'Normalized, redacted events from the Ubuntu collector',
}[effectiveSection.value] || 'VPS security monitoring'))

async function handleRuleSave({ ruleId, payload }) {
  try {
    await saveRule(ruleId, payload)
  } catch {
    // The composable exposes a safe API error in the page alert.
  }
}

function navigateSecurity(section) {
  if (section === 'security-logs') logPreset.value = null
  emit('open-security', section)
}

function handleQuickAction({ action, sourceIp }) {
  if (action === 'incidents') {
    emit('open-security', 'security-incidents')
    return
  }

  if (action === 'firewall') {
    logPreset.value = {
      key: `firewall-${Date.now()}`,
      label: sourceIp ? `Firewall · ${sourceIp}` : 'Firewall events',
      search: sourceIp || '',
      source: 'kernel-journal',
      eventType: 'firewall_block',
    }
    emit('open-security', 'security-logs')
    return
  }

  if (action === 'block-history') {
    logPreset.value = {
      key: `blocks-${Date.now()}`,
      label: 'Riwayat blokir Fail2ban',
      search: '',
      source: 'fail2ban-journal',
      eventType: 'fail2ban_ban',
    }
    emit('open-security', 'security-logs')
  }
}

function handleIncidentUpdated() {
  refresh({ quiet: true }).catch(() => {})
}

</script>

<template>
  <div class="flex h-[100dvh] overflow-hidden bg-canvas text-copy dark:bg-[#17362b] dark:text-[#f2f5ea]">
    <Transition name="fade">
      <button v-if="mobileSidebarOpen" type="button" class="fixed inset-0 z-40 bg-[#1a4033]/35 backdrop-blur-[1px] lg:hidden" aria-label="Close navigation" @click="$emit('close-sidebar')" />
    </Transition>

    <ChatSidebar
      :conversations="conversations"
      :active-id="activeId"
      :collapsed="sidebarCollapsed"
      :mobile-open="mobileSidebarOpen"
      :theme="theme"
      :app-name="appName"
      :current-user="currentUser"
      :active-page="effectiveSection"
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
      @navigate-security="navigateSecurity"
      @logout="$emit('logout')"
    />

    <main class="min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
      <header class="sticky top-0 z-20 flex h-[68px] items-center border-b border-line bg-white/95 px-3 backdrop-blur-xl dark:border-[#315f45] dark:bg-[#16382c]/95 sm:px-6 lg:px-8">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#b3cb76]">Security</p>
          <h1 class="mt-0.5 text-sm font-semibold">{{ title }}</h1>
        </div>
        <AccountMenu :user="currentUser" @manage-users="$emit('open-users')" @logout="$emit('logout')" />
        <button type="button" class="ml-2 inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:text-[#adb9a4] dark:hover:bg-brand-600/10 dark:hover:text-[#c9de98]" :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'" @click="$emit('toggle-theme')">
          <Sun v-if="theme === 'dark'" :size="17" /><Moon v-else :size="17" />
        </button>
      </header>

      <div class="mx-auto w-full max-w-7xl px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-5 sm:px-7 lg:px-8 lg:pb-10 lg:pt-6">
        <section class="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p class="text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#b3cb76]">VPS protection</p>
            <h2 class="mt-1 text-xl font-semibold tracking-[-0.025em]">{{ title }}</h2>
            <p class="mt-1 text-xs text-muted dark:text-[#acb9a4]">{{ description }}</p>
          </div>
          <button type="button" :disabled="loading" :aria-busy="loading" class="inline-flex h-9 items-center gap-2 rounded-xl border border-line bg-white px-3 text-[10px] font-semibold text-muted transition hover:border-brand-200 hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/25 disabled:cursor-wait disabled:opacity-60 dark:border-[#426f4f] dark:bg-[#1d4436] dark:text-[#b0bda8]" @click="refresh()"><RefreshCw :size="13" :class="loading ? 'animate-spin' : ''" /> {{ loading ? 'Memperbarui...' : 'Refresh' }}</button>
        </section>

        <nav class="mt-4 flex gap-1 overflow-x-auto rounded-xl border border-line bg-white p-1 dark:border-[#356845] dark:bg-[#1d4436] lg:hidden" aria-label="Security pages">
          <button v-for="tab in tabs" :key="tab.id" type="button" class="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-lg px-3 text-[9px] font-semibold transition focus:outline-none focus:ring-2 focus:ring-brand-600/25" :class="effectiveSection === tab.id ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#c1d78a]' : 'text-muted dark:text-[#acb9a4]'" @click="navigateSecurity(tab.id)"><component :is="tab.icon" :size="13" />{{ tab.label }}</button>
        </nav>

        <div v-if="error" class="mt-4 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800 dark:border-red-950 dark:bg-red-950/30 dark:text-red-300" role="alert"><AlertCircle :size="16" class="mt-0.5 shrink-0" /><span class="min-w-0 flex-1">{{ error }}</span><button type="button" class="font-semibold underline underline-offset-2" @click="clearError">Close</button></div>

        <div class="mt-4">
          <template v-if="effectiveSection === 'security-overview'">
            <SecurityOverviewPanel
              :overview="overview"
              :health="health"
              :loading="loading"
              :socket-state="socketState"
              @quick-action="handleQuickAction"
            />
          </template>
          <IncidentManagementPanel v-else-if="effectiveSection === 'security-incidents'" :refresh-key="revision" @incident-updated="handleIncidentUpdated" />
          <ThreatDetectionPanel v-else-if="effectiveSection === 'security-threats'" :rules="rules" :saving-rule-id="savingRuleId" @save="handleRuleSave" />
          <SecurityLogsPanel v-else :refresh-key="revision" :preset="logPreset" />
        </div>
      </div>
    </main>
  </div>
</template>
