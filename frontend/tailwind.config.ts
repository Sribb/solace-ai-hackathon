import type { Config } from "tailwindcss";

// The same palette as mysolaceclinic.com (landing/src/styles/tokens.css), under the
// token names the app already uses. Neutrals are warm. Never add a cool gray, and never
// reach for Tailwind's slate/blue/rose: every colour on a screen comes from here.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        primary: {
          DEFAULT: "#0B6B53", // the action colour. 6.5:1 on white.
          container: "#063B2E",
          hover: "#085442",
          fixed: "#E7F4EF",
          dim: "#CDE9DF",
          bright: "#1FBF8F", // decoration only, never text
        },
        secondary: {
          DEFAULT: "#3C5560",
          container: "#DBE5E9",
        },
        night: {
          DEFAULT: "#06181A",
          soft: "#0D211B",
        },
        bed: "#F2F0EB",
        surface: {
          DEFAULT: "#FCFAF7",
          lowest: "#FFFFFF",
          low: "#F7F5F2",
          high: "#E8E5DF",
        },
        ink: "#292827",
        "text-muted": "#66635F",
        line: "rgba(115, 113, 109, 0.2)",
        error: {
          DEFAULT: "#CD0037",
          container: "#FFF0F0",
        },
        warning: {
          DEFAULT: "#A64500",
          container: "#FFF3E1",
        },
        success: {
          DEFAULT: "#0B6B53",
          container: "#E7F4EF",
        },
      },
      fontFamily: {
        sans: ['"Instrument Sans Variable"', "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      // Matched to the landing's variable-font stems, so nothing in the app is heavier
      // than the marketing site.
      fontWeight: {
        normal: "430",
        medium: "530",
        semibold: "580",
        bold: "600",
        extrabold: "640",
      },
      letterSpacing: {
        tight: "-0.02em",
        editorial: "-0.0225em",
        "editorial-tight": "-0.0275em",
      },
      borderRadius: {
        sm: "6px",
        DEFAULT: "8px",
        md: "10px",
        lg: "14px",
        xl: "20px",
        "2xl": "24px",
        "3xl": "32px",
      },
      // Pure-Y shadows with a hairline ring. Offset and blur double each step.
      boxShadow: {
        soft: "0 0 0 1px rgba(71,69,67,0.07), 0 1px 2px rgba(71,69,67,0.05), 0 4px 8px -2px rgba(71,69,67,0.05)",
        card: "0 0 0 1px rgba(71,69,67,0.06), 0 1px 3px -1.5px rgba(71,69,67,0.14), 0 6px 6px -3px rgba(71,69,67,0.05), 0 12px 16px -6px rgba(71,69,67,0.06)",
        lifted:
          "0 0 0 1px rgba(71,69,67,0.06), 0 3px 3px -1.5px rgba(71,69,67,0.04), 0 12px 12px -6px rgba(71,69,67,0.06), 0 24px 24px -12px rgba(71,69,67,0.08), 0 48px 48px -24px rgba(71,69,67,0.10)",
        glass: "0 -1px 0 rgba(71,69,67,0.08), 0 -12px 32px rgba(71,69,67,0.06)",
      },
      backgroundImage: {
        "primary-gradient": "linear-gradient(180deg, #117A5F 0%, #0B6B53 100%)",
      },
      transitionTimingFunction: {
        hero: "cubic-bezier(.191,.703,.704,.952)",
      },
      keyframes: {
        "pulse-ring": {
          "0%": { boxShadow: "0 0 0 0 rgba(31, 191, 143, 0.38)" },
          "70%": { boxShadow: "0 0 0 28px rgba(31, 191, 143, 0)" },
          "100%": { boxShadow: "0 0 0 0 rgba(31, 191, 143, 0)" },
        },
        rise: {
          from: { opacity: "0", transform: "translateY(8px)" },
          to: { opacity: "1", transform: "none" },
        },
      },
      animation: {
        "pulse-ring": "pulse-ring 1.6s ease-out infinite",
        rise: "rise 0.32s cubic-bezier(.191,.703,.704,.952) both",
      },
    },
  },
  plugins: [],
} satisfies Config;
