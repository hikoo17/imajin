import { onBeforeUnmount, onMounted, ref } from 'vue'

const ERROR_MESSAGES = {
  'audio-capture': 'No microphone was found. Check your Windows audio input settings.',
  network: 'Voice recognition could not reach the browser speech service.',
  'no-speech': 'No speech was detected. Try again and speak clearly.',
  'not-allowed': 'Microphone access was denied. Allow it in your browser settings and retry.',
  'service-not-allowed': 'Voice recognition is blocked by your browser settings.',
}

export function useSpeechRecognition({ language = 'id-ID', onFinal } = {}) {
  const isSupported = ref(false)
  const isListening = ref(false)
  const transcript = ref('')
  const speechError = ref('')
  const permissionRequested = ref(false)

  let recognition = null
  let sessionCounter = 0
  let activeSessionId = 0
  let submittedSessionId = 0
  let aborting = false
  let submitOnEnd = false

  function submitTranscript(text, sessionId) {
    const normalized = text.trim()
    if (!normalized || submittedSessionId === sessionId) return false

    submittedSessionId = sessionId
    submitOnEnd = false
    transcript.value = normalized
    isListening.value = false
    onFinal?.({ text: normalized, sessionId })
    return true
  }

  function initializeRecognition() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition
    isSupported.value = Boolean(SpeechRecognition)
    if (!SpeechRecognition) return

    recognition = new SpeechRecognition()
    recognition.lang = language
    recognition.continuous = false
    recognition.interimResults = true
    recognition.maxAlternatives = 1

    recognition.onstart = () => {
      isListening.value = true
      speechError.value = ''
    }

    recognition.onresult = (event) => {
      if (aborting) return

      const finalParts = []
      const interimParts = []
      for (let index = 0; index < event.results.length; index += 1) {
        const result = event.results[index]
        const text = result?.[0]?.transcript?.trim()
        if (!text) continue
        if (result.isFinal) finalParts.push(text)
        else interimParts.push(text)
      }

      transcript.value = [...finalParts, ...interimParts].join(' ').trim()

      if (finalParts.length && submitTranscript(finalParts.join(' '), activeSessionId)) {
        try {
          recognition.stop()
        } catch {
          // The browser may already have ended this non-continuous session.
        }
      }
    }

    recognition.onerror = (event) => {
      const code = event.error || 'unknown'
      isListening.value = false
      submitOnEnd = false

      if (code === 'aborted' && aborting) return
      speechError.value = ERROR_MESSAGES[code] || 'Voice recognition failed. Please try again.'
    }

    recognition.onend = () => {
      const shouldSubmit = !aborting && submitOnEnd
      const sessionId = activeSessionId
      isListening.value = false
      aborting = false
      submitOnEnd = false

      if (shouldSubmit) submitTranscript(transcript.value, sessionId)
    }
  }

  function startListening() {
    if (!isSupported.value || !recognition) {
      speechError.value = 'Voice recognition is not supported in this browser. Use text chat instead.'
      return false
    }
    if (isListening.value) return false

    sessionCounter += 1
    activeSessionId = sessionCounter
    aborting = false
    submitOnEnd = true
    transcript.value = ''
    speechError.value = ''
    permissionRequested.value = true
    recognition.lang = language
    isListening.value = true

    try {
      recognition.start()
      return true
    } catch (error) {
      isListening.value = false
      submitOnEnd = false
      speechError.value =
        error?.name === 'InvalidStateError'
          ? 'A voice recognition session is already active.'
          : 'Could not start voice recognition. Please try again.'
      return false
    }
  }

  function stopListening() {
    if (!recognition || !isListening.value) return
    submitOnEnd = true
    try {
      recognition.stop()
    } catch {
      isListening.value = false
    }
  }

  function abortListening({ clear = false } = {}) {
    submitOnEnd = false
    aborting = true
    isListening.value = false
    if (clear) transcript.value = ''
    if (!recognition) return
    try {
      recognition.abort()
    } catch {
      aborting = false
    }
  }

  function clearTranscript() {
    if (!isListening.value) transcript.value = ''
  }

  function clearSpeechError() {
    speechError.value = ''
  }

  onMounted(initializeRecognition)
  onBeforeUnmount(() => {
    abortListening({ clear: true })
    if (recognition) {
      recognition.onstart = null
      recognition.onresult = null
      recognition.onerror = null
      recognition.onend = null
    }
  })

  return {
    isSupported,
    isListening,
    transcript,
    speechError,
    permissionRequested,
    startListening,
    stopListening,
    abortListening,
    clearTranscript,
    clearSpeechError,
  }
}
