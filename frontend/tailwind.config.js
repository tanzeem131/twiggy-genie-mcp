/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#FFF5EC",
          100: "#FFE8D4",
          200: "#FFCCA3",
          500: "#FC8019",
          600: "#E56F0D",
          700: "#C75A00",
        },
        ink: {
          DEFAULT: "#282C3F",
          muted: "#686B78",
          light: "#93959F",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
      },
      boxShadow: {
        soft: "0 2px 12px rgba(40, 44, 63, 0.06)",
        card: "0 4px 20px rgba(40, 44, 63, 0.08)",
      },
    },
  },
  plugins: [],
};
