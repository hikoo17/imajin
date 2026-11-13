<script setup>
import { computed } from 'vue'
import { AlertCircle, Cpu, LoaderCircle, RefreshCw } from '@lucide/vue'

const props = defineProps({
  catalog: { type: Object, default: null },
  selection: {
    type: Object,
    default: () => ({ provider: null, model: null }),
  },
  disabled: Boolean,
  loading: Boolean,
  error: { type: String, default: '' },
})

const emit = defineEmits(['select', 'refresh'])

function optionKey(provider, model) {
  return `${encodeURIComponent(provider)}::${encodeURIComponent(model)}`
}

const availableSelections = computed(() => {
  const selections = new Map()
  for (const provider of props.catalog?.providers || []) {
    for (const model of provider.models || []) {
      selections.set(optionKey(provider.id, model.id), {
        provider: provider.id,
        model: model.id,
        label: `${provider.name} · ${model.id}`,
      })
    }
  }
  return selections
})

const selectedKey = computed(() => {
  if (!props.selection?.provider || !props.selection?.model) return ''
  return optionKey(props.selection.provider, props.selection.model)
})

const defaultLabel = computed(() => {
  const model = props.catalog?.active_model
  return model ? `Default · ${model}` : 'Hermes default'
})

const selectedLabel = computed(() => {
  if (!selectedKey.value) return defaultLabel.value
  return availableSelections.value.get(selectedKey.value)?.label || defaultLabel.value
})

function handleSelection(event) {
  const key = event.target.value
  if (!key) {
    emit('select', { provider: null, model: null, label: defaultLabel.value })
    return
  }
  const selection = availableSelections.value.get(key)
  if (selection) emit('select', selection)
}
</script>

<template>
  <div
    class="ml-2 flex min-w-0 items-center rounded-xl border border-line bg-canvas/70 p-1 dark:border-[#304239] dark:bg-[#14201b]"
    :title="error || `Model: ${selectedLabel}`"
  >
    <Cpu :size="15" class="ml-1 hidden shrink-0 text-brand-700 dark:text-[#7ec9ad] sm:block" />
    <label class="sr-only" for="hermes-model-selector">Hermes model</label>
    <select
      id="hermes-model-selector"
      :value="selectedKey"
      :disabled="disabled || loading"
      class="h-8 w-28 min-w-0 truncate bg-transparent px-2 text-[11px] font-medium text-copy outline-none disabled:cursor-not-allowed disabled:opacity-60 dark:text-[#edf4f0] sm:w-56"
      @change="handleSelection"
    >
      <option value="">{{ defaultLabel }}</option>
      <optgroup
        v-for="provider in catalog?.providers || []"
        :key="provider.id"
        :label="provider.name"
      >
        <option
          v-for="model in provider.models"
          :key="`${provider.id}:${model.id}`"
          :value="optionKey(provider.id, model.id)"
        >
          {{ model.id }}{{ model.reasoning ? ' · reasoning' : '' }}
        </option>
      </optgroup>
    </select>
    <AlertCircle
      v-if="error && !loading"
      :size="15"
      class="shrink-0 text-amber-600 dark:text-amber-400"
      aria-label="Model catalog unavailable"
    />
    <button
      type="button"
      :disabled="disabled || loading"
      class="hidden h-8 w-8 shrink-0 items-center justify-center rounded-lg text-muted transition hover:bg-white hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/30 disabled:cursor-not-allowed disabled:opacity-50 dark:hover:bg-[#1b2a23] dark:hover:text-[#9edbc4] sm:inline-flex"
      aria-label="Refresh Hermes models"
      title="Refresh models from Hermes"
      @click="emit('refresh')"
    >
      <LoaderCircle v-if="loading" :size="14" class="animate-spin" />
      <RefreshCw v-else :size="14" />
    </button>
  </div>
</template>
