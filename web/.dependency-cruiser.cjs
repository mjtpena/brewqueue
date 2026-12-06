/** @type {import('dependency-cruiser').IConfiguration} */
module.exports = {
  forbidden: [
    {
      name: "no-deep-feature-imports",
      severity: "error",
      comment:
        "BQ-007: Features may only import another feature's public api.ts barrel.",
      from: { path: "^src/features/([^/]+)/" },
      to: {
        path: "^src/features/[^/]+/(?!api\\.ts$)",
        pathNot: "^src/features/$1/",
      },
    },
    {
      name: "no-app-to-feature-internals",
      severity: "error",
      comment:
        "BQ-007: Code outside src/features may only import a feature's public api.ts barrel.",
      from: { path: "^src/(?!features/)" },
      to: { path: "^src/features/[^/]+/(?!api\\.ts$)" },
    },
    {
      name: "no-public-api-to-internal",
      severity: "error",
      comment:
        "BQ-007: A feature's public api.ts must not import or re-export internal/ modules.",
      from: { path: "^src/features/[^/]+/api\\.ts$" },
      to: { path: "^src/features/[^/]+/internal/" },
    },
    {
      name: "no-circular",
      severity: "error",
      from: {},
      to: { circular: true },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    tsConfig: { fileName: "tsconfig.json" },
  },
};
