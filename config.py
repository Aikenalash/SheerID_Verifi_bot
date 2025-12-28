import os
from dotenv import load_dotenv

load_dotenv()

# Telegram Bot Configuration
# Use environment variable if available, otherwise use hardcoded value (for local dev)
BOT_TOKEN = os.getenv("BOT_TOKEN", "8305565591:AAGL0joHTCDIGFC3IbBehpoCSCC-IFaiZvQ")
BOT_USERNAME = os.getenv("BOT_USERNAME", "SheerID_Verifi_bot")

# Binance Pay Merchant API Keys (NOT regular Binance API keys!)
# IMPORTANT: Get these from Binance Pay Merchant Dashboard, not regular Binance account
# Steps: https://pay.binance.com/ > Merchant Dashboard > Settings > API Management
# Use environment variables for production deployment
BINANCE_API_KEY = os.getenv("BINANCE_API_KEY", "oBdLHbppk0neRpFVq8P4WO4AIoASQQKD3UoA80HUUhBCmJvsRRffG50z3AFtEESU")
BINANCE_SECRET_KEY = os.getenv("BINANCE_SECRET_KEY", "bOtRPKrGKG3ZDsdgckgjwNxg2Gnz5xjmqwImjtdUsg2Hngb6Lr4zfNo9zOIAtbmA")

# ⚠️ NOTE: If you're getting error 400004, you need:
# 1. Binance Pay Merchant Account API keys (not regular Binance API keys)
# 2. Whitelist your server IP: 118.179.124.110 in Merchant Dashboard
# 3. Enable API permissions in Merchant Dashboard

# Admin User IDs
# Use environment variables for production, fallback to hardcoded for local dev
DEPOSIT_ADMIN_ID = int(os.getenv("DEPOSIT_ADMIN_ID", "752893305"))  # Admin for deposit details
VERIFY_ADMIN_ID = int(os.getenv("VERIFY_ADMIN_ID", "5113212319"))  # Admin for verify requests
# ADMIN_IDS can be comma-separated in env: "752893305,5113212319"
admin_ids_str = os.getenv("ADMIN_IDS", "752893305,5113212319")
ADMIN_IDS = [int(uid.strip()) for uid in admin_ids_str.split(",") if uid.strip()]

# Admin Binance ID (where users send payment)
ADMIN_BINANCE_ID = os.getenv("ADMIN_BINANCE_ID", "518997195")  # Admin Binance Pay ID

# Bot Configuration
FREE_WELCOME_CREDITS = 5
MIN_VERIFY_CREDITS = 10
REFERRAL_JOIN_BONUS = 1
REFERRAL_DEPOSIT_BONUS_PERCENT = 0.10  # 10%

# Deposit Rates with bonuses
DEPOSIT_RATES = {
    0.5: {"credits": 5, "bonus": 0},       # $0.5 = 5 credits
    1.0: {"credits": 10, "bonus": 0},      # $1 = 10 credits
    2.0: {"credits": 20, "bonus": 0},      # $2 = 20 credits
    5.0: {"credits": 50, "bonus": 0},      # $5 = 50 credits
    10.0: {"credits": 100, "bonus": 15},   # $10 = 100 credits + 15 free
    20.0: {"credits": 200, "bonus": 30},   # $20 = 200 credits + 30 free
    50.0: {"credits": 500, "bonus": 100},  # $50+ = 500 credits + 100 free
}

# Plans (you can customize these)
PLANS = {
    "1": {"name": "Basic Plan", "description": "Basic verification"},
    "2": {"name": "Premium Plan", "description": "Premium verification"},
    "3": {"name": "Enterprise Plan", "description": "Enterprise verification"},
}

# Database
DATABASE_FILE = "bot_database.db"

