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

function isFreeModel(model) {
  return model?.free ?? /(?::free|-free)$/i.test(model?.id || '')
}

function providerHasFreeModels(provider) {
  return (provider?.models || []).some(isFreeModel)
}

function providerLabel(provider) {
  return `${provider.name}${providerHasFreeModels(provider) ? ' · FREE models' : ''}`
}

function modelLabel(model) {
  const labels = [model.id]
  if (isFreeModel(model)) labels.push('FREE')
  if (model.reasoning) labels.push('reasoning')
  return labels.join(' · ')
}

const sortedProviders = computed(() =>
  [...(props.catalog?.providers || [])].sort((left, right) => {
    const freeDifference = Number(providerHasFreeModels(right)) - Number(providerHasFreeModels(left))
    if (freeDifference) return freeDifference
    const currentDifference = Number(right.current === true) - Number(left.current === true)
    if (currentDifference) return currentDifference
    return left.name.localeCompare(right.name)
  }),
)

function sortedModels(provider) {
  return [...(provider.models || [])].sort((left, right) => {
    const freeDifference = Number(isFreeModel(right)) - Number(isFreeModel(left))
    return freeDifference || left.id.localeCompare(right.id)
  })
}

const availableSelections = computed(() => {
  const selections = new Map()
  for (const provider of sortedProviders.value) {
    for (const model of sortedModels(provider)) {
      selections.set(optionKey(provider.id, model.id), {
        provider: provider.id,
        model: model.id,
        label: `${provider.name} · ${modelLabel(model)}`,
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
  if (props.catalog?.default_provider) {
    return props.catalog.default_model
      ? `Default · ${props.catalog.default_model} · FREE`
      : 'Default · No free model available'
  }
  const modelId = props.catalog?.active_model
  const provider = props.catalog?.providers?.find(
    (item) => item.id === props.catalog?.active_provider,
  )
  const model = provider?.models?.find((item) => item.id === modelId)
  return modelId
    ? `Default · ${modelId}${isFreeModel(model || { id: modelId }) ? ' · FREE' : ''}`
    : 'Hermes default'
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
    class="ml-2 flex min-w-0 items-center rounded-xl border border-line bg-inset p-1"
    :title="error || `Model: ${selectedLabel}`"
  >
    <Cpu :size="15" class="ml-1 hidden shrink-0 text-accent-800 dark:text-accent-300 sm:block" />
    <label class="sr-only" for="hermes-model-selector">Hermes model</label>
    <select
      id="hermes-model-selector"
      :value="selectedKey"
      :disabled="disabled || loading"
      class="brand-focus h-8 w-28 min-w-0 truncate rounded-md bg-transparent px-2 text-[11px] font-medium text-copy disabled:cursor-not-allowed disabled:opacity-60 sm:w-56"
      @change="handleSelection"
    >
      <option value="">{{ defaultLabel }}</option>
      <optgroup
        v-for="provider in sortedProviders"
        :key="provider.id"
        :label="providerLabel(provider)"
      >
        <option
          v-for="model in sortedModels(provider)"
          :key="`${provider.id}:${model.id}`"
          :value="optionKey(provider.id, model.id)"
        >
          {{ modelLabel(model) }}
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
      class="brand-focus hidden h-8 w-8 shrink-0 items-center justify-center rounded-lg text-muted transition hover:bg-panel hover:text-copy disabled:cursor-not-allowed disabled:opacity-50 sm:inline-flex"
      aria-label="Refresh Hermes models"
      title="Refresh models from Hermes"
      @click="emit('refresh')"
    >
      <LoaderCircle v-if="loading" :size="14" class="animate-spin" />
      <RefreshCw v-else :size="14" />
    </button>
  </div>
</template>
