# AI-CHAT-BOT

This project now includes a small Netlify-ready web chat for Jarvis.

## Files

- `public/index.html` - chat UI
- `public/styles.css` - styling
- `public/app.js` - browser logic that sends chat messages
- `netlify/functions/chat.js` - serverless function that calls the OpenAI Responses API
- `netlify.toml` - Netlify publish/functions config

## Local setup

1. Copy `.env.example` to `.env`.
2. Set `OPENAI_API_KEY` to your OpenAI API key.
3. Optional: change `OPENAI_MODEL` if you want a different model.
4. Run the site with Netlify Dev:

```bash
netlify dev
```

The UI will post to `/.netlify/functions/chat`, and the function will call OpenAI from the server side so your API key stays private.

For a real Netlify deploy, add `OPENAI_API_KEY` and `OPENAI_MODEL` in the Netlify dashboard environment settings too.
