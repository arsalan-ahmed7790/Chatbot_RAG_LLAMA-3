import type { Config } from 'tailwindcss';
import theme from 'tailwindcss/defaultTheme';

export default {
    darkMode: 'class',
    content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
    theme: {
        extend: {
            // Taken from the UET crest
            colors: {
                ink: '#16222e',
                copper: { DEFAULT: '#cd874b', dark: '#8f4f1c' },
                sky: '#d3ecf7',
                steel: '#d0d3dc'
            },
            fontFamily: {
                sans: ['Nunito', ...theme.fontFamily.sans]
            }
        }
    },
    plugins: []
} satisfies Config;
