import animate from "tailwindcss-animate";

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Be Vietnam Pro"', "system-ui", "sans-serif"],
        display: ['"Outfit"', '"Be Vietnam Pro"', "sans-serif"],
      },
      colors: {
        cinema: {
          bg: "#090b12",
          surface: "#121624",
          elevated: "#191f32",
          crimson: "#e11d48",
          amber: "#f59e0b",
          emerald: "#10b981",
        },
      },
      borderRadius: {
        lg: "var(--radius-lg)",
        md: "var(--radius-md)",
        sm: "var(--radius-sm)",
      },
    },
  },
  plugins: [animate],
};
