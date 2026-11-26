<script setup>
import { computed, ref } from 'vue'
import { AlertCircle, Moon, RefreshCw, Sun } from '@lucide/vue'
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
  { id: 'security-overview', label: 'Overview' },
  { id: 'security-incidents', label: 'Insiden' },
  { id: 'security-threats', label: 'Threat detection' },
  { id: 'security-logs', label: 'Security logs' },
]

const logPreset = ref(null)
const effectiveSection = computed(() => props.section)
const title = computed(() => tabs.find((tab) => tab.id === effectiveSection.value)?.label || 'Security')
const description = computed(() => ({
  'security-overview': 'Ringkasan ancaman aktif dan panduan penanganan dari Hermes',
  'security-incidents': 'Investigasi, evidence, dan status penanganan seluruh insiden',
  'security-threats': 'Deterministic rules and collector synchronization',
  'security-logs': 'Normalized, redacted events from the VPS and MikroTik collectors',
}[effectiveSection.value] || 'Infrastructure security monitoring'))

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

function handleQuickAction({ action, sourceIp, incidentType }) {
  const mikrotikIncident = String(incidentType || '').startsWith('mikrotik_')
  if (action === 'incidents') {
    emit('open-security', 'security-incidents')
    return
  }

  if (action === 'firewall') {
    logPreset.value = {
      key: `firewall-${Date.now()}`,
      label: sourceIp
        ? `${mikrotikIncident ? 'MikroTik firewall' : 'Firewall'} · ${sourceIp}`
        : 'Firewall events',
      search: sourceIp || '',
      source: mikrotikIncident ? 'mikrotik-firewall' : 'kernel-journal',
      eventType: mikrotikIncident ? 'mikrotik_firewall_drop' : 'firewall_block',
    }
    emit('open-security', 'security-logs')
    return
  }

  if (action === 'block-history') {
    logPreset.value = {
      key: `blocks-${Date.now()}`,
      label: mikrotikIncident ? 'Riwayat drop MikroTik' : 'Riwayat blokir Fail2ban',
      search: '',
      source: mikrotikIncident ? 'mikrotik-firewall' : 'fail2ban-journal',
      eventType: mikrotikIncident ? 'mikrotik_firewall_drop' : 'fail2ban_ban',
    }
    emit('open-security', 'security-logs')
  }
}

function handleIncidentUpdated() {
  refresh({ quiet: true }).catch(() => {})
}

</script>

<template>
  <div class="flex h-[100dvh] overflow-hidden bg-canvas text-copy dark:bg-[#341419] dark:text-[#fff7f7]">
    <Transition name="fade">
      <button v-if="mobileSidebarOpen" type="button" class="fixed inset-0 z-40 bg-[#3d1015]/35 backdrop-blur-[1px] lg:hidden" aria-label="Close navigation" @click="$emit('close-sidebar')" />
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
      <header class="sticky top-0 z-20 flex h-[68px] items-center border-b border-line bg-white/95 px-3 backdrop-blur-xl dark:border-[#64252d] dark:bg-[#2b0b0f]/95 sm:px-6 lg:px-8">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-accent-300">Security</p>
          <h1 class="mt-0.5 text-sm font-semibold">{{ title }}</h1>
        </div>
        <AccountMenu :user="currentUser" @manage-users="$emit('open-users')" @logout="$emit('logout')" />
        <button type="button" class="ml-2 inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:text-[#dac1c4] dark:hover:bg-brand-600/10 dark:hover:text-[#fbd1d5]" :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'" @click="$emit('toggle-theme')">
          <Sun v-if="theme === 'dark'" :size="17" /><Moon v-else :size="17" />
        </button>
      </header>

      <div class="mx-auto w-full max-w-7xl px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-5 sm:px-7 lg:px-8 lg:pb-10 lg:pt-6">
        <section class="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p class="text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-accent-300">VPS &amp; MikroTik protection</p>
            <h2 class="mt-1 text-xl font-semibold tracking-[-0.025em]">{{ title }}</h2>
            <p class="mt-1 text-xs text-muted dark:text-[#d8bfc2]">{{ description }}</p>
          </div>
          <button type="button" :disabled="loading" :aria-busy="loading" class="inline-flex h-9 items-center gap-2 rounded-xl border border-line bg-white px-3 text-[10px] font-semibold text-muted transition hover:border-brand-200 hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/25 disabled:cursor-wait disabled:opacity-60 dark:border-[#83343e] dark:bg-[#431218] dark:text-[#dfc7ca]" @click="refresh()"><RefreshCw :size="13" :class="loading ? 'animate-spin' : ''" /> {{ loading ? 'Memperbarui...' : 'Refresh' }}</button>
        </section>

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
