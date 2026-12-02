# Stillwatch relay and family page

A home device sends a signed alert. The relay saves it and sends a Web Push message to each phone in that home. The family page shows **Mum may need help**. It repeats a ring while the page is open with sound enabled. The first tap on **I am on it** records who answered. Other phones get an update to stop ringing. The home device can read the answer.

## Run the complete local check

Use a Linux shell with Node 24 and at least 8 GB of available memory for the browser. Run these commands from the repository root. They need no account. The first two downloads use the public package and browser servers. The tests use only loopback addresses.

```bash
cd relay/worker
export WRANGLER_SEND_METRICS=false
npm ci
npx playwright install chromium --no-shell
npm test
```

The tests start the Worker and its database locally. They make fresh keys and use a temporary database. The browser runs hidden and muted. A local receiver verifies and decrypts the Worker message. The test then hands that payload to the browser as a push event. It checks the notification, the page at 360 × 640 and 430 × 932, the repeating audio signal, and the answer read by the home. The page test also checks that two phones receive the original alert.

To inspect the local app or call its API by hand, use two terminals in `relay/worker`.

```bash
export WRANGLER_SEND_METRICS=false
npm run local:init
npm run dev
```

```bash
node tools/home.mjs join
node tools/home.mjs alert sample-alert
node tools/home.mjs status sample-alert
```

The page is at `http://127.0.0.1:8787`. Open it to enter the join code, then send the alert. Stop the local server with Ctrl+C. The automated check above substitutes a local push receiver. Manual browser delivery uses the browser's own push service if the browser can reach it. On iPhone and iPad, add the page to the Home Screen and open it there. The operating system controls background notification sound. Open the page and tap **Enable sound** if the browser needs a new gesture before playing the repeating ring. [WebKit push setup](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/)

## Home message contract

The operator provisions each home with its own random 32 byte secret. Store the secret in base64url form in the `homes` table. The local setup generates a sample home and keeps its files out of Git.

| Call | Body and result |
| --- | --- |
| `POST /v1/join` | Send `{}`. Returns 201 with `code` and `expiresAt`. The code works once and expires in 10 minutes. A new code replaces any unused one. |
| `POST /v1/alert` | Send `{"id":"a-unique-id"}`. Returns 201 with the saved alert and `pushed` and `pushFailed` counts. A repeat returns 200 with the saved alert. |
| `GET /v1/status/<id>` | Send an empty body. Returns `id`, `createdAt`, `answeredBy`, and `answeredAt`. Answer fields are null until the first answer. Unknown or expired IDs return 404. |
| `GET /v1/config` | Returns the public push key. |
| `POST /v1/subscribe` | The page sends `{code, name, subscription}`. Returns 201 with a random phone token. |
| `POST /v1/ack` | The page sends `{id}` with `Authorization: Bearer <token>`. Returns the saved answer. `first` tells whether this request recorded it. |

For the three home calls, send `X-Home`, `X-Time` and `X-Signature`. Time is Unix seconds in decimal. The relay accepts clocks within five minutes. Home and alert IDs use up to 64 letters, digits, underscores or hyphens. Use a new ID for each alert. Times in replies are Unix seconds. Alerts can be read from today and the previous day in UTC.

Build the signature input exactly as shown. Each `\n` is one line feed. Append the raw body bytes after the final line feed.

```text
METHOD\nPATH\nHOME\nTIME\n<raw body>
```

Decode the home secret from base64url. Compute HMAC with SHA 256 and send the result as lowercase hex in `X-Signature`. The path has no query string. The relay accepts bodies up to 8 KiB.

## Free limits

| Resource | Cloudflare Free limit | Relay limit |
| --- | --- | --- |
| Worker calls | “100,000/day” | 100,000 ÷ 100 = **1,000 admitted calls per day** across the relay. 1,000 ÷ 10 = **100 per home per day**. |
| Database rows | “5 million / day” read. “100,000 / day” written. | Allow for 32 indexed row reads or writes per admitted call. 1,000 × 32 = **32,000** of each per day for admitted work. |
| Push calls | “50/request” | Four phones per home. At most **four** outbound push calls per alert or answer. Each push has a time limit and follows zero redirects. |
| Database size | “500 MB (Free)” per database. “5 GB (total)” per account. | At most 100 homes, 200 alert slots and four phones per home. The upper estimate is 100 × (200 × 1 KiB + 4 × 4 KiB + 4 KiB) or **about 22 MiB** before database overhead. |

[Worker limits](https://developers.cloudflare.com/workers/platform/limits/) · [D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/) · [D1 limits](https://developers.cloudflare.com/d1/platform/limits/)

The first database step admits or refuses the request before parsing or routing it. An atomic update applies the home cap as soon as the relay identifies and authenticates a home or phone. The home cap counts alerts, status reads, code creation, subscriptions and answers. Each counter resets at midnight UTC. A refused request returns `429`, the capped scope and `Retry-After`. The tests cover requests 101 and 1001.

Refused calls still reach the Worker and check the single relay counter. They do zero database writes once the shared cap is full. Cloudflare stops serving the Worker and database at the account limits on Workers Free. Serve this relay only on a Workers Free account. The static page files are free to serve. A database error stops the API call with 503. Local testing uses zero Cloudflare requests or rows, below half of every account allowance. [Static asset billing](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/) · [D1 free limits](https://developers.cloudflare.com/changelog/post/2026-09-01-d1-free-tier-limit-enforcement/)

## Hosting handoff

The checked in database identifier is for local use. The lane lead supplies the database and provisions the homes. Set the VAPID public key, private key and contact as `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and `VAPID_SUBJECT`. Keep private keys and home secrets out of Git. The loopback receiver setting is for local tests. The relay allows push hosts for Chromium with Google Push, Firefox and Safari. The response counts accepted provider requests. Phone display and sound depend on the connection, browser and operating system.
