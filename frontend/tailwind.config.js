/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#fff4f5',
          100: '#fde8ea',
          200: '#f9cdd2',
          300: '#f0a5ad',
          400: '#d96875',
          500: '#ba3b48',
          600: '#9e2a35',
          700: '#83202b',
          800: '#6e1823',
          900: '#57121b',
          950: '#300b0f',
        },
        accent: {
          50: '#fffceb',
          100: '#fff7cc',
          200: '#ffee91',
          300: '#ffe45a',
          400: '#ffd815',
          500: '#e6bd00',
          600: '#b89100',
          700: '#8a6b00',
          800: '#654e00',
          900: '#453600',
          950: '#292000',
        },
        canvas: '#fbf7f7',
        line: '#eadcdd',
        copy: '#341419',
        muted: '#756568',
        ink: {
          950: '#09090b',
        },
      },
      boxShadow: {
        soft: '0 12px 36px rgba(0, 0, 0, 0.12)',
        panel: '0 1px 2px rgba(52, 20, 25, 0.04), 0 8px 24px rgba(52, 20, 25, 0.07)',
        lift: '0 12px 30px rgba(131, 32, 43, 0.18)',
      },
    },
  },
  plugins: [],
}
