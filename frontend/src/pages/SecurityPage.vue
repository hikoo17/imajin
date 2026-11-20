<script setup>
import { computed, nextTick, ref } from 'vue'
import { AlertCircle, BookOpen, Moon, Radar, RefreshCw, ShieldCheck, Sun } from '@lucide/vue'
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
  appName: { type: String, default: 'TI Junior App' },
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

const incidentPanel = ref(null)
const incidentSection = ref(null)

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
  { id: 'security-threats', label: 'Threat detection', icon: Radar },
  { id: 'security-logs', label: 'Security logs', icon: BookOpen },
]

const effectiveSection = computed(() =>
  props.section === 'security-incidents' ? 'security-overview' : props.section,
)
const title = computed(() => tabs.find((tab) => tab.id === effectiveSection.value)?.label || 'Security')
const description = computed(() => ({
  'security-overview': 'Current VPS threat posture and live activity',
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

async function handlePriorityIncident(incidentId) {
  await nextTick()
  incidentSection.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  incidentPanel.value?.openIncident(incidentId)
}

function handleIncidentUpdated() {
  refresh({ quiet: true }).catch(() => {})
}
</script>

<template>
  <div class="flex h-[100dvh] overflow-hidden bg-canvas text-copy dark:bg-[#0b1210] dark:text-[#edf4f0]">
    <Transition name="fade">
      <button v-if="mobileSidebarOpen" type="button" class="fixed inset-0 z-40 bg-[#101a15]/35 backdrop-blur-[1px] lg:hidden" aria-label="Close navigation" @click="$emit('close-sidebar')" />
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
      @navigate-security="$emit('open-security', $event)"
      @logout="$emit('logout')"
    />

    <main class="min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
      <header class="sticky top-0 z-20 flex h-[68px] items-center border-b border-line bg-white/95 px-3 backdrop-blur-xl dark:border-[#24352d] dark:bg-[#0d1612]/95 sm:px-6 lg:px-8">
        <MobileBrandMark :app-name="appName" class="mr-auto" @open-sidebar="$emit('open-sidebar')" />
        <div class="hidden min-w-0 flex-1 lg:block">
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-[#7ec9ad]">Security</p>
          <h1 class="mt-0.5 text-sm font-semibold">{{ title }}</h1>
        </div>
        <AccountMenu :user="currentUser" @manage-users="$emit('open-users')" @logout="$emit('logout')" />
        <button type="button" class="ml-2 inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted transition hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 dark:text-[#8ea097] dark:hover:bg-brand-600/10 dark:hover:text-[#9edbc4]" :aria-label="theme === 'dark' ? 'Use light mode' : 'Use dark mode'" @click="$emit('toggle-theme')">
          <Sun v-if="theme === 'dark'" :size="17" /><Moon v-else :size="17" />
        </button>
      </header>

      <div class="mx-auto w-full max-w-7xl px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-5 sm:px-7 lg:px-8 lg:pb-10 lg:pt-6">
        <section class="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p class="text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#7ec9ad]">VPS protection</p>
            <h2 class="mt-1 text-xl font-semibold tracking-[-0.025em]">{{ title }}</h2>
            <p class="mt-1 text-[10px] text-muted dark:text-[#81958a]">{{ description }}</p>
          </div>
          <button type="button" :disabled="loading" class="inline-flex h-9 items-center gap-2 rounded-xl border border-line bg-white px-3 text-[10px] font-semibold text-muted transition hover:bg-brand-50 hover:text-brand-700 disabled:opacity-50 dark:border-[#304239] dark:bg-[#111c17] dark:text-[#91a49a]" @click="refresh()"><RefreshCw :size="13" :class="loading ? 'animate-spin' : ''" /> Refresh</button>
        </section>

        <nav class="mt-4 flex gap-1 overflow-x-auto rounded-xl border border-line bg-white p-1 dark:border-[#293b32] dark:bg-[#111c17] lg:hidden" aria-label="Security pages">
          <button v-for="tab in tabs" :key="tab.id" type="button" class="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-lg px-3 text-[9px] font-semibold transition" :class="effectiveSection === tab.id ? 'bg-brand-100 text-brand-700 dark:bg-brand-600/15 dark:text-[#8ed6bb]' : 'text-muted dark:text-[#81958a]'" @click="$emit('open-security', tab.id)"><component :is="tab.icon" :size="13" />{{ tab.label }}</button>
        </nav>

        <div v-if="error" class="mt-4 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800 dark:border-red-950 dark:bg-red-950/30 dark:text-red-300" role="alert"><AlertCircle :size="16" class="mt-0.5 shrink-0" /><span class="min-w-0 flex-1">{{ error }}</span><button type="button" class="font-semibold underline underline-offset-2" @click="clearError">Close</button></div>

        <div class="mt-4">
          <template v-if="effectiveSection === 'security-overview'">
            <SecurityOverviewPanel
              :overview="overview"
              :health="health"
              :loading="loading"
              :socket-state="socketState"
              @handle-incident="handlePriorityIncident"
            />
            <section ref="incidentSection" class="mt-7 scroll-mt-24" aria-labelledby="overview-incidents-title">
              <div class="mb-3">
                <p class="text-[10px] font-semibold uppercase tracking-[0.16em] text-brand-700 dark:text-[#7ec9ad]">Investigation</p>
                <h3 id="overview-incidents-title" class="mt-1 text-lg font-semibold tracking-[-0.02em]">Security incidents</h3>
                <p class="mt-1 text-[10px] text-muted dark:text-[#81958a]">Search, investigate, and update every detected incident without leaving Overview.</p>
              </div>
              <IncidentManagementPanel
                ref="incidentPanel"
                :refresh-key="revision"
                @incident-updated="handleIncidentUpdated"
              />
            </section>
          </template>
          <ThreatDetectionPanel v-else-if="effectiveSection === 'security-threats'" :rules="rules" :saving-rule-id="savingRuleId" @save="handleRuleSave" />
          <SecurityLogsPanel v-else :refresh-key="revision" />
        </div>
      </div>
    </main>
  </div>
</template>
