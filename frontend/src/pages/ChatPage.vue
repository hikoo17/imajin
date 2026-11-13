<script setup>
import ChatHeader from '../components/ChatHeader.vue'
import ChatInput from '../components/ChatInput.vue'
import ChatMessage from '../components/ChatMessage.vue'
import ChatSidebar from '../components/ChatSidebar.vue'
import WelcomeScreen from '../components/WelcomeScreen.vue'

defineProps({
  conversations: { type: Array, default: () => [] },
  activeConversation: { type: Object, default: null },
  activeId: { type: String, default: null },
  title: { type: String, default: 'New chat' },
  appName: { type: String, default: 'TI Junior App' },
  theme: { type: String, default: 'dark' },
  sidebarCollapsed: Boolean,
  mobileSidebarOpen: Boolean,
  isLoading: Boolean,
  maxMessageLength: { type: Number, default: 65_536 },
  currentUser: { type: Object, default: null },
  modelCatalog: { type: Object, default: null },
  modelSelection: { type: Object, default: () => ({ provider: null, model: null }) },
  modelLoading: Boolean,
  modelError: { type: String, default: '' },
})

defineEmits([
  'open-sidebar',
  'close-sidebar',
  'new-chat',
  'select-chat',
  'delete-chat',
  'toggle-theme',
  'toggle-sidebar',
  'open-voice',
  'open-devices',
  'open-network',
  'open-vps',
  'send',
  'retry',
  'approve',
  'open-users',
  'open-security',
  'logout',
  'select-model',
  'refresh-models',
])
</script>

<template>
  <div class="flex h-[100dvh] overflow-hidden bg-canvas text-copy dark:bg-[#0b1210] dark:text-[#edf4f0]">
    <Transition name="fade">
      <button
        v-if="mobileSidebarOpen"
        type="button"
        class="fixed inset-0 z-40 bg-[#101a15]/35 backdrop-blur-[1px] lg:hidden"
        aria-label="Close conversations"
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
      active-page="chat"
      @new-chat="$emit('new-chat')"
      @select="$emit('select-chat', $event)"
      @delete="$emit('delete-chat', $event)"
      @toggle-theme="$emit('toggle-theme')"
      @toggle-collapse="$emit('toggle-sidebar')"
      @close-mobile="$emit('close-sidebar')"
      @navigate-voice="$emit('open-voice')"
      @navigate-devices="$emit('open-devices')"
      @navigate-network="$emit('open-network')"
      @navigate-vps="$emit('open-vps')"
      @navigate-users="$emit('open-users')"
      @navigate-security="$emit('open-security', $event)"
      @logout="$emit('logout')"
    />

    <main class="flex min-w-0 flex-1 flex-col overflow-hidden bg-canvas dark:bg-[#0b1210]">
      <ChatHeader
        :title="title"
        :app-name="appName"
        :theme="theme"
        :current-user="currentUser"
        :model-catalog="modelCatalog"
        :model-selection="modelSelection"
        :model-loading="modelLoading"
        :model-disabled="isLoading"
        :model-error="modelError"
        @open-sidebar="$emit('open-sidebar')"
        @open-voice="$emit('open-voice')"
        @toggle-theme="$emit('toggle-theme')"
        @open-users="$emit('open-users')"
        @logout="$emit('logout')"
        @select-model="$emit('select-model', $event)"
        @refresh-models="$emit('refresh-models')"
      />

      <section data-message-scroller class="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
        <WelcomeScreen v-if="!activeConversation || activeConversation.messages.length === 0" />
        <div v-else class="mx-auto flex w-full max-w-4xl flex-col gap-7 px-4 py-7 sm:gap-9 sm:px-8 sm:py-10 lg:px-10">
          <ChatMessage
            v-for="message in activeConversation.messages"
            :key="message.id"
            :message="message"
            :retry-disabled="isLoading"
            @retry="$emit('retry', $event)"
            @approve="$emit('approve', $event)"
          />
        </div>
      </section>

      <ChatInput
        :disabled="isLoading"
        :max-length="maxMessageLength"
        @send="$emit('send', $event)"
      />
    </main>
  </div>
</template>
