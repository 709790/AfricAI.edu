# WhatsApp Teacher Assistant

An invite-only academic assistant for teachers. Send a text or photo and get
teaching help in WhatsApp. Ask for an explanation, quiz, parent message or
printable PDF. The assistant adapts to the language of the conversation and
can create materials in a different language on request.

## Set up a test

1. Create a [Gemini API key](https://aistudio.google.com/apikey). Use synthetic
   or anonymized examples while testing with the free tier. Review
   [Google's data terms](https://ai.google.dev/gemini-api/terms) before using
   real classroom materials.
2. In [Meta for Developers](https://developers.facebook.com/apps/), create an
   app with the WhatsApp product. Open **WhatsApp → API Setup**, copy the test
   access token and phone number ID, and add your own phone as a verified test
   recipient. Find the app secret under **App settings → Basic**.
3. Deploy the repository as a [Render Blueprint](https://dashboard.render.com/blueprints)
   using `render.yaml`. The Blueprint provisions a **paid Starter service and
   a 1 GB persistent disk**. Review the quoted price before applying it.
   Alternatively run the included Docker image with an external HTTPS proxy
   and a writable persistent volume at `/app/data`.
4. Enter credentials in the host's private environment settings. On Render,
   the Blueprint prompts for them. They can later be edited under the
   service's **Environment** tab.

| Variable | Value |
| --- | --- |
| `GEMINI_API_KEY` | Key from Google AI Studio |
| `GEMINI_MODEL` | Defaults to `gemini-3.8-flash`. Change if another Flash model performs better for your teachers |
| `META_ACCESS_TOKEN` | WhatsApp test token. Replace before launch with a properly scoped production token |
| `META_PHONE_NUMBER_ID` | The ID shown in WhatsApp API Setup |
| `META_APP_SECRET` | Secret shown in Meta App settings |
| `META_VERIFY_TOKEN` | Render generates this. On another host, use a long random string |
| `TEACHER_NUMBERS` | Comma-separated international numbers including country codes. Begin with your test recipient |

5. In **WhatsApp → Configuration**, set the webhook callback to
   `https://YOUR-SERVICE.onrender.com/webhook`, enter `META_VERIFY_TOKEN`
   as the Verify Token and subscribe to **messages**.
6. From the approved test number, message the Meta test number. Try a text
   quiz, follow up by asking for it as a PDF, send a sample worksheet photo,
   then send `/reset`. Use those same checks before replacing the test
   number with a production WhatsApp Business number.

## Local verification

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m unittest -v
```

PDF tests need DejaVu fonts. Deployment includes Noto fallback fonts for
scripts such as Arabic and Ethiopic. Test sample materials in the languages
your teachers will use before onboarding.

## Operations

- Run one service replica with one worker. SQLite persists the queue, limited
  conversation history and usage counters. Keep the disk attached through
  deploys. Back up the persistent storage with restricted access.
- History expires after seven days. `/reset` clears the conversation. Photo
  bytes are processed in memory and transient webhook content is scrubbed
  after processing. Meta, Gemini, WhatsApp devices and disk backups have
  their own storage and retention behavior. Ask teachers to avoid sending
  student-identifying details.
- Start with 100 model calls/day total and 20 per teacher, resetting at
  midnight UTC. These are request limits. Use reported token volumes and
  provider rates to set launch spend limits. Run `python bot.py stats` to
  inspect rolling usage totals by input type.
- The bot replies to inbound messages and stays inside WhatsApp's customer
  service window. An interrupted or ambiguous delivery is left for the
  teacher to resend, avoiding an automatic duplicate. Logs omit prompt text
  and credentials. The service health endpoint is `/health`.
