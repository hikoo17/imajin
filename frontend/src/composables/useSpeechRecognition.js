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
  const microphonePermission = ref('unknown')
  const microphonePermissionPending = ref(false)

  let recognition = null
  let permissionStatus = null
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
      microphonePermission.value = 'granted'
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
      if (code === 'not-allowed' || code === 'service-not-allowed') {
        microphonePermission.value = 'denied'
      } else if (code === 'audio-capture') {
        microphonePermission.value = 'unavailable'
      }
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

  async function initializeMicrophonePermission() {
    if (!window.isSecureContext) {
      microphonePermission.value = 'insecure'
      return
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      microphonePermission.value = 'unavailable'
      return
    }
    if (!navigator.permissions?.query) {
      microphonePermission.value = 'prompt'
      return
    }

    try {
      permissionStatus = await navigator.permissions.query({ name: 'microphone' })
      microphonePermission.value = permissionStatus.state
      permissionStatus.onchange = () => {
        microphonePermission.value = permissionStatus.state
      }
    } catch {
      microphonePermission.value = 'prompt'
    }
  }

  async function requestMicrophonePermission() {
    permissionRequested.value = true
    speechError.value = ''

    if (!isSupported.value) {
      speechError.value = 'Voice recognition is not supported in this browser. Use text chat instead.'
      return false
    }
    if (!window.isSecureContext) {
      microphonePermission.value = 'insecure'
      speechError.value = 'Microphone access requires HTTPS or localhost. Open this app over a secure connection and retry.'
      return false
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      microphonePermission.value = 'unavailable'
      speechError.value = 'This browser cannot request microphone access. Use current Chrome or Edge.'
      return false
    }
    if (microphonePermissionPending.value) return false

    microphonePermissionPending.value = true
    let stream = null
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      microphonePermission.value = 'granted'
      return true
    } catch (error) {
      if (['NotAllowedError', 'PermissionDeniedError', 'SecurityError'].includes(error?.name)) {
        microphonePermission.value = 'denied'
        speechError.value = 'Microphone access was denied. Set Microphone to Allow in your browser site settings, then retry.'
      } else if (['NotFoundError', 'DevicesNotFoundError'].includes(error?.name)) {
        microphonePermission.value = 'unavailable'
        speechError.value = ERROR_MESSAGES['audio-capture']
      } else if (error?.name === 'NotReadableError') {
        microphonePermission.value = 'unavailable'
        speechError.value = 'The microphone is unavailable or is being used by another application.'
      } else {
        microphonePermission.value = 'unavailable'
        speechError.value = 'Could not access the microphone. Check your browser and Windows privacy settings.'
      }
      return false
    } finally {
      for (const track of stream?.getTracks?.() || []) track.stop()
      microphonePermissionPending.value = false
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

  onMounted(() => {
    initializeRecognition()
    initializeMicrophonePermission()
  })
  onBeforeUnmount(() => {
    abortListening({ clear: true })
    if (permissionStatus) permissionStatus.onchange = null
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
    microphonePermission,
    microphonePermissionPending,
    requestMicrophonePermission,
    startListening,
    stopListening,
    abortListening,
    clearTranscript,
    clearSpeechError,
  }
}
