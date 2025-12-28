# 🚀 Bot 24/7 Online রাখার সহজ Guide (বাংলায়)

## ⚡ সবচেয়ে সহজ উপায়: Railway.app (FREE)

### কি কি লাগবে:
1. ✅ GitHub account (free) - https://github.com
2. ✅ Railway account (free) - https://railway.app

---

## 📝 Step-by-Step Instructions:

### Step 1: GitHub এ Code Upload করুন

#### Option A: GitHub Desktop ব্যবহার করে (সবচেয়ে সহজ)
1. https://desktop.github.com থেকে GitHub Desktop download করুন
2. Install করুন এবং login করুন
3. "File" → "Add Local Repository" → আপনার bot folder select করুন
4. "Publish repository" click করুন
5. Repository name দিন (যেমন: `telegram-bot`)
6. "Publish repository" click করুন

#### Option B: Command Line ব্যবহার করে
```bash
# আপনার bot folder এ যান
cd "C:\Telegram Bot"

# Git initialize করুন
git init
git add .
git commit -m "Initial commit"
git branch -M main

# GitHub এ নতুন repository তৈরি করুন (github.com এ)
# তারপর:
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO_NAME.git
git push -u origin main
```

---

### Step 2: Railway Setup

1. **Railway এ যান**: https://railway.app
2. **Login করুন**: "Login with GitHub" button click করুন
3. **New Project**: "New Project" button click করুন
4. **Deploy from GitHub**: "Deploy from GitHub repo" select করুন
5. **Repository Select**: আপনার repository select করুন
6. **Deploy**: Railway automatically detect করবে এবং deploy শুরু করবে

---

### Step 3: Environment Variables Add করুন

Railway dashboard এ:
1. আপনার project click করুন
2. "Variables" tab এ যান
3. "New Variable" click করুন
4. নিচের variables add করুন:

```
BOT_TOKEN = 8305565591:AAGL0joHTCDIGFC3IbBehpoCSCC-IFaiZvQ
ADMIN_IDS = 752893305,5113212319
DEPOSIT_ADMIN_ID = 752893305
VERIFY_ADMIN_ID = 5113212319
BINANCE_API_KEY = oBdLHbppk0neRpFVq8P4WO4AIoASQQKD3UoA80HUUhBCmJvsRRffG50z3AFtEESU
BINANCE_SECRET_KEY = bOtRPKrGKG3ZDsdgckgjwNxg2Gnz5xjmqwImjtdUsg2Hngb6Lr4zfNo9zOIAtbmA
ADMIN_BINANCE_ID = 518997195
```

5. প্রতিটি variable add করার পর "Add" click করুন

---

### Step 4: Deploy Check করুন

1. Railway dashboard এ "Deployments" tab এ যান
2. Logs দেখুন - যদি "Bot starting..." দেখেন, তাহলে সব ঠিক! ✅
3. আপনার Telegram bot test করুন

---

## 🎉 সম্পন্ন!

আপনার bot এখন 24/7 online থাকবে! 

### Important Notes:
- ✅ Railway free tier এ bot সবসময় online থাকবে
- ✅ Code update করতে হলে GitHub এ push করুন, Railway automatically redeploy করবে
- ✅ Logs দেখতে Railway dashboard → Deployments → View Logs

---

## 🔧 যদি সমস্যা হয়:

### Bot start হচ্ছে না:
1. Railway logs check করুন
2. Environment variables সব add করা হয়েছে কিনা verify করুন
3. BOT_TOKEN সঠিক কিনা check করুন

### Database issue:
- Database file (`bot_database.db`) Railway এ automatically create হবে
- যদি data loss হয়, backup রাখুন

---

## 📞 Help:

কোন সমস্যা হলে:
- Railway logs check করুন
- GitHub repository check করুন
- Bot token verify করুন

---

## 🚀 Alternative Options:

### Render.com (Free):
- https://render.com
- Similar process, কিন্তু free tier এ 15 min inactivity পরে sleep হতে পারে

### VPS (Paid - Best):
- DigitalOcean: $5/month
- Vultr: $5/month
- Full control, best performance

**Details**: `DEPLOYMENT_GUIDE.md` file এ দেখুন

