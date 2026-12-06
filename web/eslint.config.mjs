import js from "@eslint/js";
import tseslint from "typescript-eslint";

const BQ007 =
  "BQ-007: UI code must not import payments/internal directly; " +
  "it charges the card without marking the order ready. " +
  "Fix: call markOrderReady() from @features/orders/api instead. " +
  "Docs: docs/rules/BQ-007.md";

export default [
  { ignores: ["dist/**", "playwright-report/**", "test-results/**", "tools/**", "playwright.config.ts", ".dependency-cruiser.cjs"] },
  {
    // Guarding the guardrail: `eslint-disable` and `/* eslint ... */`
    // comments are ignored, so no file can switch a rule off.
    linterOptions: { noInlineConfig: true, reportUnusedDisableDirectives: "error" },
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/features/payments/**"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["**/payments/internal", "**/payments/internal/**"],
              message: BQ007,
            },
          ],
        },
      ],
    },
  },
  {
    files: ["src/features/*/api.ts"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["**/internal", "**/internal/**"],
              message:
                "BQ-007: a feature's public api.ts must not import or re-export " +
                "internal/ modules; that hands internals to every caller. " +
                "Docs: docs/rules/BQ-007.md",
            },
          ],
        },
      ],
    },
  },
];
