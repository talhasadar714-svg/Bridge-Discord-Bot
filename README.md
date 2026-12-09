# Bridge

**Bridge** is an AI-powered Discord server assistant and utility bot that turns natural language into real server management actions while keeping safety, confirmation, and privacy at the center.

## Features

* **Natural Language Server Management (`/ai`)**
  * Create text channels, delete non-protected channels, send announcements, and bulk-delete recent messages
  * Create roles, assign or remove roles, and delete non-admin/non-managed roles
  * Moderate members (`ban`, `kick`, `timeout`/`mute`, `unmute`) and inspect member details (`member_info`)
  * Check live weather and multi-day forecasts (`get_weather`) without requiring admin permissions or confirmation
* **Multi-Provider AI & Automatic Fallback**
  * Supports **Gemini**, **Claude (Anthropic)**, and **ChatGPT (OpenAI)**
  * Automatically skips unavailable or rate-limited models and falls back across your configured model list
* **Per-Server BYOK (`/settings`)**
  * Server managers with **Manage Server** permission can configure their own provider, API key, and model
  * Keys are validated before saving, masked when displayed, and encrypted at rest using Fernet
* **Safety & Confirmation Guardrails**
  * Destructive or administrative actions show a **Confirm / Cancel** prompt restricted to the requesting user
  * Enforces real Discord permissions, role hierarchy checks, and protection for key server channels
* **Custom Emoji Uploader (`/emoji-ekle` & `/ai` Image Support)**
  * Upload up to **5 images at once** (`PNG`, `JPG`, `GIF`, `WEBP` up to 256 KB each) with automatic name sanitization and collision handling
* **9-Language Support**
  * Automatically detects the user's language and responds in **English, Turkish, German, French, Spanish, Italian, Portuguese, Russian, or Arabic**
 
    ![Bridge Bot Gorsel](Ekran görüntüsü 2026-12-09 015727.png)

## Commands

* `/ai` — Run natural language server actions, check member info, look up weather, or turn attached images into emojis
* `/settings key` — Configure a custom API key, provider, and model for the current server
* `/settings show` — View the server's current AI configuration with a masked key
* `/settings model` — Update and validate the model used with the server's key
* `/settings delete` — Remove the server's custom key and revert to default settings
* `/emoji-ekle` — Add one or up to five image attachments as custom server emojis

## Setup & Installation

1. **Clone or download the repository** and install dependencies:
   ```bash
   pip install -r requirements.txt
