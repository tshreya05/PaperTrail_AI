/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"] },
      colors: {
        ink: "#1E1B4B",
        muted: "#6B6B8D",
        line: "#ECE7FB",
        primary: { DEFAULT: "#5B3FD9", dark: "#4C1D95" },
        canvas: "#F5F3FF",
        supports: { DEFAULT: "#22C55E", bg: "#DCFCE7" },
        contradicts: { DEFAULT: "#EF4444", bg: "#FEE2E2" },
        unaddressed: { DEFAULT: "#F59E0B", bg: "#FEF3C7" },
      },
      boxShadow: { card: "0 4px 24px rgba(76, 29, 149, 0.06)" },
      borderRadius: { "2xl": "16px" },
    },
  },
  plugins: [],
};
