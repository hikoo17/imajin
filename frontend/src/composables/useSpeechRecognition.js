import { onBeforeUnmount, onMounted, ref } from 'vue'

const ERROR_MESSAGES = {
  'audio-capture': 'No microphone was found. Check your device audio input settings.',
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
  const microphonePermission = ref('unknown')
  const microphonePermissionPending = ref(false)

  let Recognition = null
  let activeSession = null
  let permissionStatus = null
  let sessionCounter = 0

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
        speechError.value = 'Could not access the microphone. Check your browser and device privacy settings.'
      }
      return false
    } finally {
      for (const track of stream?.getTracks?.() || []) track.stop()
      microphonePermissionPending.value = false
    }
  }

  function finishSession(session) {
    if (activeSession !== session) return false
    activeSession = null
    isListening.value = false
    session.recognition.onstart = null
    session.recognition.onresult = null
    session.recognition.onerror = null
    session.recognition.onend = null
    return true
  }

  function startListening() {
    if (!Recognition) {
      speechError.value = 'Voice recognition is not supported in this browser. Use text chat instead.'
      return false
    }
    if (activeSession) return false

    transcript.value = ''
    speechError.value = ''
    const recognition = new Recognition()
    const session = { id: ++sessionCounter, recognition, finalText: '' }
    activeSession = session
    recognition.lang = language
    recognition.continuous = false
    recognition.interimResults = true
    recognition.maxAlternatives = 1
    isListening.value = true

    recognition.onstart = () => {
      if (activeSession === session) microphonePermission.value = 'granted'
    }

    recognition.onresult = (event) => {
      if (activeSession !== session) return
      const finalParts = []
      const interimParts = []
      for (const result of Array.from(event.results)) {
        const text = result?.[0]?.transcript?.trim()
        if (text) (result.isFinal ? finalParts : interimParts).push(text)
      }
      session.finalText = finalParts.join(' ')
      transcript.value = [...finalParts, ...interimParts].join(' ')
    }

    recognition.onerror = ({ error }) => {
      if (!finishSession(session)) return
      if (error === 'not-allowed' || error === 'service-not-allowed') {
        microphonePermission.value = 'denied'
      } else if (error === 'audio-capture') {
        microphonePermission.value = 'unavailable'
      }
      speechError.value = ERROR_MESSAGES[error] || 'Voice recognition failed. Please try again.'
    }

    recognition.onend = () => {
      if (!finishSession(session)) return
      transcript.value = session.finalText
      if (session.finalText) onFinal?.({ text: session.finalText, sessionId: session.id })
      else speechError.value = ERROR_MESSAGES['no-speech']
    }

    try {
      recognition.start()
      return true
    } catch (error) {
      finishSession(session)
      speechError.value =
        error?.name === 'InvalidStateError'
          ? 'A voice recognition session is already active.'
          : 'Could not start voice recognition. Please try again.'
      return false
    }
  }

  function abortListening({ clear = false } = {}) {
    if (clear) transcript.value = ''
    const session = activeSession
    if (!session || !finishSession(session)) return
    try {
      session.recognition.abort()
    } catch {
      // The recognition engine may have ended just before abort was called.
    }
  }

  function clearTranscript() {
    if (!isListening.value) transcript.value = ''
  }

  function clearSpeechError() {
    speechError.value = ''
  }

  onMounted(() => {
    Recognition = window.SpeechRecognition || window.webkitSpeechRecognition
    isSupported.value = Boolean(Recognition)
    initializeMicrophonePermission()
  })
  onBeforeUnmount(() => {
    abortListening({ clear: true })
    if (permissionStatus) permissionStatus.onchange = null
  })

  return {
    isSupported,
    isListening,
    transcript,
    speechError,
    microphonePermission,
    microphonePermissionPending,
    requestMicrophonePermission,
    startListening,
    abortListening,
    clearTranscript,
    clearSpeechError,
  }
}
