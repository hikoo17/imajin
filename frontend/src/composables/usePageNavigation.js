import { onBeforeUnmount, onMounted, ref } from 'vue'

const VALID_PAGES = new Set([
  'login',
  'chat',
  'voice',
  'iot',
  'network',
  'vps',
  'users',
  'backups',
  'security-overview',
  'security-threats',
  'security-incidents',
  'security-logs',
])

function pageFromHash() {
  const page = window.location.hash.replace(/^#\/?/, '').split('/')[0]
  if (page === 'devices') return 'iot'
  return VALID_PAGES.has(page) ? page : 'chat'
}

export function usePageNavigation() {
  const currentPage = ref(pageFromHash())

  function syncPage() {
    currentPage.value = pageFromHash()
  }

  function navigate(page) {
    const destination = VALID_PAGES.has(page) ? page : 'chat'
    if (currentPage.value === destination && window.location.hash === `#/${destination}`) return
    window.location.hash = `/${destination}`
    currentPage.value = destination
  }

  onMounted(() => {
    if (window.location.hash === '#/devices') {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#/iot`)
      currentPage.value = 'iot'
      window.addEventListener('hashchange', syncPage)
      return
    }
    if (![...VALID_PAGES].map((page) => `#/${page}`).includes(window.location.hash)) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#/chat`)
      currentPage.value = 'chat'
    }
    window.addEventListener('hashchange', syncPage)
  })

  onBeforeUnmount(() => window.removeEventListener('hashchange', syncPage))

  return { currentPage, navigate }
}
