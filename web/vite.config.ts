import vinext from "vinext";
import { defineConfig } from "vite";

const LOCAL_D1_DATABASE_ID = "00000000-0000-4000-8000-000000000000";

const localBindingConfig = {
  main: "./worker/index.ts",
  compatibility_flags: ["nodejs_compat"],
  d1_databases: [
    {
      binding: "DB",
      database_name: "queryforge-studio-d1",
      database_id: LOCAL_D1_DATABASE_ID,
    },
  ],
  r2_buckets: [
    {
      binding: "UPLOADS",
      bucket_name: "queryforge-studio-r2",
    },
  ],
};

export default defineConfig(async ({ command }) => {
  // Keep Wrangler and Miniflare state project-local. These are non-secret tool
  // settings; application environment belongs in ignored `.env*` files.
  process.env.WRANGLER_WRITE_LOGS ??= "false";
  process.env.WRANGLER_LOG_PATH ??= ".wrangler/logs";
  process.env.MINIFLARE_REGISTRY_PATH ??= ".wrangler/registry";

  // Wrangler snapshots its log path while the Cloudflare plugin is imported.
  const { cloudflare } = await import("@cloudflare/vite-plugin");

  return {
    server: {
      host: "127.0.0.1",
    },
    plugins: [
      vinext(),
      cloudflare({
        inspectorPort: false,
        ...(process.env.STUDIO_STATE_DIR
          ? { persistState: { path: process.env.STUDIO_STATE_DIR } }
          : {}),
        viteEnvironment: { name: "rsc", childEnvironments: ["ssr"] },
        config: {
          ...localBindingConfig,
          // The local Worker has its own environment. Forward this non-secret
          // loopback/backend setting explicitly; hosted vars stay deployment-owned.
          ...(command === "serve" && process.env.QUERYFORGE_API_URL
            ? { vars: { QUERYFORGE_API_URL: process.env.QUERYFORGE_API_URL } }
            : {}),
        },
      }),
    ],
  };
});
