# pamoq integrations

Enter platform credentials in `.env.prod` on the VPS using [.env.prod.example](.env.prod.example).
Bootstrap installs the file at `/opt/pamoq/.env.prod`. Keep both copies private and use the
installed file for future changes.

## Get these for production

| Integration | What to get | VPS variable |
| --- | --- | --- |
| Google sign-in | OAuth Web application client ID and secret. Set the authorized redirect URI to `https://pamoq.com/api/v1/auth/google/callback` and configure the consent screen for your users. [Google Cloud credentials](https://console.cloud.google.com/apis/credentials) | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` |
| Brevo | API key with transactional email send access and a verified sender address on your domain. Publish the domain authentication records Brevo supplies. [Brevo API keys](https://app.brevo.com/settings/keys/api) · [Brevo sender setup](https://help.brevo.com/hc/en-us/articles/208836149-Create-a-new-sender-From-name-and-From-email) | `BREVO_API_KEY`, `BREVO_SENDER_EMAIL` |
| Groq | A Groq project API key with inference access. [Groq API keys](https://console.groq.com/keys) | `GROQ_API_KEY` |
| OpenRouter | An API key with credits or appropriate model access. [OpenRouter API keys](https://openrouter.ai/keys) | `OPENROUTER_API_KEY` |
| Gemini | A Gemini API key from Google AI Studio and quota for the intended model. [Google AI Studio API keys](https://aistudio.google.com/apikey) | `GEMINI_API_KEY` |

Set `DATA_REGION` to the region where the VPS stores data. Bootstrap generates
`POSTGRES_PASSWORD` and `PAMOQ_MASTER_KEY`. Back up both values with the database.
For the platform model pool, start with all three keys and change `PLATFORM_MODEL_ORDER`
to set priority. An empty key skips that provider. The deployed app requires at least one key.
Optional model overrides are `GROQ_MODEL`, `OPENROUTER_MODEL`, and `GEMINI_MODEL`.

## Optional workspace integrations

| Integration | Where to configure it |
| --- | --- |
| Workspace AI providers | In **Settings → AI providers**, users can link their own Claude, ChatGPT (OpenAI API), Groq, OpenRouter, or Gemini API key and choose their primary provider. |
| Google Sheets | Public sheets use their URL. For private sheets, use a Google service account with the Sheets API enabled, share the sheet with its email, and add the JSON key in **Settings → Google access**. For a shared platform account, use `GOOGLE_SERVICE_ACCOUNT` on the VPS. [Google Sheets API setup](https://developers.google.com/workspace/sheets/api/quickstart/python) |
| Paystack and Flutterwave | Add the respective secret API key in the workspace connection. [Paystack authentication](https://paystack.com/docs/api/authentication/) · [Flutterwave authentication](https://developer.flutterwave.com/docs/authentication) |
| JSON and CSV URLs and custom APIs | Supply the endpoint and any authentication in the workspace connection. |
| PostgreSQL, MySQL, and MongoDB | Supply a dedicated read-only account and the connection address in the workspace connection. |
| File uploads | Upload a supported file directly in the workspace. |

Workspace credentials are encrypted in the app database. They do not go in the platform env file.

## Infrastructure and CI credentials

- At the DNS provider, point `pamoq.com` at the VPS and allow inbound HTTPS and HTTP.
  Caddy obtains the TLS certificate automatically. [Caddy HTTPS requirements](https://caddyserver.com/docs/automatic-https#hostname-requirements)
- For GitHub Actions, set the dedicated deployment SSH key and pinned server host key in
  Actions secrets. See the variable names and setup in [the deployment guide](docs/DEPLOY.md).
