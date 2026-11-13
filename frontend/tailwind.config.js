/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#F3FAF6',
          100: '#EAF6F0',
          500: '#1E9B6D',
          600: '#168B62',
          700: '#116B4D',
        },
        canvas: '#F7F9F8',
        line: '#E8EEEA',
        copy: '#17231E',
        muted: '#647169',
        ink: {
          950: '#09090b',
        },
      },
      boxShadow: {
        soft: '0 12px 36px rgba(0, 0, 0, 0.12)',
        panel: '0 1px 2px rgba(23, 35, 30, 0.03), 0 8px 24px rgba(23, 35, 30, 0.04)',
        lift: '0 12px 30px rgba(17, 107, 77, 0.13)',
      },
    },
  },
  plugins: [],
}
