/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: {
          DEFAULT: "#F6F3EC",
          raised: "#FCFAF6",
          sunk: "#EFEAE0",
        },
        ink: {
          DEFAULT: "#1C2430",
          soft: "#3A4452",
          muted: "#667080",
          faint: "#98A0AC",
        },
        line: {
          DEFAULT: "#DED8CB",
          strong: "#C9C1B1",
        },
        teal: {
          DEFAULT: "#0E6F66",
          soft: "#E1EFEC",
          deep: "#0A544D",
          line: "#A9D2CC",
        },
        amber: {
          DEFAULT: "#9A5B12",
          soft: "#F6EAD6",
          line: "#E3C79A",
        },
        brick: {
          DEFAULT: "#A23A2C",
          soft: "#F6E3DF",
          line: "#E6BEB6",
        },
        slateblue: {
          DEFAULT: "#3F5573",
          soft: "#E5EAF1",
          line: "#BFCBDA",
        },
      },
      fontFamily: {
        display: ['"Fraunces"', '"Iowan Old Style"', 'Georgia', 'Cambria', 'serif'],
        sans: ['"Inter"', 'ui-sans-serif', 'system-ui', '-apple-system', '"Segoe UI"', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      boxShadow: {
        sheet: "0 1px 0 rgba(28,36,48,0.04), 0 8px 28px -18px rgba(28,36,48,0.22)",
        lift: "0 1px 0 rgba(28,36,48,0.05), 0 18px 44px -24px rgba(28,36,48,0.30)",
        inset: "inset 0 1px 0 rgba(255,255,255,0.5)",
      },
      borderRadius: {
        xl2: "1.1rem",
      },
      maxWidth: {
        page: "1440px",
      },
    },
  },
  plugins: [],
};
