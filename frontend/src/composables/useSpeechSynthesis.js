import { onBeforeUnmount, onMounted, ref } from 'vue'

export function useSpeechSynthesis({ language = 'id-ID' } = {}) {
  const isSupported = ref(false)
  const isSpeaking = ref(false)
  const speakingMessageId = ref(null)
  const speechError = ref('')
  const selectedVoiceName = ref('')

  let voices = []
  let activeToken = 0
  let currentUtterance = null

  function voiceScore(voice) {
    const voiceLanguage = (voice.lang || '').toLowerCase()
    if (voiceLanguage === 'id-id') return 100
    if (voiceLanguage.startsWith('id')) return 90
    if (voiceLanguage.startsWith('ms')) return 70
    if (voice.default) return 30
    return 10
  }

  function loadVoices() {
    if (!isSupported.value) return
    voices = window.speechSynthesis.getVoices()
    const bestVoice = [...voices].sort((left, right) => voiceScore(right) - voiceScore(left))[0]
    selectedVoiceName.value = bestVoice?.name || ''
  }

  function stopSpeaking() {
    activeToken += 1
    currentUtterance = null
    isSpeaking.value = false
    speakingMessageId.value = null
    if (isSupported.value) window.speechSynthesis.cancel()
  }

  function clearSpeechError() {
    speechError.value = ''
  }

  function speak(text, messageId = null) {
    const content = typeof text === 'string' ? text.trim() : ''
    if (!content) return false
    if (!isSupported.value) {
      speechError.value = 'Text-to-speech is not available in this browser.'
      return false
    }

    stopSpeaking()
    speechError.value = ''
    const token = activeToken
    const utterance = new SpeechSynthesisUtterance(content)
    const bestVoice = [...voices].sort((left, right) => voiceScore(right) - voiceScore(left))[0]

    if (bestVoice) {
      utterance.voice = bestVoice
      utterance.lang = bestVoice.lang || language
      selectedVoiceName.value = bestVoice.name
    } else {
      utterance.lang = language
      selectedVoiceName.value = ''
    }
    utterance.rate = 0.98
    utterance.pitch = 1
    utterance.volume = 1

    utterance.onstart = () => {
      if (token !== activeToken) return
      isSpeaking.value = true
      speakingMessageId.value = messageId
    }
    utterance.onend = () => {
      if (token !== activeToken) return
      isSpeaking.value = false
      speakingMessageId.value = null
      currentUtterance = null
    }
    utterance.onerror = (event) => {
      if (token !== activeToken) return
      isSpeaking.value = false
      speakingMessageId.value = null
      currentUtterance = null
      if (!['canceled', 'interrupted'].includes(event.error)) {
        speechError.value = 'Audio playback failed. You can still read the response.'
      }
    }

    currentUtterance = utterance
    isSpeaking.value = true
    speakingMessageId.value = messageId
    try {
      window.speechSynthesis.speak(utterance)
      return true
    } catch {
      isSpeaking.value = false
      speakingMessageId.value = null
      currentUtterance = null
      speechError.value = 'Audio playback failed. You can still read the response.'
      return false
    }
  }

  function initializeSynthesis() {
    isSupported.value =
      'speechSynthesis' in window && typeof window.SpeechSynthesisUtterance !== 'undefined'
    if (!isSupported.value) return
    loadVoices()
    window.speechSynthesis.addEventListener?.('voiceschanged', loadVoices)
  }

  onMounted(initializeSynthesis)
  onBeforeUnmount(() => {
    stopSpeaking()
    window.speechSynthesis?.removeEventListener?.('voiceschanged', loadVoices)
  })

  return {
    isSupported,
    isSpeaking,
    speakingMessageId,
    speechError,
    selectedVoiceName,
    speak,
    stopSpeaking,
    clearSpeechError,
  }
}
