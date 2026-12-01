import assert from 'node:assert/strict'
import test from 'node:test'
import { createRenderer, h } from 'vue'
import { useSpeechRecognition } from '../src/composables/useSpeechRecognition.js'

function setup(t) {
  const engines = []
  const received = []
  class Recognition {
    constructor() { engines.push(this) }
    start() { this.onstart?.() }
    abort() { this.aborted = true }
  }

  let micError
  let trackStops = 0
  const globals = {
    window: { webkitSpeechRecognition: Recognition, isSecureContext: true },
    navigator: {
      mediaDevices: {
        async getUserMedia() {
          if (micError) throw micError
          return { getTracks: () => [{ stop: () => { trackStops += 1 } }] }
        },
      },
    },
  }
  for (const [key, value] of Object.entries(globals)) {
    const original = Object.getOwnPropertyDescriptor(globalThis, key)
    Object.defineProperty(globalThis, key, { configurable: true, value })
    t.after(() => original ? Object.defineProperty(globalThis, key, original) : delete globalThis[key])
  }

  const renderer = createRenderer({ createElement: () => ({}), insert() {}, remove() {} })
  let voice
  const app = renderer.createApp({
    setup() {
      voice = useSpeechRecognition({ onFinal: (event) => received.push(event) })
      return () => h('div')
    },
  })
  app.mount({})
  t.after(() => app.unmount())
  return {
    voice, engines, received,
    trackStops: () => trackStops,
    denyMic: () => { micError = { name: 'NotAllowedError' } },
  }
}

function result(transcript, isFinal = false) {
  return { results: [Object.assign([{ transcript }], { isFinal })] }
}

test('Speak sends only finalized words once, after the recognition session ends', (t) => {
  const { voice, engines, received } = setup(t)
  assert.equal(voice.startListening(), true)
  const [engine] = engines
  assert.equal(engine.lang, 'id-ID')
  assert.equal(voice.startListening(), false)
  engine.onresult(result('Halo'))
  assert.equal(voice.transcript.value, 'Halo')
  assert.equal(received.length, 0)
  engine.onresult(result('Halo IMAJIN', true))
  const onEnd = engine.onend
  onEnd()
  onEnd()
  assert.deepEqual(received, [{ text: 'Halo IMAJIN', sessionId: 1 }])
  assert.equal(voice.isListening.value, false)
})

test('an aborted or interim-only session cannot submit a message or end the next session', (t) => {
  const { voice, engines, received } = setup(t)
  voice.startListening()
  const [oldEngine] = engines
  const onResult = oldEngine.onresult
  const onEnd = oldEngine.onend
  voice.abortListening({ clear: true })
  assert.equal(oldEngine.aborted, true)
  assert.equal(voice.startListening(), true)
  onResult(result('obsolete', true))
  onEnd()
  assert.equal(voice.isListening.value, true)
  assert.equal(voice.transcript.value, '')
  engines[1].onresult(result('only interim'))
  engines[1].onend()
  assert.deepEqual(received, [])
  assert.match(voice.speechError.value, /No speech was detected/)
})

test('microphone preflight releases the temporary track and handles permission denial', async (t) => {
  const { voice, trackStops, denyMic } = setup(t)
  assert.equal(await voice.requestMicrophonePermission(), true)
  assert.equal(voice.microphonePermission.value, 'granted')
  assert.equal(trackStops(), 1)
  denyMic()
  assert.equal(await voice.requestMicrophonePermission(), false)
  assert.equal(voice.microphonePermission.value, 'denied')
  assert.equal(voice.microphonePermissionPending.value, false)
  assert.match(voice.speechError.value, /Microphone access was denied/)
})
