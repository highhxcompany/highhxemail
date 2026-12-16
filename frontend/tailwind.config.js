/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{js,ts,jsx,tsx}", "./components/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          DEFAULT: "#0D1220",
          soft: "#161D30",
          softer: "#1F273D",
        },
        paper: {
          DEFAULT: "#F3F4F8",
          dim: "#E8E9F0",
        },
        ember: {
          50: "#FFF1EC",
          100: "#FFE0D4",
          400: "#FF7A50",
          500: "#FF5D2E",
          600: "#E8471C",
          700: "#C23815",
        },
        mint: {
          50: "#E6FBF5",
          400: "#3DDBAE",
          500: "#16C79A",
          600: "#0FA483",
        },
        slate: {
          450: "#5B6478",
        },
      },
      fontFamily: {
        display: ["var(--font-display)", "sans-serif"],
        body: ["var(--font-body)", "sans-serif"],
        mono: ["var(--font-mono)", "monospace"],
      },
    },
  },
  plugins: [require("@tailwindcss/typography")],
};
