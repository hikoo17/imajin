<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { Activity, RefreshCw } from '@lucide/vue'
import { getVpsListeners } from '../services/api'
import { statusDot, statusSurface, statusText } from '../utils/monitoringStatus'

const listeners = ref(null)
const loading = ref(true)
const error = ref('')
let active = true

async function refresh() {
  loading.value = true
  error.value = ''
  try {
    const data = await getVpsListeners()
    if (active) listeners.value = data
  } catch (requestError) {
    if (!active) return
    listeners.value = null
    error.value = requestError.message || 'Daftar port layanan VPS tidak dapat dimuat.'
  } finally {
    if (active) loading.value = false
  }
}

onMounted(refresh)
onBeforeUnmount(() => { active = false })
</script>

<template>
  <section class="monitoring-card p-4 sm:p-5" aria-labelledby="vps-management-services">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h3 id="vps-management-services" class="flex items-center gap-2 text-sm font-semibold">
          <Activity :size="16" class="monitoring-muted" aria-hidden="true" /> Management services
        </h3>
        <p class="monitoring-muted mt-1 text-xs leading-5">
          Port yang sedang dipakai layanan di VPS. Daftar ini tidak menunjukkan izin firewall atau akses dari internet.
        </p>
      </div>
      <button type="button" class="monitoring-control inline-flex h-9 items-center gap-2 rounded-xl px-3 text-[11px] font-semibold disabled:opacity-50"
        :disabled="loading" @click="refresh">
        <RefreshCw :size="13" :class="loading ? 'animate-spin' : ''" aria-hidden="true" /> Muat ulang layanan
      </button>
    </div>

    <p v-if="loading" class="monitoring-muted mt-4 text-xs" role="status">Memuat port layanan…</p>
    <p v-else-if="error" class="mt-3 rounded-xl border px-3 py-2 text-xs" :class="statusSurface.warning" role="alert">{{ error }}</p>
    <template v-else-if="listeners?.ports.length">
      <ul class="mt-4 space-y-2">
        <li v-for="listener in listeners.ports" :key="`${listener.protocol}/${listener.port}`" class="flex items-center gap-3 rounded-xl border border-line p-3">
          <span class="h-2 w-2 shrink-0 rounded-full" :class="statusDot[listener.scope === 'loopback' ? 'neutral' : 'normal']" aria-hidden="true" />
          <div class="min-w-0 flex-1">
            <p class="font-mono text-xs font-semibold">{{ listener.port }}/{{ listener.protocol.toUpperCase() }}</p>
            <p class="monitoring-muted mt-0.5 text-[10px]">{{ listener.protocol === 'tcp' ? 'Listening' : 'UDP terikat' }}</p>
          </div>
          <span class="text-right text-[10px] font-semibold" :class="statusText[listener.scope === 'loopback' ? 'neutral' : 'normal']">
            {{ listener.scope === 'loopback' ? 'Hanya lokal' : 'Antarmuka jaringan' }}
          </span>
        </li>
      </ul>
      <p v-if="listeners.truncated" class="monitoring-muted mt-3 text-xs">Menampilkan {{ listeners.ports.length }} port pertama; daftar dipotong.</p>
    </template>
    <p v-else class="monitoring-muted mt-4 text-xs">Tidak ada port layanan TCP/UDP yang terdeteksi.</p>
  </section>
</template>
