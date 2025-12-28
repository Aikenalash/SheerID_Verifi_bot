# Telegram Bot - GitHub Deployment

এই folder এ শুধুমাত্র GitHub এ upload করার জন্য প্রয়োজনীয় files আছে।

## 📁 Files Included:

- `main.py` - Main bot file
- `handlers.py` - All bot handlers
- `database.py` - Database operations
- `config.py` - Configuration (environment variables ব্যবহার করুন)
- `binance_pay.py` - Binance Pay integration
- `requirements.txt` - Python dependencies
- `Procfile` - Railway/Render deployment
- `runtime.txt` - Python version
- `railway.json` - Railway configuration
- `render.yaml` - Render configuration
- `.gitignore` - Git ignore rules
- `DEPLOYMENT_GUIDE.md` - Deployment guide
- `QUICK_START_BENGALI.md` - বাংলা quick start guide

## 🚀 Deployment Steps:

1. এই folder এর সব files GitHub এ push করুন
2. Railway.app বা Render.com এ deploy করুন
3. Environment variables add করুন (config.py দেখুন)

## ⚠️ Important:

- Database file (`bot_database.db`) GitHub এ upload করবেন না
- Sensitive data (API keys, tokens) environment variables এ রাখুন
- `.env` file GitHub এ upload করবেন না

## 📝 Environment Variables Needed:

```
BOT_TOKEN
ADMIN_IDS
DEPOSIT_ADMIN_ID
VERIFY_ADMIN_ID
BINANCE_API_KEY
BINANCE_SECRET_KEY
ADMIN_BINANCE_ID
```

Details: `QUICK_START_BENGALI.md` file দেখুন

