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
      keyframes: {
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        "rise-in": { from: { opacity: "0", transform: "translateY(12px)" }, to: { opacity: "1", transform: "none" } },
        "slide-in-left": { from: { opacity: "0", transform: "translateX(-32px)" }, to: { opacity: "1", transform: "none" } },
        "slide-in-right": { from: { opacity: "0", transform: "translateX(32px)" }, to: { opacity: "1", transform: "none" } },
      },
      animation: {
        "fade-in": "fade-in 300ms ease-out both",
        "rise-in": "rise-in 350ms cubic-bezier(0.22, 1, 0.36, 1) both",
        "slide-in-left": "slide-in-left 450ms cubic-bezier(0.22, 1, 0.36, 1) both",
        "slide-in-right": "slide-in-right 450ms cubic-bezier(0.22, 1, 0.36, 1) 80ms both",
      },
    },
  },
  plugins: [],
};
