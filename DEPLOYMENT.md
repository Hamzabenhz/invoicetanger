# Deploy to Cloudflare with Neon

This project runs Flask in a Docker container behind a Cloudflare Worker. Cloudflare Containers require a Workers Paid plan. The Worker config is in `wrangler.jsonc`; deployment builds the Dockerfile in this repository.

## Before first deploy

1. **Rotate the Neon database password.** The old connection string was shared in chat, so replace that credential in Neon and use the new pooled connection string as the Cloudflare `DATABASE_URL` secret. Never commit it or put it in `.env.example`.
2. In Cloudflare, connect `benlkadihamza/invoiceapp` to **Workers Builds** and choose `main` as the production branch. Set the build command to `npm ci` and the deploy command to `npm run deploy`.
3. Add these as Worker secrets in Cloudflare (Settings → Variables and Secrets):
   - `DATABASE_URL`: the rotated Neon pooled PostgreSQL connection string (`sslmode=require`).
   - `SECRET_KEY`: a fresh random value. Generate locally with `python -c "import secrets; print(secrets.token_hex(32))"`.
   - `ADMIN_PASSWORD`: a strong initial password for username `admin`. The app creates this account only if the Neon database has no users yet.
4. Commit and push the reviewed project changes to `main`. Workers Builds deploys on each push.

## Local deployment

With Docker running and Wrangler authenticated to the correct Cloudflare account, set the same three secrets with `npx wrangler secret put DATABASE_URL`, `npx wrangler secret put SECRET_KEY`, and `npx wrangler secret put ADMIN_PASSWORD`, then run `npm run deploy`.

## Important storage note

Neon stores database records, but uploaded receipts and generated files currently use the container filesystem. Cloudflare Container disks are ephemeral, so files can disappear when an instance sleeps or is replaced. Configure persistent R2-backed storage for `uploads/` before using receipt uploads in production.
