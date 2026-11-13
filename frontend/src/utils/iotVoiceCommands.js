const COMMANDS = new Map([
  ['turn on the led', { locale: 'en', requested: { led: 'ON' } }],
  ['turn off the led', { locale: 'en', requested: { led: 'OFF' } }],
  ['turn on the buzzer', { locale: 'en', requested: { buzzer: 'ON' } }],
  ['turn off the buzzer', { locale: 'en', requested: { buzzer: 'OFF' } }],
  ['turn everything on', { locale: 'en', requested: { led: 'ON', buzzer: 'ON' } }],
  ['turn everything off', { locale: 'en', requested: { led: 'OFF', buzzer: 'OFF' } }],
  ['nyalakan led', { locale: 'id', requested: { led: 'ON' } }],
  ['matikan led', { locale: 'id', requested: { led: 'OFF' } }],
  ['nyalakan buzzer', { locale: 'id', requested: { buzzer: 'ON' } }],
  ['matikan buzzer', { locale: 'id', requested: { buzzer: 'OFF' } }],
  ['nyalakan semuanya', { locale: 'id', requested: { led: 'ON', buzzer: 'ON' } }],
  ['matikan semuanya', { locale: 'id', requested: { led: 'OFF', buzzer: 'OFF' } }],
])

function normalizeTranscript(text) {
  return String(text || '')
    .normalize('NFKC')
    .toLocaleLowerCase()
    .replace(/[.,!?;:]+/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

export function matchIotVoiceCommand(text) {
  const match = COMMANDS.get(normalizeTranscript(text))
  return match ? { locale: match.locale, requested: { ...match.requested } } : null
}

export function iotVoiceSuccess(intent) {
  const { requested, locale } = intent
  if (requested.led && requested.buzzer) {
    if (locale === 'id') {
      return requested.led === 'ON'
        ? 'LED dan buzzer sekarang menyala.'
        : 'LED dan buzzer sekarang mati.'
    }
    return requested.led === 'ON'
      ? 'The LED and buzzer are now on.'
      : 'The LED and buzzer are now off.'
  }
  const device = requested.led ? 'LED' : 'buzzer'
  const state = requested.led || requested.buzzer
  if (locale === 'id') return `${device} sekarang ${state === 'ON' ? 'menyala' : 'mati'}.`
  return `The ${device} is now ${state.toLowerCase()}.`
}

export function iotVoiceFailure(intent, error) {
  const offline =
    error?.code === 'DEVICE_OFFLINE' || /offline|not reporting as online/i.test(error?.message || '')
  const unconfirmed = error?.code === 'CONFIRMATION_TIMEOUT'
  if (intent.locale === 'id') {
    if (offline) return 'Perintah tidak dapat dijalankan. Perangkat sedang offline.'
    if (unconfirmed) return 'Perintah terkirim, tetapi status perangkat belum dapat dikonfirmasi.'
    return 'Perintah tidak dapat dikirim ke perangkat.'
  }
  if (offline) return 'Unable to complete the command. The device is currently offline.'
  if (unconfirmed) return 'The command was sent, but the device state could not be confirmed.'
  return 'Unable to send the command to the device.'
}
