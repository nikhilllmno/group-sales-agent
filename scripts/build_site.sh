#!/usr/bin/env bash
# Build the hosted site: the Dextr AI dashboard at / and the Group Sales Agent console at /console/.
# Output: site/public (static files) + site/vercel.json, deployed with `npx @insforge/cli deployments deploy site`.
set -euo pipefail
cd "$(dirname "$0")/.."
GSA_API_URL="https://gsa-backend-e3e8670a-3110-4037-a568-b7f1ffa7039c.fly.dev"
INSFORGE_URL="https://px8yd76p.ap-southeast.insforge.app"
ANON_KEY="$(grep -E '^VITE_INSFORGE_ANON_KEY=' console/.env.local | cut -d= -f2-)"  # public anon key
export VITE_GSA_API_URL="$GSA_API_URL" VITE_INSFORGE_URL="$INSFORGE_URL" VITE_INSFORGE_ANON_KEY="$ANON_KEY" VITE_AUTH_DISABLED=0

rm -rf site
(cd frontend && npx vite build --outDir ../site/public --emptyOutDir)
(cd console && CONSOLE_BASE=/console/ npx vite build --outDir ../site/public/console --emptyOutDir)
# prebuilt static files: no build on Vercel, serve public/ as is
cat > site/vercel.json <<'JSON'
{
  "framework": null,
  "installCommand": "echo prebuilt",
  "buildCommand": "echo prebuilt",
  "outputDirectory": "public",
  "rewrites": [
    { "source": "/console/(.*)", "destination": "/console/index.html" },
    { "source": "/(.*)", "destination": "/index.html" }
  ]
}
JSON
echo "built site/ ($(du -sh site | cut -f1))"
