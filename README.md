# NeoTowerGameBot

Telegram RPG game inside chat.

## Features
- Heroes
- Tower floors
- Battles
- Player database

## Launch
Install requirements and set BOT_TOKEN.

## Render deployment

- Set `BOT_TOKEN` to the Telegram bot token.
- To use Neon PostgreSQL, set `DATABASE_URL` in Render's environment variables to the **pooled** connection string from the intended Neon branch. Keep the value secret; never commit it to this repository.
- When `DATABASE_URL` is set, the app uses PostgreSQL with TLS. If it is absent, the app uses local SQLite for development.
- Switching from SQLite to Neon creates the required tables but does not automatically copy existing SQLite player data. Back up and migrate existing progress before switching a live bot.
- The health endpoint listens on Render's `PORT`; the worker starts with `python main.py`.

## Local checks

Run `python -m unittest discover -s tests -v` and `python -m compileall -q .`.
