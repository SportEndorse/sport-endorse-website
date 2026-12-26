# `/api/` — Decap CMS GitHub OAuth handler

Two Vercel serverless functions that let non-developers log in to the CMS at
`/admin/` with GitHub, on Vercel (replacing Netlify's `git-gateway`, which
only works on Netlify).

| Route | File | Job |
|---|---|---|
| `/api/auth` | `auth.py` | Redirects the editor to GitHub's consent screen. |
| `/api/callback` | `callback.py` | Exchanges the returned code for a token and hands it to the CMS. |

Both are **Python, standard-library only** — no `requirements.txt`, no
`package.json`. Vercel auto-detects `api/*.py` and runs them with its Python
runtime; they coexist with the static site built by `python3 build.py`.

A third function, `support-chat.py` (`/api/support-chat`), serves the help
centre chat. It is off until configured; see
[Help centre chat](#help-centre-chat-apisupport-chat) at the end of this file.

## One-time setup

**1. Create a GitHub OAuth App**
GitHub → Settings → Developer settings → **OAuth Apps → New OAuth App**
(for an org: the org's Developer settings).

- **Application name:** `Sport Endorse CMS`
- **Homepage URL:** `https://www.sportendorse.com`
- **Authorization callback URL:** `https://www.sportendorse.com/api/callback`

Click **Register**, then **Generate a new client secret**. Copy the **Client ID**
and **Client secret**.

> Testing on the `*.vercel.app` URL before DNS is live? Either register a second
> OAuth App whose callback is `https://<your-project>.vercel.app/api/callback`,
> or add that callback to the same app (GitHub allows one callback per app, so a
> second app is usually cleaner), and temporarily point `base_url` in
> `admin/config.yml` at the `.vercel.app` origin.

**2. Add the secrets to Vercel**
Vercel → Project → **Settings → Environment Variables** (Production, Preview):

| Name | Value |
|---|---|
| `OAUTH_GITHUB_CLIENT_ID` | the Client ID |
| `OAUTH_GITHUB_CLIENT_SECRET` | the Client secret |

Redeploy after adding them (Deployments → ⋯ → Redeploy) so the functions pick
them up.

**3. Point the CMS at these endpoints** — already done in `admin/config.yml`:

```yaml
backend:
  name: github
  repo: OWNER/REPO                       # ← set to the real repo
  branch: main
  base_url: https://www.sportendorse.com # origin serving /api/auth + /api/callback
  auth_endpoint: api/auth
```

Set `repo` to the real `OWNER/REPO`. Give CMS editors **write access** to that
repo (or use a dedicated machine account), since each save commits to `main`.

## How it flows

```
/admin/  →  /api/auth  →  github.com/login/oauth/authorize
                              │ (editor approves)
        GitHub → /api/callback?code=…  →  exchange code for token
                              │
        postMessage handshake hands the token back to the /admin/ window
                              │
        editor saves → commit to main → Vercel rebuilds → live in ~1–2 min
```

## Local testing (optional)

You don't need this deployed to edit content — for local CMS testing run
`npx decap-server` and add `local_backend: true` to `admin/config.yml`. The
OAuth functions are only exercised against the real GitHub App, i.e. on a
deployed Vercel URL.

## Security notes

- The client **secret** lives only in Vercel env vars, never in the repo.
- `auth.py` sets a short-lived, `HttpOnly` `state` cookie; `callback.py` rejects
  any mismatch (CSRF protection).
- `scope` is `repo` so the CMS can commit to a **private** repo. If the repo is
  public, you can narrow it to `public_repo` in `auth.py`.

## Help centre chat (`/api/support-chat`)

`support-chat.py` writes chat answers for the help centre at `/help` using the
Claude API. **It is off until it is configured.** While it is off, the page asks
it `GET /api/support-chat`, gets `{"live": false}`, and answers each question
with the closest help article (keyword search in the browser, no cost). If the
function fails or is slow (30 seconds), the page falls back to the same article
search, so the help centre keeps working.

| Route | Method | Returns |
|---|---|---|
| `/api/support-chat` | `GET` | `{"live": true}` or `{"live": false}` |
| `/api/support-chat` | `POST` `{role, question, history}` | `{answer, sources}` (as in the handoff README) |

Like the OAuth functions it is standard-library Python and calls the API over
plain HTTPS, so it needs no `requirements.txt`.

### Switching it on

1. Decide on the model and the budget (Declan's decision).
2. Set a **monthly spend limit** on the Anthropic account in the Claude Console.
   This is the real cost cap; the per-visitor limit below is best effort only.
3. Add the variables in Vercel → Project → **Settings → Environment Variables**,
   then redeploy:

| Name | Value |
|---|---|
| `ANTHROPIC_API_KEY` | API key from the Claude Console. Server only: never in the page, the repo or a chat. |
| `SUPPORT_CHAT_MODEL` | The model id, e.g. `claude-opus-5-5`, `claude-sonnet-5-5` or `claude-haiku-5-5`. |
| `SUPPORT_CHAT_EFFORT` | Optional. `low` (default), `medium`, `high`, `xhigh`, `max`, or `none` to leave it out. |
| `SUPPORT_CHAT_MAX_TOKENS` | Optional. Cap per answer, default `4000`. |
| `SUPPORT_CHAT_FALLBACKS` | Optional. `off` stops the refusal-fallback option sent for the Opus, Sonnet 5.5 and Fable models. |
| `SUPPORT_CHAT_OFF` | Optional. `1` switches the chat off again without removing the key. |

4. Open `https://www.sportendorse.com/api/support-chat`. It should show
   `{"live": true}`. On `/help`, the line under the chat changes to say answers
   are written by an AI assistant, with the privacy note.

If it still says `false` with both variables set, the function cannot read
`content/help-knowledge-base.json`. Add this to `vercel.json` and redeploy:

```json
"functions": { "api/support-chat.py": { "includeFiles": "content/help-knowledge-base.json" } }
```

### What it does

- Reads the full `content/help-knowledge-base.json` (with the internal notes).
  It keeps the entries for the visitor's user type that are not on hold; Talent
  and Brand also get the `both` entries. The browser only ever gets the stripped
  copy that `build.py` writes to `/help/knowledge-base.json`.
- Sends the prompt from the prototype's `buildPrompt()`, unchanged, split in
  two: the rules and help content as a cached system prompt, and the
  conversation and question as the user message. If the rules in the prototype
  change, change `_system_prompt()` to match.
- Parses the `SOURCES:` line, keeps only ids from that user type's entries (at
  most 3), and strips the line from the answer.
- Validates the request: role, a question of up to 600 characters, the last 6
  history messages, same-site `Origin`, JSON only, 32 KB maximum.
- Limits each visitor IP to 6 questions a minute and 60 a day. Vercel runs
  several copies of a function and they don't share memory, so treat this as
  a brake, not a cap.

### Cost, roughly

With the v1.8 help content (Dec 2026), a Talent or Brand question sends about
11,000 to 12,000 tokens of help content (Agency and University far less), and
an answer is usually a few hundred tokens. The content is cached for 5
minutes, so follow-up questions read it at a small fraction of the price.
As a rough guide, scaled from list prices checked for the smaller v1.2
content, a first question costs about 7 cents on `claude-opus-5-5`, about 4
cents on `claude-sonnet-5-5` and about a fifth of a cent on
`claude-haiku-5-5`, and follow-ups cost less. The cost grows with the help
content. Check current pricing before deciding. Each logged line includes the token usage, so you can check
the real cost.

### Logging

Each question is written as one JSON line to the Vercel function logs
(`"event": "support_chat"`). The line has the role, question, answer, sources,
`not_covered` (no sources: the content did not cover it), the token usage and
the model. Card-like numbers, IBAN-like strings and things like
"password is …" are replaced with `[redacted]`, and IP addresses are not logged.
Vercel keeps runtime logs for a short time only. To keep the `not_covered`
questions for the team, add a log drain (Vercel → Settings → Log Drains) or
storage. The "Did this answer your question?" buttons suggested in the handoff
README need that storage first, so they are not built yet. Mention the chat and
its logging in the privacy policy before switching it on.
