<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { RefreshCw, Shield } from '@lucide/vue'
import { getFirewallPorts, setFirewallPort } from '../services/api'
import { statusSurface } from '../utils/monitoringStatus'
import { confirmAction } from '../utils/sweetAlert'

const props = defineProps({
  target: { type: String, required: true },
})

const rules = ref([])
const configured = ref(false)
const loading = ref(true)
const pending = ref(null)
const error = ref('')
const notice = ref('')
let active = true

const states = {
  open: { label: 'Terbuka', tone: 'normal' },
  closed: { label: 'Tertutup', tone: 'neutral' },
  unavailable: { label: 'Belum terverifikasi', tone: 'warning' },
}

const key = (rule) => `${rule.protocol}/${rule.port}`
const label = (rule) => `${rule.port}/${rule.protocol.toUpperCase()}`

async function refresh() {
  if (pending.value) return
  loading.value = true
  error.value = ''
  notice.value = ''
  try {
    const data = await getFirewallPorts(props.target)
    if (!active) return
    configured.value = data.configured
    rules.value = data.rules
  } catch (requestError) {
    rules.value = []
    error.value = requestError.message || 'Status aturan firewall tidak dapat dimuat.'
  } finally {
    loading.value = false
  }
}

async function change(rule) {
  if (loading.value || pending.value || rule.state === 'unavailable') return
  const opening = rule.state === 'closed'
  const device = props.target === 'vps' ? 'VPS' : 'MikroTik'
  const action = opening ? 'Buka port' : 'Tutup port'
  pending.value = key(rule)
  notice.value = ''
  let sent = false
  try {
    const confirmed = await confirmAction({
      title: `${action} ${label(rule)} pada ${device}?`,
      text: opening
        ? `Aktifkan aturan izin masuk untuk sumber IPv4 ${rule.source}.`
        : `Nonaktifkan aturan izin dari ${rule.source}. Koneksi yang sudah aktif bisa tetap berjalan.`,
      confirmText: action,
      danger: true,
    })
    if (!confirmed || !active) return
    error.value = ''
    sent = true
    const updated = await setFirewallPort(props.target, rule, opening ? 'open' : 'closed')
    if (!active) return
    rules.value = rules.value.map((item) => key(item) === key(rule) ? updated : item)
    notice.value = `Aturan ${label(rule)} ${opening ? 'diaktifkan' : 'dinonaktifkan'}.`
  } catch (requestError) {
    if (!active) return
    error.value = requestError.message || 'Perubahan firewall tidak dapat dipastikan.'
    if (sent) {
      rules.value = rules.value.map((item) => key(item) === key(rule) ? { ...item, state: 'unavailable' } : item)
      error.value += ' Muat ulang status sebelum mencoba lagi.'
    }
  } finally {
    pending.value = null
  }
}

onMounted(refresh)
onBeforeUnmount(() => { active = false })
</script>

<template>
  <section class="monitoring-card mt-4 p-4 sm:p-5" :aria-labelledby="`firewall-ports-${target}`">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h3 :id="`firewall-ports-${target}`" class="flex items-center gap-2 text-sm font-semibold">
          <Shield :size="16" class="monitoring-muted" aria-hidden="true" /> Firewall ports
        </h3>
        <p class="monitoring-muted mt-1 text-xs leading-5">
          Hanya aturan izin masuk IPv4 yang disetujui. Status aturan tidak menjamin port dapat dijangkau.
        </p>
      </div>
      <button type="button" class="monitoring-control inline-flex h-9 items-center gap-2 rounded-xl px-3 text-[11px] font-semibold disabled:opacity-50"
        :disabled="loading || Boolean(pending)" @click="refresh">
        <RefreshCw :size="13" :class="loading ? 'animate-spin' : ''" aria-hidden="true" /> Muat ulang port
      </button>
    </div>

    <p v-if="error" class="mt-3 rounded-xl border px-3 py-2 text-xs" :class="statusSurface.warning" role="alert">{{ error }}</p>
    <p v-if="notice" class="mt-3 rounded-xl border px-3 py-2 text-xs" :class="statusSurface.normal" role="status">{{ notice }}</p>
    <p v-if="loading" class="monitoring-muted mt-4 text-xs" role="status">Memuat status aturan…</p>
    <p v-else-if="!error && !configured" class="monitoring-muted mt-4 text-xs">Kontrol port belum dikonfigurasi untuk perangkat ini.</p>

    <ul v-if="!loading && rules.length" class="mt-3 divide-y divide-line">
      <li v-for="rule in rules" :key="key(rule)" class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3">
        <div>
          <p class="font-mono text-sm font-semibold">{{ label(rule) }}</p>
          <p class="monitoring-muted mt-1 text-xs">Sumber: {{ rule.source }}</p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <span class="rounded-lg border px-2 py-1 text-[11px] font-semibold" :class="statusSurface[states[rule.state].tone]">
            {{ states[rule.state].label }}
          </span>
          <button v-if="rule.state !== 'unavailable'" type="button" class="monitoring-control h-9 rounded-xl px-3 text-[11px] font-semibold disabled:opacity-50"
            :disabled="Boolean(pending)" :aria-label="`${rule.state === 'closed' ? 'Buka' : 'Tutup'} port ${label(rule)}`" @click="change(rule)">
            {{ pending === key(rule) ? 'Menunggu…' : rule.state === 'closed' ? 'Buka port' : 'Tutup port' }}
          </button>
        </div>
      </li>
    </ul>
  </section>
</template>
