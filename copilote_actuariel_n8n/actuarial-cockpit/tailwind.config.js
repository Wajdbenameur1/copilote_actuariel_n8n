/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        navy:   { DEFAULT: '#0B1F3A', 50: '#f0f4fa', 100: '#d9e3f0', 500: '#0B1F3A', 700: '#081629' },
        accent: { DEFAULT: '#2563EB', 50: '#eff6ff', 500: '#2563EB', 600: '#1d4ed8', 700: '#1e40af' },
        valid:  { DEFAULT: '#16A34A', 50: '#f0fdf4', 500: '#16A34A' },
        alert:  { DEFAULT: '#F59E0B', 50: '#fffbeb', 500: '#F59E0B' },
        risk:   { DEFAULT: '#DC2626', 50: '#fef2f2', 500: '#DC2626' },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'monospace'],
      },
    },
  },
  plugins: [],
}
