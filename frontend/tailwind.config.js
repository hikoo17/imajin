/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#F3F7EB',
          100: '#E5EED4',
          500: '#719E48',
          600: '#567F38',
          700: '#3C6D38',
        },
        canvas: '#F4F6F0',
        line: '#DFE6D9',
        copy: '#17362B',
        muted: '#667266',
        ink: {
          950: '#09090b',
        },
      },
      boxShadow: {
        soft: '0 12px 36px rgba(0, 0, 0, 0.12)',
        panel: '0 1px 2px rgba(23, 54, 43, 0.04), 0 8px 24px rgba(23, 54, 43, 0.07)',
        lift: '0 12px 30px rgba(60, 109, 56, 0.18)',
      },
    },
  },
  plugins: [],
}
