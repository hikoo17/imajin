import { ref, watch } from 'vue'

const THEME_KEY = 'hermes-chat-theme'

export function useTheme() {
  const savedTheme = localStorage.getItem(THEME_KEY)
  const theme = ref(savedTheme === 'dark' ? 'dark' : 'light')

  watch(
    theme,
    (value) => {
      const isDark = value === 'dark'
      document.documentElement.classList.toggle('dark', isDark)
      document.documentElement.style.colorScheme = value
      document.querySelector('meta[name="theme-color"]')?.setAttribute(
        'content',
        isDark ? '#341419' : '#fbf7f7',
      )
      localStorage.setItem(THEME_KEY, value)
    },
    { immediate: true },
  )

  const toggleTheme = () => {
    theme.value = theme.value === 'dark' ? 'light' : 'dark'
  }

  return { theme, toggleTheme }
}
