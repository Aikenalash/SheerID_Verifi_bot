# 🤖 Bot 24/7 Online রাখার Guide

## 🎯 Option 1: Railway.app (সবচেয়ে সহজ - FREE)

### প্রয়োজনীয় জিনিস:
1. GitHub account (free)
2. Railway account (free) - https://railway.app

### Steps:

#### Step 1: GitHub এ Code Push করুন
```bash
# Git initialize করুন (যদি না থাকে)
git init
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin YOUR_GITHUB_REPO_URL
git push -u origin main
```

#### Step 2: Railway Setup
1. https://railway.app এ যান
2. "Login with GitHub" করুন
3. "New Project" → "Deploy from GitHub repo" নির্বাচন করুন
4. আপনার repository select করুন
5. Railway automatically detect করবে Python project

#### Step 3: Environment Variables Setup
Railway dashboard এ "Variables" tab এ যান এবং add করুন:
```
BOT_TOKEN=your_bot_token_here
ADMIN_IDS=5113212319
DEPOSIT_ADMIN_ID=5113212319
VERIFY_ADMIN_ID=5113212319
BINANCE_API_KEY=your_key
BINANCE_SECRET_KEY=your_secret
ADMIN_BINANCE_ID=your_binance_id
```

#### Step 4: Deploy
- Railway automatically deploy করবে
- "Deployments" tab এ logs দেখতে পাবেন
- Bot online হয়ে যাবে! ✅

---

## 🎯 Option 2: Render.com (FREE - সহজ)

### Steps:

1. https://render.com এ account তৈরি করুন
2. "New" → "Web Service" নির্বাচন করুন
3. GitHub repo connect করুন
4. Settings:
   - **Name**: telegram-bot
   - **Environment**: Python 3
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `python main.py`
   - **Plan**: Free
5. Environment Variables add করুন (Railway এর মতো)
6. "Create Web Service" click করুন

**⚠️ Important**: Render free tier এ bot sleep হতে পারে (15 min inactivity পরে)। 
এই সমস্যা avoid করতে:
- UptimeRobot.com এ free account তৈরি করুন
- Bot URL এ প্রতি 5 min interval এ ping করুন

---

## 🎯 Option 3: VPS (Best Performance - Paid)

### Recommended VPS:
- **DigitalOcean**: $5/month (1GB RAM)
- **Vultr**: $5/month (1GB RAM)
- **AWS EC2**: Free tier available (1 year)

### VPS Setup Steps:

#### Step 1: VPS Create করুন
- DigitalOcean/Vultr এ account তৈরি করুন
- "Create Droplet/Instance" করুন
- OS: Ubuntu 22.04 LTS
- Plan: $5/month (1GB RAM)

#### Step 2: SSH Connect করুন
```bash
ssh root@YOUR_VPS_IP
```

#### Step 3: Python & Git Install করুন
```bash
apt update
apt upgrade -y
apt install python3 python3-pip git -y
```

#### Step 4: Bot Code Upload করুন
```bash
# Option A: Git থেকে clone করুন
git clone YOUR_GITHUB_REPO_URL
cd telegram-bot

# Option B: FileZilla/WinSCP দিয়ে upload করুন
```

#### Step 5: Dependencies Install করুন
```bash
pip3 install -r requirements.txt
```

#### Step 6: Environment Variables Setup
```bash
nano config.py
# বা .env file ব্যবহার করুন
```

#### Step 7: Bot Run করুন (Background)
```bash
# Screen ব্যবহার করুন
apt install screen -y
screen -S telegram-bot
python3 main.py
# Ctrl+A, D press করুন (detach)

# Bot check করতে:
screen -r telegram-bot
```

#### Step 8: Auto-start on Reboot (Optional)
```bash
# systemd service তৈরি করুন
nano /etc/systemd/system/telegram-bot.service
```

Content:
```ini
[Unit]
Description=Telegram Bot
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/root/telegram-bot
ExecStart=/usr/bin/python3 /root/telegram-bot/main.py
Restart=always

[Install]
WantedBy=multi-user.target
```

Enable করুন:
```bash
systemctl enable telegram-bot
systemctl start telegram-bot
systemctl status telegram-bot
```

---

## 🎯 Option 4: আপনার PC থেকে (Temporary Solution)

### ngrok ব্যবহার করে:

1. https://ngrok.com এ account তৈরি করুন
2. ngrok download করুন
3. ngrok tunnel start করুন:
```bash
ngrok http 8080
```

**⚠️ Warning**: 
- PC সবসময় চালু থাকতে হবে
- Internet connection stable থাকতে হবে
- Free ngrok URL প্রতি restart এ change হবে

---

## 📋 Checklist

### সব Platform এর জন্য:
- [ ] `requirements.txt` আছে
- [ ] `Procfile` আছে (Railway/Render এর জন্য)
- [ ] `config.py` এ sensitive data environment variables এ move করুন
- [ ] Database file (`bot_database.db`) persistent storage এ রাখুন
- [ ] Logs monitor করুন

### Environment Variables:
```
BOT_TOKEN
ADMIN_IDS
DEPOSIT_ADMIN_ID
VERIFY_ADMIN_ID
BINANCE_API_KEY
BINANCE_SECRET_KEY
ADMIN_BINANCE_ID
```

---

## 🚀 Quick Start (Railway - Recommended)

1. GitHub এ code push করুন
2. Railway.app এ login করুন
3. New Project → Deploy from GitHub
4. Environment variables add করুন
5. Deploy! ✅

**Total Time**: 5-10 minutes
**Cost**: FREE

---

## ❓ Help

কোন সমস্যা হলে:
- Railway logs check করুন
- Bot token verify করুন
- Database file permissions check করুন

