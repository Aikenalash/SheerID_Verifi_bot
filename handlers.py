from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from database import Database
from typing import Optional
from config import (
    ADMIN_IDS, DEPOSIT_ADMIN_ID, VERIFY_ADMIN_ID, FREE_WELCOME_CREDITS,
    MIN_VERIFY_CREDITS, DEPOSIT_RATES, PLANS, DATABASE_FILE, BOT_USERNAME, ADMIN_BINANCE_ID
)
from binance_pay import create_order, query_order, verify_payment_from_binance_id, query_transactions
import re
import uuid
import time

# Conversation states
WAITING_FOR_DEPOSIT_AMOUNT, WAITING_FOR_DEPOSIT_BINANCE_ID = range(2)
WAITING_FOR_VERIFY_LINK = 3
WAITING_FOR_ANNOUNCEMENT = 4

db = Database(DATABASE_FILE)

def is_admin(user_id: int) -> bool:
    """Check if user is admin"""
    return user_id in ADMIN_IDS

async def check_and_give_daily_reward(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> Optional[str]:
    """
    Check if user is eligible for daily reward and give it
    Returns reward message if reward was given, None otherwise
    """
    try:
        is_eligible, days_missed, message = db.check_daily_reward(user_id)
        if is_eligible and message:
            # Send reward message to user
            try:
                await context.bot.send_message(user_id, message, parse_mode='Markdown')
            except Exception as e:
                print(f"[DEBUG] Failed to send daily reward message: {e}")
            return message
    except Exception as e:
        print(f"[DEBUG] Error in check_and_give_daily_reward: {e}")
    return None

def get_main_menu():
    """Get main menu keyboard - 2 buttons per line"""
    keyboard = [
        [KeyboardButton("🪙 Balance"), KeyboardButton("✅ Verify")],
        [KeyboardButton("💳 Deposit"), KeyboardButton("🎁 Referral")],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_admin_menu():
    """Get admin menu keyboard"""
    keyboard = [
        [KeyboardButton("📊 Pending Deposits")],
        [KeyboardButton("📋 Pending Verify Requests")],
        [KeyboardButton("👤 User Stats")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command"""
    # Clear any active conversation
    context.user_data.clear()
    
    user = update.effective_user
    user_id = user.id
    username = user.username or user.first_name or "Unknown"
    
    # Check if user is banned
    user_data = db.get_user(user_id)
    if user_data and user_data.get('banned'):
        await update.message.reply_text("❌ You are banned from using this bot.")
        return
    
    # Check for referral parameter
    referred_by = None
    if context.args and len(context.args) > 0 and context.args[0].startswith('ref_'):
        try:
            referred_by = int(context.args[0].replace('ref_', ''))
            # Prevent self-referral
            if referred_by == user_id:
                referred_by = None
        except:
            referred_by = None
    
    # Create or get user
    is_new_user = db.create_user(user_id, username, referred_by)
    user_data = db.get_user(user_id)
    
    # Check daily reward (only for existing users)
    if not is_new_user:
        await check_and_give_daily_reward(user_id, context)
    
    # Send referral notification if new user was referred
    if is_new_user and referred_by:
        try:
            referrer_data = db.get_user(referred_by)
            if referrer_data:
                referral_message = f"""🎉 **New Referral!**

✅ Someone joined using your referral link!

💰 You received **{REFERRAL_JOIN_BONUS} credit** as a bonus!

📊 Your total referrals: {referrer_data.get('referral_count', 0)}

Keep sharing your referral link to earn more credits!"""
                await context.bot.send_message(referred_by, referral_message, parse_mode='Markdown')
        except Exception as e:
            print(f"[DEBUG] Failed to send referral notification: {e}")
    
    if is_new_user:
        message = f"""
🎉 **Welcome to {BOT_USERNAME}!**

✅ You received **{FREE_WELCOME_CREDITS} free credits** as a welcome bonus!

💰 Your current balance: **{user_data['balance']} credits**

Use the menu below to get started:
"""
    else:
        message = f"""
👋 **Welcome back!**

💰 Your current balance: **{user_data['balance']} credits**

Use the menu below:
"""
    
    await update.message.reply_text(
        message,
        reply_markup=get_main_menu(),
        parse_mode='Markdown'
    )
    
    return ConversationHandler.END

async def check_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Check user balance"""
    user_id = update.effective_user.id
    user_data = db.get_user(user_id)
    
    if not user_data:
        await update.message.reply_text("❌ User not found. Please use /start")
        return
    
    if user_data.get('banned'):
        await update.message.reply_text("❌ You are banned from using this bot.")
        return
    
    # Check daily reward
    await check_and_give_daily_reward(user_id, context)
    
    message = f"""
💰 **Your Balance**

Current Credits: **{user_data['balance']} credits**

📊 **Stats:**
• Referrals: {user_data['referral_count']}
• Account Created: {user_data['created_at'][:10] if user_data['created_at'] else 'N/A'}
"""
    
    await update.message.reply_text(message, parse_mode='Markdown')

async def verify_request_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start verify request flow - directly ask for link"""
    try:
        print(f"[DEBUG] verify_request_start called")
        user_id = update.effective_user.id
        print(f"[DEBUG] User ID: {user_id}")
        
        user_data = db.get_user(user_id)
        
        if not user_data:
            print(f"[DEBUG] User not found")
            await update.message.reply_text("❌ User not found. Please use /start")
            return ConversationHandler.END
        
        # Check daily reward
        await check_and_give_daily_reward(user_id, context)
        
        # Refresh user data after reward
        user_data = db.get_user(user_id)
        
        print(f"[DEBUG] User balance: {user_data['balance']}")
        
        # Check minimum balance
        if user_data['balance'] < MIN_VERIFY_CREDITS:
            print(f"[DEBUG] Insufficient balance")
            keyboard = [
                [InlineKeyboardButton("💳 Deposit Now", callback_data="deposit_menu")],
                [InlineKeyboardButton("🎁 Get Referral Link", callback_data="referral_link")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await update.message.reply_text(
                f"❌ **Minimum {MIN_VERIFY_CREDITS} credits required** for verify request.\n\n"
                "Please deposit or use referral to get credits.",
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            return ConversationHandler.END
        
        # Get default plan (first plan) or use plan_id = "1" as default
        plans = db.get_all_plans()
        if plans:
            default_plan_id = str(plans[0]['plan_id'])
        else:
            default_plan_id = "1"  # Default plan ID
        
        context.user_data['verify_plan_id'] = default_plan_id
        print(f"[DEBUG] Plan ID set: {default_plan_id}")
        
        # Directly ask for link
        await update.message.reply_text(
            "🔗 **Input your SheerID link:**\n\n"
            "Please send your SheerID verification link.\n\n"
            "Example: `https://services.sheerid.com/verify/...`",
            parse_mode='Markdown'
        )
        
        print(f"[DEBUG] Returning WAITING_FOR_VERIFY_LINK: {WAITING_FOR_VERIFY_LINK}")
        return WAITING_FOR_VERIFY_LINK
    except Exception as e:
        print(f"[DEBUG] Error in verify_request_start: {e}")
        import traceback
        traceback.print_exc()
        await update.message.reply_text("❌ An error occurred. Please try again.")
        return ConversationHandler.END

async def select_plan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle plan selection"""
    query = update.callback_query
    await query.answer()
    
    plan_id = query.data.replace('select_plan_', '')
    context.user_data['verify_plan_id'] = plan_id
    
    # Send new message instead of editing to maintain conversation state
    await query.message.reply_text(
        "🔗 **Input your SheerID link:**\n\n"
        "Please send your SheerID verification link.\n\n"
        "Example: `https://services.sheerid.com/verify/...`",
        parse_mode='Markdown'
    )
    
    return WAITING_FOR_VERIFY_LINK

async def get_verify_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Get verify link and create ticket - HOLD credits (deduct on submit, refund on reject)"""
    user_id = update.effective_user.id
    verify_link = update.message.text.strip()
    plan_id = context.user_data.get('verify_plan_id')
    
    # Validate link format
    if not verify_link.startswith('http'):
        await update.message.reply_text(
            "❌ **Invalid Link Format**\n\n"
            "Please send a valid SheerID verification link.\n\n"
            "Example: `https://services.sheerid.com/verify/...`",
            parse_mode='Markdown'
        )
        return WAITING_FOR_VERIFY_LINK
    
    # Get user info
    user_data = db.get_user(user_id)
    user = update.effective_user
    
    # Check balance before deducting
    if user_data['balance'] < MIN_VERIFY_CREDITS:
        await update.message.reply_text(
            f"❌ **Insufficient Credits**\n\n"
            f"You need {MIN_VERIFY_CREDITS} credits to submit a verify request.\n"
            f"Current balance: {user_data['balance']} credits",
            reply_markup=get_main_menu(),
            parse_mode='Markdown'
        )
        context.user_data.clear()
        return ConversationHandler.END
    
    # HOLD credits (deduct immediately to prevent multiple submissions)
    if not db.deduct_credits(user_id, MIN_VERIFY_CREDITS, 'VERIFY_HOLD', f'Verify request hold - Ticket pending'):
        await update.message.reply_text(
            "❌ Failed to hold credits. Please try again.",
            reply_markup=get_main_menu()
        )
        context.user_data.clear()
        return ConversationHandler.END
    
    # Create ticket (credits already deducted - will be kept if approved, refunded if rejected)
    ticket_id = db.create_verify_ticket(user_id, plan_id, verify_link, user_data.get('binance_id', 'N/A'))
    
    # Notify verify admin
    plans = db.get_all_plans()
    plan_name = 'Unknown'
    for p in plans:
        if str(p['plan_id']) == str(plan_id):
            plan_name = p['name']
            break
    
    admin_message = f"""🔔 **New Verify Request**

🎫 Ticket ID: `{ticket_id}`
👤 User: @{user.username or user.first_name} ({user_id})
📦 Plan: {plan_name}
🆔 Binance ID: `{user_data.get('binance_id', 'N/A')}`
💰 User Balance: {user_data['balance']} credits
📊 Status: PENDING

🔗 **Verify Link:**
`{verify_link}`

⚠️ Credits will be deducted when you approve."""
    
    keyboard = [
        [
            InlineKeyboardButton("✅ Complete", callback_data=f"admin_verify_complete_{ticket_id}"),
            InlineKeyboardButton("❌ Fail", callback_data=f"admin_verify_fail_{ticket_id}")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    try:
        await context.bot.send_message(
            VERIFY_ADMIN_ID,
            admin_message,
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
    except:
        pass
    
    await update.message.reply_text(
        f"✅ **Verify Request Submitted!**\n\n"
        f"🎫 Ticket ID: `{ticket_id}`\n"
        f"📊 Status: **PENDING**\n\n"
        f"Your request is under review. You will be notified once it's processed.\n\n"
        f"💳 {MIN_VERIFY_CREDITS} credits held. Will be deducted if approved, refunded if rejected.",
        reply_markup=get_main_menu(),
        parse_mode='Markdown'
    )
    
    # Clear user data
    context.user_data.clear()
    return ConversationHandler.END

async def deposit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start deposit flow with plans"""
    user_id = update.effective_user.id
    
    # Check daily reward
    await check_and_give_daily_reward(user_id, context)
    
    # Clear any previous error flags
    if 'deposit_error_shown' in context.user_data:
        del context.user_data['deposit_error_shown']
    
    # Get plans from database
    plans = db.get_all_plans()
    
    message = """💳 **Deposit Credits**

💰 **Deposit Rates:**
• $0.5 = 5 credits
• $1 = 10 credits
• $2 = 20 credits
• $5 = 50 credits
• $10 = 100 credits + 15 free
• $20 = 200 credits + 30 free
• $50+ = 500 credits + 100 free

Minimum deposit: $0.5

Select deposit amount:
"""
    
    keyboard = [
        [InlineKeyboardButton("$0.5 → 5", callback_data="deposit_0.5"),
         InlineKeyboardButton("$1 → 10", callback_data="deposit_1.0")],
        [InlineKeyboardButton("$2 → 20", callback_data="deposit_2.0"),
         InlineKeyboardButton("$5 → 50", callback_data="deposit_5.0")],
        [InlineKeyboardButton("$10 → 115", callback_data="deposit_10.0"),
         InlineKeyboardButton("$20 → 230", callback_data="deposit_20.0")],
        [InlineKeyboardButton("$50+ → 600", callback_data="deposit_50.0")],
        [InlineKeyboardButton("Custom Amount", callback_data="deposit_custom")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(message, reply_markup=reply_markup, parse_mode='Markdown')
    return WAITING_FOR_DEPOSIT_AMOUNT

async def select_deposit_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle deposit amount selection"""
    query = update.callback_query
    await query.answer()
    
    # Clear error flag when user selects an amount
    if 'deposit_error_shown' in context.user_data:
        del context.user_data['deposit_error_shown']
    
    if query.data == "deposit_custom":
        await query.edit_message_text(
            "💵 **Enter Custom Amount:**\n\n"
            "Minimum: $0.5\n"
            "Please send the amount in USD (e.g., 1.5):",
            parse_mode='Markdown'
        )
        context.user_data['deposit_custom'] = True
        return WAITING_FOR_DEPOSIT_AMOUNT
    
    try:
        amount = float(query.data.replace('deposit_', ''))
        rate_info = DEPOSIT_RATES.get(amount, {"credits": int(amount * 10), "bonus": 0})
        credits = rate_info['credits'] + rate_info['bonus']
        
        context.user_data['deposit_amount'] = amount
        context.user_data['deposit_credits'] = credits
        context.user_data['deposit_bonus'] = rate_info['bonus']
        
        bonus_text = f" + {rate_info['bonus']} free" if rate_info['bonus'] > 0 else ""
        
        await query.edit_message_text(
            f"💳 **Deposit Details:**\n\n"
            f"Amount: ${amount}\n"
            f"Credits: {rate_info['credits']}{bonus_text} = {credits} total\n\n"
            f"📝 **Enter your Binance ID/Pay ID:**",
            parse_mode='Markdown'
        )
        
        return WAITING_FOR_DEPOSIT_BINANCE_ID
    except Exception as e:
        await query.edit_message_text(f"❌ Error: {e}")
        return ConversationHandler.END

async def get_custom_deposit_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Get custom deposit amount"""
    try:
        amount = float(update.message.text.strip())
        if amount < 0.5:
            await update.message.reply_text("❌ Minimum deposit is $0.5")
            return WAITING_FOR_DEPOSIT_AMOUNT
        
        # Calculate credits based on amount
        if amount >= 50:
            credits = 500
            bonus = 100
        elif amount >= 20:
            credits = 200
            bonus = 30
        elif amount >= 10:
            credits = 100
            bonus = 15
        elif amount >= 5:
            credits = 50
            bonus = 0
        else:
            credits = int(amount * 10)
            bonus = 0
        
        context.user_data['deposit_amount'] = amount
        context.user_data['deposit_credits'] = credits + bonus
        context.user_data['deposit_bonus'] = bonus
        context.user_data['deposit_custom'] = False
        
        bonus_text = f" + {bonus} free" if bonus > 0 else ""
        
        await update.message.reply_text(
            f"💳 **Deposit Details:**\n\n"
            f"Amount: ${amount}\n"
            f"Credits: {credits}{bonus_text} = {credits + bonus} total\n\n"
            f"📝 **Enter your Binance ID/Pay ID:**",
            parse_mode='Markdown'
        )
        
        return WAITING_FOR_DEPOSIT_BINANCE_ID
    except ValueError:
        # Check if this is a retry (user already saw error once)
        if context.user_data.get('deposit_error_shown'):
            # User saw error once, now cancel conversation
            context.user_data.clear()
            await update.message.reply_text(
                "❌ Deposit cancelled. You can start a new deposit anytime.",
                reply_markup=get_main_menu()
            )
            return ConversationHandler.END
        
        # First time error - show message and mark as shown
        context.user_data['deposit_error_shown'] = True
        await update.message.reply_text("❌ Invalid amount. Please enter a number (e.g., 15)")
        return WAITING_FOR_DEPOSIT_AMOUNT

async def get_deposit_binance_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Get Binance ID and create automatic payment order"""
    user_id = update.effective_user.id
    binance_id = update.message.text.strip()
    
    amount = context.user_data.get('deposit_amount')
    credits = context.user_data.get('deposit_credits')
    
    if not amount or not credits:
        await update.message.reply_text(
            "❌ Error: Missing deposit information. Please start again.",
            reply_markup=get_main_menu()
        )
        context.user_data.clear()
        return ConversationHandler.END
    
    # Generate unique order ID for user (shorter, user-friendly)
    order_id = f"ORD{int(time.time())}{user_id % 10000:04d}"
    merchant_trade_no = f"DEP_{user_id}_{int(uuid.uuid4().hex[:8], 16)}"
    
    # Calculate expiration time (10 minutes from now)
    from datetime import datetime, timedelta
    expires_at = (datetime.now() + timedelta(minutes=10)).isoformat()
    
    # Try to create Binance Pay order (optional - if fails, use manual payment)
    await update.message.reply_text("⏳ Creating payment order...", parse_mode='Markdown')
    
    print(f"[DEBUG] ===== Creating Binance Pay Order =====")
    print(f"[DEBUG] Amount: ${amount}, Merchant Trade No: {merchant_trade_no}, Binance ID: {binance_id}")
    
    order_data = create_order(amount, merchant_trade_no, binance_id)
    
    # Get admin Binance ID
    admin_binance_id = ADMIN_BINANCE_ID if ADMIN_BINANCE_ID else "Contact Admin"
    
    # If order creation failed, use manual payment system
    # NOTE: Admin notification will be sent when user clicks "I Paid" button
    if not order_data:
        print(f"[DEBUG] ⚠️ Order creation failed - using manual payment system")
        
        # Create deposit record for manual payment
        deposit_id = db.create_deposit(
            user_id, 
            amount, 
            credits, 
            binance_id, 
            proof="Manual payment",
            merchant_trade_no=merchant_trade_no,
            order_id=order_id,
            expires_at=expires_at
        )
        
        print(f"[DEBUG] Deposit created with ID: {deposit_id}")
        
        # Show user payment instructions for manual payment
        user_message = f"""
💳 **Payment Instructions**

🆔 Order ID: `{order_id}`
👤 Your ID: `{binance_id}`
💰 Total Credits: {credits}
💵 Send EXACTLY: ${amount:.2f} USDT
💳 Pay to Binance ID: `{admin_binance_id}`
⏰ Expires in: 10 minutes

⚠️ **Important:** 
• Send the exact amount shown above
• Send from your Binance ID: `{binance_id}`
• Admin will verify and approve manually
• You will receive notification once approved
"""
        
        payment_keyboard = [
            [InlineKeyboardButton("✅ I Paid", callback_data=f"verify_payment_{deposit_id}")],
            [InlineKeyboardButton("❌ Cancel Order", callback_data=f"cancel_order_{deposit_id}")]
        ]
        payment_reply_markup = InlineKeyboardMarkup(payment_keyboard)
        
        await update.message.reply_text(
            user_message,
            reply_markup=payment_reply_markup,
            parse_mode='Markdown'
        )
        
        context.user_data.clear()
        return ConversationHandler.END
    
    print(f"[DEBUG] ✅ Order created successfully - proceeding with automatic payment")
    checkout_url = order_data.get('checkoutUrl', '')
    prepay_id = order_data.get('prepayId', '')
    print(f"[DEBUG] Checkout URL: {checkout_url}")
    print(f"[DEBUG] Prepay ID: {prepay_id}")
    
    # Create deposit record (only if order created successfully)
    deposit_id = db.create_deposit(
        user_id, 
        amount, 
        credits, 
        binance_id, 
        proof="Binance Pay",
        merchant_trade_no=merchant_trade_no,
        order_id=order_id,
        expires_at=expires_at
    )
    
    print(f"[DEBUG] Deposit created with ID: {deposit_id}")
    
    # Get admin Binance ID
    admin_binance_id = ADMIN_BINANCE_ID if ADMIN_BINANCE_ID else "Contact Admin"
    
    # Show payment instructions with Binance Pay link
    if checkout_url:
        checkout_url = order_data.get('checkoutUrl', '')
        prepay_id = order_data.get('prepayId', '')
        
        user_message = f"""
💳 **Binance Pay Instructions**

🆔 Order ID: `{order_id}`
👤 Your ID: `{binance_id}`
💰 Total Credits: {credits}
💵 Send EXACTLY: ${amount:.2f} USDT
⏰ Expires in: 10 minutes
✅ Click 'I Paid' after sending.

⚠️ **Important:** Send the exact amount shown above!
"""
        
        payment_keyboard = [
            [InlineKeyboardButton("💳 Pay with Binance Pay", url=checkout_url)],
            [InlineKeyboardButton("✅ I Paid - Verify Now", callback_data=f"verify_payment_{deposit_id}")],
            [InlineKeyboardButton("❌ Cancel Order", callback_data=f"cancel_order_{deposit_id}")],
            [InlineKeyboardButton("💬 Support", callback_data="support")]
        ]
    else:
        # Checkout URL not found - this is an error
        print(f"[DEBUG] ❌ Checkout URL not found in order data")
        await update.message.reply_text(
            "❌ Error: Payment order created but checkout URL not found. Please contact support.",
            reply_markup=get_main_menu()
        )
        context.user_data.clear()
        return ConversationHandler.END
    
    payment_reply_markup = InlineKeyboardMarkup(payment_keyboard)
    
    await update.message.reply_text(
        user_message,
        reply_markup=payment_reply_markup,
        parse_mode='Markdown'
    )
    
    # Start automatic payment checking in background
    # This will check payment status every 30 seconds for 10 minutes
    if hasattr(context, 'job_queue') and context.job_queue:
        context.job_queue.run_repeating(
            check_payment_automatically,
            interval=30,  # Check every 30 seconds
            first=30,  # Start after 30 seconds
            last=600,  # Stop after 10 minutes (600 seconds)
            data={'deposit_id': deposit_id, 'user_id': user_id, 'chat_id': update.message.chat_id}
        )
        print(f"[DEBUG] Started automatic payment checking for deposit_id={deposit_id}")
    
    # Don't send approval request to admin - will send success notification after auto-verification
    
    context.user_data.clear()
    return ConversationHandler.END
    
    # Old code below - keeping for reference but not used
    if False:
        # Notify deposit admin
        user = update.effective_user
        # Get serial number for admin
        all_deposits = db.get_pending_deposits()
        serial_no = len(all_deposits)
        
        admin_message = f"""
💳 **New Deposit Request**

#{serial_no} Order ID: `{order_id}`
🆔 Deposit ID: `{deposit_id}`
👤 User: @{user.username or user.first_name} ({user_id})
💰 Amount: ${amount} USDT
🪙 Credits: {credits}
🆔 User Binance ID: {binance_id}
📋 Merchant Trade No: `{merchant_trade_no}`
📊 Status: PENDING
⚠️ Note: Manual payment - User will pay to your Binance ID
"""
        
        keyboard = [
            [
                InlineKeyboardButton("✅ Approve", callback_data=f"admin_deposit_approve_{deposit_id}"),
                InlineKeyboardButton("❌ Reject", callback_data=f"admin_deposit_reject_{deposit_id}")
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        try:
            await context.bot.send_message(
                DEPOSIT_ADMIN_ID,
                admin_message,
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
        except:
            pass
        
        # Show user payment instructions
        user_message = f"""
✅ **Payment Order Created!**

📋 **Order ID:** `{order_id}`
💰 Amount: ${amount} USDT
🪙 Credits: {credits}

💳 **Payment Instructions:**
1. Send ${amount} USDT to this Binance ID:
   `{admin_binance_id}`

2. After payment, click "✅ I Pay" button below to verify.

⚠️ Make sure to send from your Binance ID: `{binance_id}`
"""
        
        payment_keyboard = [
            [InlineKeyboardButton("✅ I Pay", callback_data=f"verify_payment_{deposit_id}")]
        ]
        payment_reply_markup = InlineKeyboardMarkup(payment_keyboard)
        
        await update.message.reply_text(
            user_message,
            reply_markup=payment_reply_markup,
            parse_mode='Markdown'
        )
        
        context.user_data.clear()
        return ConversationHandler.END
    
    # API worked - show payment link
    checkout_url = order_data.get('checkoutUrl', '')
    prepay_id = order_data.get('prepayId', '')
    
    # Notify deposit admin
    user = update.effective_user
    # Get serial number for admin
    all_deposits = db.get_pending_deposits()
    serial_no = len(all_deposits)
    
    admin_message = f"""
💳 **New Deposit Request (Binance Pay)**

#{serial_no} Order ID: `{order_id}`
🆔 Deposit ID: `{deposit_id}`
👤 User: @{user.username or user.first_name} ({user_id})
💰 Amount: ${amount} USDT
🪙 Credits: {credits}
🆔 User Binance ID: {binance_id}
📋 Merchant Trade No: `{merchant_trade_no}`
🔗 Prepay ID: `{prepay_id}`
📊 Status: PENDING
"""
    
    keyboard = [
        [
            InlineKeyboardButton("✅ Approve", callback_data=f"admin_deposit_approve_{deposit_id}"),
            InlineKeyboardButton("❌ Reject", callback_data=f"admin_deposit_reject_{deposit_id}")
        ],
        [InlineKeyboardButton("🔄 Check Payment Status", callback_data=f"admin_check_payment_{deposit_id}")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    try:
        await context.bot.send_message(
            DEPOSIT_ADMIN_ID,
            admin_message,
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
    except:
        pass
    
    # Send payment instructions to user
    user_message = f"""
✅ **Payment Order Created!**

📋 **Order ID:** `{order_id}`
💰 Amount: ${amount} USDT
🪙 Credits: {credits}
🆔 Your Binance ID: {binance_id}

💳 **Payment Options:**

**Option 1:** Click below to pay via Binance Pay link
**Option 2:** Send ${amount} USDT to: `{admin_binance_id}`

After payment, click "✅ I Pay" to verify.
"""
    
    payment_keyboard = [
        [InlineKeyboardButton("💳 Pay with Binance Pay", url=checkout_url)],
        [InlineKeyboardButton("✅ I Pay", callback_data=f"verify_payment_{deposit_id}")]
    ]
    payment_reply_markup = InlineKeyboardMarkup(payment_keyboard)
    
    await update.message.reply_text(
        user_message,
        reply_markup=payment_reply_markup,
        parse_mode='Markdown'
    )
    
    # Clear user data
    context.user_data.clear()
    return ConversationHandler.END

async def referral_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show referral link"""
    user_id = update.effective_user.id
    user_data = db.get_user(user_id)
    
    if not user_data:
        await update.message.reply_text("❌ User not found. Please use /start")
        return
    
    if user_data.get('banned'):
        await update.message.reply_text("❌ You are banned from using this bot.")
        return
    
    # Check daily reward
    await check_and_give_daily_reward(user_id, context)
    
    referral_link = f"https://t.me/{BOT_USERNAME}?start=ref_{user_id}"
    
    message = f"""
🎁 **Your Referral Link**

🔗 `{referral_link}`

📊 **Referral Benefits:**
• +1 credit when someone joins using your link
• +10% bonus credits when your referral deposits

📈 **Your Stats:**
• Total Referrals: {user_data.get('referral_count', 0)}

Share your link to earn more credits!
"""
    
    keyboard = [[InlineKeyboardButton("📤 Share Link", url=f"https://t.me/share/url?url={referral_link}&text=Join%20this%20amazing%20bot!")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(message, reply_markup=reply_markup, parse_mode='Markdown')

async def show_plans(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show available plans"""
    message = "📦 **Available Plans:**\n\n"
    
    for plan_id, plan_info in PLANS.items():
        message += f"• **{plan_info['name']}**\n  {plan_info['description']}\n\n"
    
    message += f"💡 Minimum {MIN_VERIFY_CREDITS} credits required to request verification."
    
    await update.message.reply_text(message, parse_mode='Markdown')

# Admin handlers
async def admin_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin menu - handles both command and callback"""
    query = None
    if update.message:
        user_id = update.effective_user.id
    else:
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
    
    if not is_admin(user_id):
        if update.message:
            await update.message.reply_text("❌ Admin only")
        else:
            try:
                await query.edit_message_text("❌ Admin only")
            except:
                await query.message.reply_text("❌ Admin only")
        return
    
    # Handle callback queries for menu buttons
    if query and query.data:
        print(f"[DEBUG] Admin menu callback: {query.data}")
        if query.data == "admin_menu_deposits":
            # Show pending deposits - send new message
            print(f"[DEBUG] Admin menu deposits clicked")
            try:
                deposits = db.get_pending_deposits()
                print(f"[DEBUG] Found {len(deposits) if deposits else 0} pending deposits")
                if not deposits:
                    await query.message.reply_text("✅ No pending deposits")
                    return
                
                # Show only PENDING deposits (last 10)
                pending_only = [d for d in deposits if d.get('status') == 'PENDING']
                pending_only = pending_only[:10]  # Last 10 pending deposits
                
                if not pending_only:
                    await query.message.reply_text("✅ No pending deposits")
                    return
                
                for idx, deposit in enumerate(pending_only, 1):
                    user_data = db.get_user(deposit['user_id'])
                    username = user_data.get('username', 'Unknown') if user_data else 'Unknown'
                    user_id = deposit['user_id']
                    order_id = deposit.get('order_id', 'N/A')
                    binance_id = deposit.get('binance_id', 'N/A')
                    created_at = deposit.get('created_at', 'N/A')[:16] if deposit.get('created_at') else 'N/A'
                    
                    deposit_message = f"**Deposit #{idx}**\n\n"
                    deposit_message += f"🆔 Deposit ID: {deposit['deposit_id']}\n"
                    deposit_message += f"📋 Order ID: `{order_id}`\n"
                    deposit_message += f"👤 User: @{username} ({user_id})\n"
                    deposit_message += f"🆔 Binance ID: `{binance_id}`\n"
                    deposit_message += f"💰 Amount: ${deposit['amount_usd']} USDT\n"
                    deposit_message += f"🪙 Credits: {deposit['credits_expected']}\n"
                    deposit_message += f"📅 Created: {created_at}\n"
                    
                    keyboard = [
                        [
                            InlineKeyboardButton(f"✅ Approve #{deposit['deposit_id']}", callback_data=f"admin_deposit_approve_{deposit['deposit_id']}"),
                            InlineKeyboardButton(f"❌ Reject #{deposit['deposit_id']}", callback_data=f"admin_deposit_reject_{deposit['deposit_id']}")
                        ]
                    ]
                    reply_markup = InlineKeyboardMarkup(keyboard)
                    
                    try:
                        await query.message.reply_text(deposit_message, reply_markup=reply_markup, parse_mode='Markdown')
                    except Exception as e:
                        print(f"[DEBUG] Failed to send deposit message: {e}")
                
                if len(pending_only) < len([d for d in deposits if d.get('status') == 'PENDING']):
                    total_pending = len([d for d in deposits if d.get('status') == 'PENDING'])
                    await query.message.reply_text(f"📊 Showing first 10 of {total_pending} pending deposits", parse_mode='Markdown')
            except Exception as e:
                print(f"[DEBUG] Error getting pending deposits: {e}")
                import traceback
                traceback.print_exc()
                await query.message.reply_text(f"❌ Error loading deposits: {e}")
            return
        
        elif query.data == "admin_menu_verify":
            # Show pending verify - send new message
            print(f"[DEBUG] Admin menu verify clicked")
            try:
                tickets = db.get_pending_verify_tickets()
                print(f"[DEBUG] Found {len(tickets) if tickets else 0} pending verify tickets")
                if not tickets:
                    await query.message.reply_text("✅ No pending verify requests")
                    return
                
                plans = db.get_all_plans()
                plan_dict = {str(p['plan_id']): p['name'] for p in plans}
                
                for idx, ticket in enumerate(tickets[:10], 1):
                    user_data = db.get_user(ticket['user_id'])
                    username = user_data.get('username', 'Unknown') if user_data else 'Unknown'
                    user_id = ticket['user_id']
                    plan_name = plan_dict.get(str(ticket['plan_id']), 'Unknown')
                    verify_link = ticket.get('verify_link', 'N/A')
                    binance_id = ticket.get('binance_id', 'N/A')
                    created_at = ticket.get('created_at', 'N/A')[:16] if ticket.get('created_at') else 'N/A'
                    user_balance = user_data.get('balance', 0) if user_data else 0
                    
                    ticket_message = f"**Verify Request #{idx}**\n\n"
                    ticket_message += f"🎫 Ticket ID: {ticket['ticket_id']}\n"
                    ticket_message += f"👤 User: @{username} ({user_id})\n"
                    ticket_message += f"📦 Plan: {plan_name}\n"
                    ticket_message += f"🆔 Binance ID: `{binance_id}`\n"
                    ticket_message += f"💰 User Balance: {user_balance} credits\n"
                    ticket_message += f"📅 Created: {created_at}\n\n"
                    ticket_message += f"🔗 **Verify Link:**\n`{verify_link}`"
                    
                    keyboard = [
                        [
                            InlineKeyboardButton("✅ Complete", callback_data=f"admin_verify_complete_{ticket['ticket_id']}"),
                            InlineKeyboardButton("❌ Fail", callback_data=f"admin_verify_fail_{ticket['ticket_id']}")
                        ]
                    ]
                    reply_markup = InlineKeyboardMarkup(keyboard)
                    
                    try:
                        await query.message.reply_text(ticket_message, reply_markup=reply_markup, parse_mode='Markdown')
                    except Exception as e:
                        print(f"[DEBUG] Failed to send verify ticket message: {e}")
                
                if len(tickets) > 10:
                    await query.message.reply_text(f"📊 Showing first 10 of {len(tickets)} pending verify requests", parse_mode='Markdown')
            except Exception as e:
                print(f"[DEBUG] Error getting pending verify tickets: {e}")
                import traceback
                traceback.print_exc()
                await query.message.reply_text(f"❌ Error loading verify tickets: {e}")
            return
        
        elif query.data == "admin_menu_user":
            # Show user management with date filters
            from datetime import datetime, timedelta
            
            users = db.get_all_users(limit=1000)  # Get more users for filtering
            if not users:
                await query.message.reply_text("No users found.")
                return
            
            # Calculate date ranges
            now = datetime.now()
            yesterday = now - timedelta(days=1)
            last_7_days = now - timedelta(days=7)
            
            # Filter users by date
            all_users = []
            yesterday_users = []
            last_7_days_users = []
            
            for user in users:
                created_at_str = user.get('created_at', '')
                if created_at_str and created_at_str != 'N/A':
                    try:
                        created_at = datetime.fromisoformat(created_at_str)
                        all_users.append(user)
                        if created_at >= yesterday:
                            yesterday_users.append(user)
                        if created_at >= last_7_days:
                            last_7_days_users.append(user)
                    except:
                        all_users.append(user)
                else:
                    all_users.append(user)
            
            # Show filter options
            keyboard = [
                [InlineKeyboardButton(f"📊 All Users ({len(all_users)})", callback_data="admin_users_all")],
                [InlineKeyboardButton(f"📅 Yesterday ({len(yesterday_users)})", callback_data="admin_users_yesterday")],
                [InlineKeyboardButton(f"📆 Last 7 Days ({len(last_7_days_users)})", callback_data="admin_users_7days")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await query.message.reply_text(
                "👤 **User Management**\n\nSelect a filter:",
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            return
    
    # Show admin menu
    keyboard = [
        [InlineKeyboardButton("📊 Pending Deposits", callback_data="admin_menu_deposits")],
        [InlineKeyboardButton("📋 Pending Verify", callback_data="admin_menu_verify")],
        [InlineKeyboardButton("👤 User Management", callback_data="admin_menu_user")],
        [InlineKeyboardButton("📢 Send Announcement", callback_data="admin_menu_announcement")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    message_text = "👨‍💼 **Admin Panel**\n\nSelect an option:"
    
    if update.message:
        await update.message.reply_text(message_text, reply_markup=reply_markup, parse_mode='Markdown')
    else:
        # Try to edit message, if fails (same content), send new message
        try:
            await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='Markdown')
        except Exception as e:
            # If message is not modified (same content), send new message instead
            if "Message is not modified" in str(e) or "message is not modified" in str(e):
                try:
                    await query.message.reply_text(message_text, reply_markup=reply_markup, parse_mode='Markdown')
                except Exception as e2:
                    print(f"[DEBUG] Failed to send admin menu: {e2}")
            else:
                print(f"[DEBUG] Error editing admin menu: {e}")
                try:
                    await query.message.reply_text(message_text, reply_markup=reply_markup, parse_mode='Markdown')
                except Exception as e2:
                    print(f"[DEBUG] Failed to send admin menu: {e2}")

async def show_user_list(query_or_message, users_list, filter_name):
    """Show user list with details"""
    if not users_list:
        if hasattr(query_or_message, 'message'):
            await query_or_message.message.reply_text(f"✅ No users found for {filter_name}")
        else:
            await query_or_message.reply_text(f"✅ No users found for {filter_name}")
        return
    
    message = f"👤 **{filter_name} Users ({len(users_list)} users):**\n\n"
    
    for idx, user in enumerate(users_list[:30], 1):  # Show first 30
        banned_status = "🚫 Banned" if user.get('banned') else "✅ Active"
        user_id = user['user_id']
        username = user.get('username', 'No Username')
        balance = user.get('balance', 0)
        referrals = user.get('referral_count', 0)
        created_at = user.get('created_at', 'N/A')[:16] if user.get('created_at') else 'N/A'
        referred_by = user.get('referred_by', None)
        
        message += f"**#{idx} User ID: `{user_id}`**\n"
        message += f"👤 Username: @{username}\n"
        message += f"💰 Balance: {balance} credits\n"
        message += f"📊 Status: {banned_status}\n"
        message += f"🎁 Referrals: {referrals}\n"
        if referred_by:
            message += f"🔗 Referred by: {referred_by}\n"
        message += f"📅 Created: {created_at}\n\n"
    
    message += "\n**Commands:**\n"
    message += "• `/add_credits USER_ID AMOUNT`\n"
    message += "• `/remove_credits USER_ID AMOUNT`\n"
    message += "• `/ban USER_ID`\n"
    message += "• `/unban USER_ID`"
    
    if len(users_list) > 30:
        message += f"\n\n📊 Showing first 30 of {len(users_list)} users"
    
    if hasattr(query_or_message, 'message'):
        await query_or_message.message.reply_text(message, parse_mode='Markdown')
    else:
        await query_or_message.reply_text(message, parse_mode='Markdown')

async def admin_user_management(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin user management - show user list with filters"""
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin only")
        return
    
    from datetime import datetime, timedelta
    
    users = db.get_all_users(limit=1000)
    if not users:
        await update.message.reply_text("No users found.")
        return
    
    # Calculate date ranges
    now = datetime.now()
    yesterday = now - timedelta(days=1)
    last_7_days = now - timedelta(days=7)
    
    # Filter users by date
    all_users = []
    yesterday_users = []
    last_7_days_users = []
    
    for user in users:
        created_at_str = user.get('created_at', '')
        if created_at_str and created_at_str != 'N/A':
            try:
                created_at = datetime.fromisoformat(created_at_str)
                all_users.append(user)
                if created_at >= yesterday:
                    yesterday_users.append(user)
                if created_at >= last_7_days:
                    last_7_days_users.append(user)
            except:
                all_users.append(user)
        else:
            all_users.append(user)
    
    # Calculate today's users
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_users = []
    for user in users:
        created_at_str = user.get('created_at', '')
        if created_at_str and created_at_str != 'N/A':
            try:
                created_at = datetime.fromisoformat(created_at_str)
                if created_at >= today:
                    today_users.append(user)
            except:
                pass
    
    # Show filter options
    keyboard = [
        [InlineKeyboardButton(f"📊 All Users ({len(all_users)})", callback_data="admin_users_all")],
        [InlineKeyboardButton(f"📅 Today ({len(today_users)})", callback_data="admin_users_today")],
        [InlineKeyboardButton(f"📅 Yesterday ({len(yesterday_users)})", callback_data="admin_users_yesterday")],
        [InlineKeyboardButton(f"📆 Last 7 Days ({len(last_7_days_users)})", callback_data="admin_users_7days")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "👤 **User Management**\n\nSelect a filter:",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

async def admin_user_action(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle admin user actions"""
    query = update.callback_query
    await query.answer()
    
    if not is_admin(query.from_user.id):
        try:
            await query.edit_message_text("❌ Admin only")
        except:
            await query.message.reply_text("❌ Admin only")
        return
    
    print(f"[DEBUG] Admin user action callback: {query.data}")
    
    if query.data == "admin_menu_user":
        # Show user management with date filters
        from datetime import datetime, timedelta
        
        users = db.get_all_users(limit=1000)  # Get more users for filtering
        if not users:
            await query.message.reply_text("No users found.")
            return
        
        # Calculate date ranges
        now = datetime.now()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday = now - timedelta(days=1)
        last_7_days = now - timedelta(days=7)
        
        # Filter users by date
        all_users = []
        today_users = []
        yesterday_users = []
        last_7_days_users = []
        
        for user in users:
            created_at_str = user.get('created_at', '')
            if created_at_str and created_at_str != 'N/A':
                try:
                    created_at = datetime.fromisoformat(created_at_str)
                    all_users.append(user)
                    if created_at >= today:
                        today_users.append(user)
                    if created_at >= yesterday:
                        yesterday_users.append(user)
                    if created_at >= last_7_days:
                        last_7_days_users.append(user)
                except:
                    all_users.append(user)
            else:
                all_users.append(user)
        
        # Sort by created_at (newest first)
        all_users_sorted = sorted(all_users, key=lambda x: x.get('created_at', ''), reverse=True)
        today_users_sorted = sorted(today_users, key=lambda x: x.get('created_at', ''), reverse=True)
        yesterday_users_sorted = sorted(yesterday_users, key=lambda x: x.get('created_at', ''), reverse=True)
        last_7_days_users_sorted = sorted(last_7_days_users, key=lambda x: x.get('created_at', ''), reverse=True)
        
        # Show filter options
        keyboard = [
            [InlineKeyboardButton(f"📊 All Users ({len(all_users_sorted)})", callback_data="admin_users_all")],
            [InlineKeyboardButton(f"📅 Today ({len(today_users_sorted)})", callback_data="admin_users_today")],
            [InlineKeyboardButton(f"📅 Yesterday ({len(yesterday_users_sorted)})", callback_data="admin_users_yesterday")],
            [InlineKeyboardButton(f"📆 Last 7 Days ({len(last_7_days_users_sorted)})", callback_data="admin_users_7days")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.message.reply_text(
            "👤 **User Management**\n\nSelect a filter:",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
        
    elif query.data == "admin_menu_deposits":
        # Show pending deposits - send new message
        deposits = db.get_pending_deposits()
        if not deposits:
            await query.message.reply_text("✅ No pending deposits")
            return
        
        for idx, deposit in enumerate(deposits[:10], 1):
            user_data = db.get_user(deposit['user_id'])
            username = user_data.get('username', 'Unknown') if user_data else 'Unknown'
            user_id = deposit['user_id']
            order_id = deposit.get('order_id', 'N/A')
            binance_id = deposit.get('binance_id', 'N/A')
            created_at = deposit.get('created_at', 'N/A')[:16] if deposit.get('created_at') else 'N/A'
            
            deposit_message = f"**Deposit #{idx}**\n\n"
            deposit_message += f"🆔 Deposit ID: {deposit['deposit_id']}\n"
            deposit_message += f"📋 Order ID: `{order_id}`\n"
            deposit_message += f"👤 User: @{username} ({user_id})\n"
            deposit_message += f"🆔 Binance ID: `{binance_id}`\n"
            deposit_message += f"💰 Amount: ${deposit['amount_usd']} USDT\n"
            deposit_message += f"🪙 Credits: {deposit['credits_expected']}\n"
            deposit_message += f"📅 Created: {created_at}\n"
            
            keyboard = [
                [
                    InlineKeyboardButton(f"✅ Approve #{deposit['deposit_id']}", callback_data=f"admin_deposit_approve_{deposit['deposit_id']}"),
                    InlineKeyboardButton(f"❌ Reject #{deposit['deposit_id']}", callback_data=f"admin_deposit_reject_{deposit['deposit_id']}")
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            try:
                await query.message.reply_text(deposit_message, reply_markup=reply_markup, parse_mode='Markdown')
            except Exception as e:
                print(f"[DEBUG] Failed to send deposit message: {e}")
        
        if len(deposits) > 10:
            await query.message.reply_text(f"📊 Showing first 10 of {len(deposits)} pending deposits", parse_mode='Markdown')
            
    elif query.data == "admin_menu_verify":
        # Show pending verify - send new message
        print(f"[DEBUG] Admin menu verify clicked")
        try:
            tickets = db.get_pending_verify_tickets()
            print(f"[DEBUG] Found {len(tickets) if tickets else 0} pending verify tickets")
            if not tickets:
                await query.message.reply_text("✅ No pending verify requests")
                return
        except Exception as e:
            print(f"[DEBUG] Error getting pending verify tickets: {e}")
            import traceback
            traceback.print_exc()
            await query.message.reply_text(f"❌ Error loading verify tickets: {e}")
            return
        
        plans = db.get_all_plans()
        plan_dict = {str(p['plan_id']): p['name'] for p in plans}
        
        for idx, ticket in enumerate(tickets[:10], 1):
            user_data = db.get_user(ticket['user_id'])
            username = user_data.get('username', 'Unknown') if user_data else 'Unknown'
            user_id = ticket['user_id']
            plan_name = plan_dict.get(str(ticket['plan_id']), 'Unknown')
            verify_link = ticket.get('verify_link', 'N/A')
            binance_id = ticket.get('binance_id', 'N/A')
            created_at = ticket.get('created_at', 'N/A')[:16] if ticket.get('created_at') else 'N/A'
            user_balance = user_data.get('balance', 0) if user_data else 0
            
            ticket_message = f"**Verify Request #{idx}**\n\n"
            ticket_message += f"🎫 Ticket ID: `{ticket['ticket_id']}`\n"
            ticket_message += f"👤 User: @{username} ({user_id})\n"
            ticket_message += f"📦 Plan: {plan_name}\n"
            ticket_message += f"🆔 Binance ID: `{binance_id}`\n"
            ticket_message += f"💰 User Balance: {user_balance} credits\n"
            ticket_message += f"🔗 **Verify Link:**\n`{verify_link}`\n"
            ticket_message += f"📅 Created: {created_at}\n"
            ticket_message += f"📊 Status: {ticket.get('status', 'PENDING')}\n"
            
            keyboard = [
                [
                    InlineKeyboardButton(f"✅ Complete #{ticket['ticket_id']}", callback_data=f"admin_verify_complete_{ticket['ticket_id']}"),
                    InlineKeyboardButton(f"❌ Fail #{ticket['ticket_id']}", callback_data=f"admin_verify_fail_{ticket['ticket_id']}")
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            try:
                await query.message.reply_text(ticket_message, reply_markup=reply_markup, parse_mode='Markdown')
            except Exception as e:
                print(f"[DEBUG] Failed to send verify ticket message: {e}")
        
        if len(tickets) > 10:
            await query.message.reply_text(f"📋 Showing first 10 of {len(tickets)} pending verify requests", parse_mode='Markdown')

async def admin_pending_deposits(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show pending deposits to admin"""
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin only")
        return
    
    deposits = db.get_pending_deposits()
    
    if not deposits:
        await update.message.reply_text("✅ No pending deposits")
        return
    
    message = f"📊 **Pending Deposits ({len(deposits)}):**\n\n"
    
    for idx, deposit in enumerate(deposits[:10], 1):  # Show first 10
        user_data = db.get_user(deposit['user_id'])
        username = user_data.get('username', 'Unknown') if user_data else 'Unknown'
        user_id = deposit['user_id']
        order_id = deposit.get('order_id', 'N/A')
        binance_id = deposit.get('binance_id', 'N/A')
        created_at = deposit.get('created_at', 'N/A')[:16] if deposit.get('created_at') else 'N/A'
        
        message += f"**#{idx} Deposit ID: {deposit['deposit_id']}**\n"
        message += f"📋 Order ID: `{order_id}`\n"
        message += f"👤 User: @{username} ({user_id})\n"
        message += f"🆔 Binance ID: `{binance_id}`\n"
        message += f"💰 Amount: ${deposit['amount_usd']} USDT\n"
        message += f"🪙 Credits: {deposit['credits_expected']}\n"
        message += f"📅 Created: {created_at}\n"
        message += f"📊 Status: {deposit.get('status', 'PENDING')}\n\n"
        
        # Add approve/reject buttons for each deposit
        keyboard = [
            [
                InlineKeyboardButton(f"✅ Approve #{deposit['deposit_id']}", callback_data=f"admin_deposit_approve_{deposit['deposit_id']}"),
                InlineKeyboardButton(f"❌ Reject #{deposit['deposit_id']}", callback_data=f"admin_deposit_reject_{deposit['deposit_id']}")
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        deposit_message = f"**Deposit #{idx}**\n\n"
        deposit_message += f"🆔 Deposit ID: {deposit['deposit_id']}\n"
        deposit_message += f"📋 Order ID: `{order_id}`\n"
        deposit_message += f"👤 User: @{username} ({user_id})\n"
        deposit_message += f"🆔 Binance ID: `{binance_id}`\n"
        deposit_message += f"💰 Amount: ${deposit['amount_usd']} USDT\n"
        deposit_message += f"🪙 Credits: {deposit['credits_expected']}\n"
        deposit_message += f"📅 Created: {created_at}\n"
        
        try:
            await update.message.reply_text(deposit_message, reply_markup=reply_markup, parse_mode='Markdown')
        except Exception as e:
            print(f"[DEBUG] Failed to send deposit message: {e}")
    
    if len(deposits) > 10:
        await update.message.reply_text(f"📊 Showing first 10 of {len(deposits)} pending deposits", parse_mode='Markdown')

async def admin_pending_verify(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show pending verify requests to admin"""
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin only")
        return
    
    tickets = db.get_pending_verify_tickets()
    
    if not tickets:
        await update.message.reply_text("✅ No pending verify requests")
        return
    
    plans = db.get_all_plans()
    plan_dict = {str(p['plan_id']): p['name'] for p in plans}
    
    for idx, ticket in enumerate(tickets[:10], 1):  # Show first 10
        user_data = db.get_user(ticket['user_id'])
        username = user_data.get('username', 'Unknown') if user_data else 'Unknown'
        user_id = ticket['user_id']
        plan_name = plan_dict.get(str(ticket['plan_id']), 'Unknown')
        verify_link = ticket.get('verify_link', 'N/A')
        binance_id = ticket.get('binance_id', 'N/A')
        created_at = ticket.get('created_at', 'N/A')[:16] if ticket.get('created_at') else 'N/A'
        user_balance = user_data.get('balance', 0) if user_data else 0
        
        ticket_message = f"**Verify Request #{idx}**\n\n"
        ticket_message += f"🎫 Ticket ID: `{ticket['ticket_id']}`\n"
        ticket_message += f"👤 User: @{username} ({user_id})\n"
        ticket_message += f"📦 Plan: {plan_name}\n"
        ticket_message += f"🆔 Binance ID: `{binance_id}`\n"
        ticket_message += f"💰 User Balance: {user_balance} credits\n"
        ticket_message += f"🔗 **Verify Link:**\n`{verify_link}`\n"
        ticket_message += f"📅 Created: {created_at}\n"
        ticket_message += f"📊 Status: {ticket.get('status', 'PENDING')}\n"
        
        keyboard = [
            [
                InlineKeyboardButton(f"✅ Complete #{ticket['ticket_id']}", callback_data=f"admin_verify_complete_{ticket['ticket_id']}"),
                InlineKeyboardButton(f"❌ Fail #{ticket['ticket_id']}", callback_data=f"admin_verify_fail_{ticket['ticket_id']}")
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        try:
            await update.message.reply_text(ticket_message, reply_markup=reply_markup, parse_mode='Markdown')
        except Exception as e:
            print(f"[DEBUG] Failed to send verify ticket message: {e}")
    
    if len(tickets) > 10:
        await update.message.reply_text(f"📋 Showing first 10 of {len(tickets)} pending verify requests", parse_mode='Markdown')

# Admin command handlers
async def admin_add_credits_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin add credits command: /add_credits USER_ID AMOUNT"""
    if not is_admin(update.effective_user.id):
        return
    
    if not context.args or len(context.args) < 2:
        await update.message.reply_text("❌ Usage: `/add_credits USER_ID AMOUNT`", parse_mode='Markdown')
        return
    
    try:
        user_id = int(context.args[0])
        amount = float(context.args[1])
        db.admin_add_credits(user_id, amount, update.effective_user.id)
        user_data = db.get_user(user_id)
        await update.message.reply_text(
            f"✅ Added {amount} credits to user {user_id}\n"
            f"New balance: {user_data['balance'] if user_data else 0} credits",
            parse_mode='Markdown'
        )
    except (ValueError, IndexError):
        await update.message.reply_text("❌ Invalid format. Use: `/add_credits USER_ID AMOUNT`", parse_mode='Markdown')

async def admin_remove_credits_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin remove credits command: /remove_credits USER_ID AMOUNT"""
    if not is_admin(update.effective_user.id):
        return
    
    if not context.args or len(context.args) < 2:
        await update.message.reply_text("❌ Usage: `/remove_credits USER_ID AMOUNT`", parse_mode='Markdown')
        return
    
    try:
        user_id = int(context.args[0])
        amount = float(context.args[1])
        if db.admin_remove_credits(user_id, amount, update.effective_user.id):
            user_data = db.get_user(user_id)
            await update.message.reply_text(
                f"✅ Removed {amount} credits from user {user_id}\n"
                f"New balance: {user_data['balance'] if user_data else 0} credits",
                parse_mode='Markdown'
            )
        else:
            await update.message.reply_text("❌ Failed to remove credits (insufficient balance?)")
    except (ValueError, IndexError):
        await update.message.reply_text("❌ Invalid format. Use: `/remove_credits USER_ID AMOUNT`", parse_mode='Markdown')

async def admin_ban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin ban command: /ban USER_ID"""
    if not is_admin(update.effective_user.id):
        return
    
    if not context.args or len(context.args) < 1:
        await update.message.reply_text("❌ Usage: `/ban USER_ID`", parse_mode='Markdown')
        return
    
    try:
        user_id = int(context.args[0])
        db.ban_user(user_id)
        await update.message.reply_text(f"✅ User {user_id} has been banned")
    except ValueError:
        await update.message.reply_text("❌ Invalid user ID")

async def admin_unban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin unban command: /unban USER_ID"""
    if not is_admin(update.effective_user.id):
        return
    
    if not context.args or len(context.args) < 1:
        await update.message.reply_text("❌ Usage: `/unban USER_ID`", parse_mode='Markdown')
        return
    
    try:
        user_id = int(context.args[0])
        db.unban_user(user_id)
        await update.message.reply_text(f"✅ User {user_id} has been unbanned")
    except ValueError:
        await update.message.reply_text("❌ Invalid user ID")

# Admin plan management
async def admin_add_plan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin add plan: /add_plan NAME|DESCRIPTION"""
    if not is_admin(update.effective_user.id):
        return
    
    if not context.args or len(context.args) < 2:
        await update.message.reply_text("❌ Usage: `/add_plan NAME DESCRIPTION`\nExample: `/add_plan Premium Plan Premium verification service`", parse_mode='Markdown')
        return
    
    name = context.args[0]
    description = ' '.join(context.args[1:])
    
    try:
        plan_id = db.add_plan(name, description)
        await update.message.reply_text(f"✅ Plan added successfully!\nPlan ID: {plan_id}\nName: {name}")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def admin_update_plan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin update plan: /update_plan PLAN_ID NAME|DESCRIPTION"""
    if not is_admin(update.effective_user.id):
        return
    
    if not context.args or len(context.args) < 3:
        await update.message.reply_text("❌ Usage: `/update_plan PLAN_ID NAME DESCRIPTION`\nExample: `/update_plan 1 Basic Plan Basic verification`", parse_mode='Markdown')
        return
    
    try:
        plan_id = int(context.args[0])
        name = context.args[1]
        description = ' '.join(context.args[2:])
        db.update_plan(plan_id, name, description)
        await update.message.reply_text(f"✅ Plan {plan_id} updated successfully!")
    except (ValueError, IndexError):
        await update.message.reply_text("❌ Invalid format")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def admin_delete_plan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin delete plan: /delete_plan PLAN_ID"""
    if not is_admin(update.effective_user.id):
        return
    
    if not context.args or len(context.args) < 1:
        await update.message.reply_text("❌ Usage: `/delete_plan PLAN_ID`", parse_mode='Markdown')
        return
    
    try:
        plan_id = int(context.args[0])
        db.delete_plan(plan_id)
        await update.message.reply_text(f"✅ Plan {plan_id} deleted successfully!")
    except ValueError:
        await update.message.reply_text("❌ Invalid plan ID")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def admin_list_plans_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin list plans: /list_plans"""
    if not is_admin(update.effective_user.id):
        return
    
    plans = db.get_all_plans()
    if not plans:
        await update.message.reply_text("No plans found.")
        return
    
    message = "📦 **All Plans:**\n\n"
    for plan in plans:
        message += f"ID: {plan['plan_id']}\n"
        message += f"Name: {plan['name']}\n"
        message += f"Description: {plan['description']}\n\n"
    
    await update.message.reply_text(message, parse_mode='Markdown')

async def check_payment_automatically(context: ContextTypes.DEFAULT_TYPE):
    """Automatically check payment status in background"""
    if not hasattr(context, 'job') or not context.job:
        return
    
    job_data = context.job.data
    deposit_id = job_data.get('deposit_id')
    user_id = job_data.get('user_id')
    chat_id = job_data.get('chat_id')
    
    print(f"[DEBUG] Auto-checking payment for deposit_id={deposit_id}")
    
    deposit = db.get_deposit(deposit_id)
    if not deposit:
        print(f"[DEBUG] Deposit {deposit_id} not found - stopping job")
        if hasattr(context, 'job') and context.job:
            context.job.schedule_removal()
        return
    
    # If already approved, stop checking
    if deposit['status'] == 'APPROVED':
        print(f"[DEBUG] Deposit {deposit_id} already approved - stopping job")
        if hasattr(context, 'job') and context.job:
            context.job.schedule_removal()
        return
    
    # Check if expired
    if deposit.get('expires_at'):
        from datetime import datetime
        expires = datetime.fromisoformat(deposit['expires_at'])
        if datetime.now() > expires:
            print(f"[DEBUG] Deposit {deposit_id} expired - stopping job")
            if hasattr(context, 'job') and context.job:
                context.job.schedule_removal()
            return
    
    merchant_trade_no = deposit.get('merchant_trade_no')
    if not merchant_trade_no:
        return
    
    # Check payment status
    order_status = query_order(merchant_trade_no)
    
    if order_status and order_status.get('status') == 'PAID':
        print(f"[DEBUG] Payment detected automatically for deposit_id={deposit_id}")
        
        # Auto-verify and approve
        order_amount = order_status.get('orderAmount', 0)
        amount = deposit['amount_usd']
        
        # Verify amount matches
        if order_amount and abs(float(order_amount) - float(amount)) < 0.01:
            # Payment verified - Auto-approve
            db.mark_payment_verified(deposit_id)
            approval_result = db.approve_deposit(deposit_id, 0)
            
            if approval_result:
                user_data = db.get_user(deposit['user_id'])
                
                # Send success message to user
                try:
                    await context.bot.send_message(
                        chat_id,
                        f"✅ **Payment Automatically Verified & Approved!**\n\n"
                        f"💰 ${deposit['amount_usd']} payment confirmed.\n"
                        f"🪙 {deposit['credits_expected']} credits added to your account.\n\n"
                        f"💰 New Balance: {user_data['balance'] if user_data else 0} credits",
                        parse_mode='Markdown'
                    )
                except Exception as e:
                    print(f"[DEBUG] Failed to send message to user: {e}")
                
                # Send success notification to admin (only success message)
                try:
                    user_info = db.get_user(deposit['user_id'])
                    admin_message = f"""
✅ **Deposit Automatically Verified & Approved**

📋 Order ID: `{deposit.get('order_id', 'N/A')}`
🆔 Deposit ID: `{deposit_id}`
👤 User: {user_id}
💰 Amount: ${amount} USDT
🪙 Credits Added: {deposit['credits_expected']}
✅ Status: AUTO-APPROVED via Automatic System
🤖 System: Fully Automatic
"""
                    await context.bot.send_message(
                        DEPOSIT_ADMIN_ID,
                        admin_message,
                        parse_mode='Markdown'
                    )
                    print(f"[DEBUG] ✅ Success notification sent to admin (automatic)")
                except Exception as e:
                    print(f"[DEBUG] Failed to send admin notification: {e}")
                
                print(f"[DEBUG] Deposit {deposit_id} automatically approved")
                # Stop the job
                if hasattr(context, 'job') and context.job:
                    context.job.schedule_removal()
                return

async def verify_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Verify payment from user's Binance ID - Automatic verification"""
    query = update.callback_query
    await query.answer()
    
    deposit_id = int(query.data.replace('verify_payment_', ''))
    deposit = db.get_deposit(deposit_id)
    
    if not deposit:
        await query.edit_message_text("❌ Deposit not found")
        return
    
    if deposit['status'] == 'APPROVED':
        user_data = db.get_user(deposit['user_id'])
        await query.edit_message_text(
            f"✅ **Payment Already Approved!**\n\n"
            f"💰 ${deposit['amount_usd']} payment confirmed.\n"
            f"🪙 {deposit['credits_expected']} credits added.\n\n"
            f"💰 Current Balance: {user_data['balance']} credits",
            parse_mode='Markdown'
        )
        return
    
    # Check if already verified
    if deposit.get('payment_verified'):
        # If verified but not approved yet, check again
        await query.edit_message_text("⏳ Detecting payment... Please wait...")
        # Continue to verification below
    
    # Check expiration (only if expires_at exists and is valid)
    # Don't check expiration for manual payments immediately - allow admin verification
    proof = deposit.get('proof', '')
    is_manual_payment = ('Manual' in proof)
    
    if deposit.get('expires_at') and not is_manual_payment:
        try:
            from datetime import datetime
            expires_str = deposit['expires_at']
            if expires_str and expires_str != 'N/A' and expires_str != '':
                expires = datetime.fromisoformat(expires_str)
                if datetime.now() > expires:
                    await query.edit_message_text(
                        "❌ **Order Expired**\n\n"
                        "This payment order has expired. Please create a new deposit.",
                        parse_mode='Markdown'
                    )
                    return
        except Exception as e:
            print(f"[DEBUG] Error checking expiration: {e}")
            # Continue if expiration check fails
    
    # Verify payment using Binance API - Check 2 times with 30 second intervals
    merchant_trade_no = deposit.get('merchant_trade_no')
    user_binance_id = deposit.get('binance_id')
    admin_binance_id = ADMIN_BINANCE_ID
    amount = deposit['amount_usd']
    
    if not merchant_trade_no:
        await query.edit_message_text("❌ Order not found")
        return
    
    # Check payment status 2 times with 30 second intervals (total 1 minute)
    payment_detected = False
    order_status = None
    import asyncio
    
    for check_count in range(2):
        print(f"[DEBUG] ===== Payment check attempt {check_count + 1}/2 for deposit_id={deposit_id} =====")
        
        # Update message to show checking status
        try:
            status_msg = f"⏳ Detecting payment... (Check {check_count + 1}/2)\n\nPlease wait, checking Binance Pay system..."
            await query.edit_message_text(status_msg, parse_mode='Markdown')
            print(f"[DEBUG] Message updated: Check {check_count + 1}/2")
        except Exception as e:
            print(f"[DEBUG] Failed to edit message: {e}")
            # Try to send new message if edit fails
            try:
                await query.message.reply_text(status_msg, parse_mode='Markdown')
            except:
                pass
        
        # Wait 30 seconds before second check (except first check)
        if check_count > 0:
            print(f"[DEBUG] Waiting 30 seconds before next check...")
            await asyncio.sleep(30)
            print(f"[DEBUG] Wait completed, proceeding to check...")
        
        # Check Binance Pay order status via API
        print(f"[DEBUG] Calling query_order for merchant_trade_no={merchant_trade_no}")
        print(f"[DEBUG] User Binance ID: {user_binance_id}, Amount: ${amount}, Admin Binance ID: {admin_binance_id}")
        
        try:
            # Run synchronous query_order in executor to avoid blocking
            loop = asyncio.get_event_loop()
            print(f"[DEBUG] Calling query_order with merchant_trade_no: {merchant_trade_no}")
            order_status = await loop.run_in_executor(None, query_order, merchant_trade_no)
            print(f"[DEBUG] query_order returned: {order_status}")
            
            # If order_status is None, log the reason
            if order_status is None:
                print(f"[DEBUG] ⚠️ query_order returned None - possible reasons:")
                print(f"[DEBUG]   1. Order was not created in Binance Pay system (manual payment)")
                print(f"[DEBUG]   2. API authentication failed")
                print(f"[DEBUG]   3. Order does not exist with merchant_trade_no: {merchant_trade_no}")
        except Exception as e:
            print(f"[DEBUG] ❌ Error calling query_order: {e}")
            import traceback
            traceback.print_exc()
            order_status = None
        
        print(f"[DEBUG] Order status result: {order_status}")
        
        # Check status
        if order_status:
            status = order_status.get('status', 'UNKNOWN')
            print(f"[DEBUG] Payment status on attempt {check_count + 1}: {status}")
            
            # If payment is PAID, break the loop
            if status == 'PAID':
                payment_detected = True
                print(f"[DEBUG] ✅ Payment detected on attempt {check_count + 1}!")
                break
            else:
                print(f"[DEBUG] Payment status is {status}, not PAID yet")
        else:
            print(f"[DEBUG] Order status is None - order not found or API error")
        
        print(f"[DEBUG] ===== End of check {check_count + 1}/2 =====")
    
    # Check if payment was detected
    print(f"[DEBUG] Final check: payment_detected={payment_detected}, order_status={order_status}")
    
    if not payment_detected:
        # Payment not detected after 2 checks (1 minute)
        print(f"[DEBUG] Payment not detected after 2 checks - Manual payment or still processing")
        
        # Check if this is a manual payment (no Binance Pay order)
        proof = deposit.get('proof', '')
        is_manual_payment = ('Manual' in proof)
        
        if is_manual_payment:
            # Manual payment - notify admin when user clicks "I Paid"
            print(f"[DEBUG] Manual payment - notifying admin for verification")
            user = update.effective_user
            all_deposits = db.get_pending_deposits()
            serial_no = len(all_deposits)
            
            try:
                admin_message = f"""
🔔 **Payment Verification Required**

#{serial_no} Order ID: `{deposit.get('order_id', 'N/A')}`
🆔 Deposit ID: `{deposit_id}`
👤 User: @{user.username or user.first_name} ({deposit['user_id']})
💰 Amount: ${amount} USDT
🪙 Expected Credits: {deposit['credits_expected']}
🆔 User Binance ID: {user_binance_id}
💳 Admin Binance ID: `{admin_binance_id}`
📊 Status: PENDING - Manual Verification Required
⏰ Expires: {deposit.get('expires_at', 'N/A')[:16] if deposit.get('expires_at') else 'N/A'}

⚠️ User claims payment was sent. Please verify in Binance account and approve/reject.
"""
                keyboard = [
                    [
                        InlineKeyboardButton("✅ Approve", callback_data=f"admin_deposit_approve_{deposit_id}"),
                        InlineKeyboardButton("❌ Reject", callback_data=f"admin_deposit_reject_{deposit_id}")
                    ]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await context.bot.send_message(
                    DEPOSIT_ADMIN_ID,
                    admin_message,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
                await query.edit_message_text(
                    f"⏳ **Manual Payment - Admin Verification**\n\n"
                    f"Payment was sent manually to Binance ID: `{admin_binance_id}`\n\n"
                    f"**Status:** Admin has been notified for manual verification.\n"
                    f"Please wait for admin to verify your payment.\n\n"
                    f"You will receive a notification once payment is verified and approved.",
                    parse_mode='Markdown'
                )
            except Exception as e:
                print(f"[DEBUG] Failed to notify admin: {e}")
                await query.edit_message_text(
                    f"⏳ **Manual Payment Detected**\n\n"
                    f"Payment was sent manually. Admin will verify manually.\n"
                    f"Please wait for verification.",
                    parse_mode='Markdown'
                )
        else:
            # Binance Pay order exists but payment not detected
            await query.edit_message_text(
                f"❌ **Payment Not Detected**\n\n"
                f"**Status:** Payment not found after checking 2 times (1 minute)\n\n"
                f"**Possible Reasons:**\n"
                f"• Payment was not sent yet\n"
                f"• Payment is still processing\n\n"
                f"**What to do:**\n"
                f"1. ✅ Verify you completed the payment\n"
                f"2. ✅ Verify payment amount: ${amount} USDT\n"
                f"3. ⏰ Wait 2-3 minutes and try again\n"
                f"4. 🔄 Click 'I Paid - Verify Now' again\n\n"
                f"**Note:** If payment was sent correctly, please wait a few minutes and try again.",
                parse_mode='Markdown'
            )
        return
    
    # Payment detected - verify and approve
    print(f"[DEBUG] Processing detected payment...")
    
    if order_status and order_status.get('status') == 'PAID':
        print(f"[DEBUG] Payment found with status PAID")
        # Payment found and paid
        buyer_info = order_status.get('buyer', {})
        actual_binance_id = buyer_info.get('referenceBuyerId') or buyer_info.get('buyerId', '')
        order_amount = order_status.get('orderAmount', 0)
        
        # Verify Binance ID matches and amount matches
        print(f"[DEBUG] Checking: actual_binance_id={actual_binance_id}, user_binance_id={user_binance_id}, order_amount={order_amount}, amount={amount}")
        
        # Check if payment is valid
        # If order is PAID, we trust it (Binance Pay API verified it)
        # We'll verify amount matches (most important)
        amount_valid = True
        if order_amount:
            amount_valid = abs(float(order_amount) - float(amount)) < 0.01
            print(f"[DEBUG] Amount check: order_amount={order_amount}, expected={amount}, valid={amount_valid}")
        
        # Binance ID check (optional - if available)
        binance_id_valid = True
        if actual_binance_id:
            binance_id_valid = (actual_binance_id == user_binance_id)
            print(f"[DEBUG] Binance ID check: actual={actual_binance_id}, expected={user_binance_id}, valid={binance_id_valid}")
        
        # If payment is PAID and amount matches, approve it
        if amount_valid:
            print(f"[DEBUG] Payment verified - Auto-approving deposit_id={deposit_id}")
            # Payment verified - Auto-approve
            db.mark_payment_verified(deposit_id)
            
            # Auto-approve deposit and add credits
            approval_result = db.approve_deposit(deposit_id, 0)  # 0 = system auto-approve
            print(f"[DEBUG] approve_deposit result: {approval_result}")
            
            if approval_result:
                print(f"[DEBUG] Deposit approved successfully - fetching user data")
                user_data = db.get_user(deposit['user_id'])
                print(f"[DEBUG] User balance after approval: {user_data['balance'] if user_data else 'N/A'}")
                user = update.effective_user
                
                # Send success message to user
                try:
                    await query.edit_message_text(
                        f"✅ **Payment Detected & Approved!**\n\n"
                        f"💰 ${deposit['amount_usd']} payment confirmed.\n"
                        f"🪙 {deposit['credits_expected']} credits added to your account.\n\n"
                        f"💰 New Balance: {user_data['balance'] if user_data else 0} credits",
                        parse_mode='Markdown'
                    )
                except Exception as e:
                    print(f"[DEBUG] Failed to edit success message: {e}")
                
                # Send success notification to admin (not approval request)
                try:
                    admin_message = f"""
✅ **Deposit Successfully Verified & Approved**

📋 Order ID: `{deposit.get('order_id', 'N/A')}`
🆔 Deposit ID: `{deposit_id}`
👤 User: @{user.username or user.first_name} ({deposit['user_id']})
💰 Amount: ${amount} USDT
🪙 Credits Added: {deposit['credits_expected']}
🆔 User Binance ID: {user_binance_id}
✅ Status: AUTO-APPROVED via Binance API
"""
                    await context.bot.send_message(
                        DEPOSIT_ADMIN_ID,
                        admin_message,
                        parse_mode='Markdown'
                    )
                except Exception as e:
                    print(f"[DEBUG] Failed to send admin notification: {e}")
            else:
                print(f"[DEBUG] approve_deposit returned False")
                try:
                    await query.edit_message_text(
                        "❌ **Payment Detected but Approval Failed**\n\n"
                        "Payment was detected but couldn't add credits.\n"
                        "Please contact support.",
                        parse_mode='Markdown'
                    )
                except Exception as e:
                    print(f"[DEBUG] Failed to edit fail message: {e}")
            return
        else:
            # Payment found but amount doesn't match
            print(f"[DEBUG] Amount mismatch - showing fail message")
            try:
                await query.edit_message_text(
                    f"❌ **Payment Verification Failed**\n\n"
                    f"Payment was detected but amount doesn't match:\n"
                    f"• Expected Amount: ${amount}\n"
                    f"• Found Amount: ${order_amount}\n\n"
                    f"Please contact support if you sent the correct amount.",
                    parse_mode='Markdown'
                )
            except Exception as e:
                print(f"[DEBUG] Failed to edit amount mismatch message: {e}")
            return
    else:
        # This should not happen if payment_detected is True, but keeping as safety
        print(f"[DEBUG] Payment detected flag is True but order_status is not PAID")
        try:
            await query.edit_message_text(
                f"❌ **Payment Verification Error**\n\n"
                f"Payment detection error. Please try again.",
                parse_mode='Markdown'
            )
        except Exception as e:
            print(f"[DEBUG] Failed to edit error message: {e}")
        return

async def check_payment_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Check payment status for user"""
    query = update.callback_query
    await query.answer()
    
    deposit_id = int(query.data.replace('check_payment_', ''))
    deposit = db.get_deposit(deposit_id)
    
    if not deposit:
        await query.edit_message_text("❌ Deposit not found")
        return
    
    if deposit['status'] == 'APPROVED':
        await query.edit_message_text("✅ Payment already approved!")
        return
    
    if not deposit.get('merchant_trade_no'):
        await query.edit_message_text("❌ Payment order not found")
        return
    
    # Query Binance Pay for status
    order_status = query_order(deposit['merchant_trade_no'])
    
    if order_status:
        status = order_status.get('status', 'UNKNOWN')
        if status == 'PAID':
            # Auto-approve if paid
            if db.approve_deposit(deposit_id, 0):  # 0 = system auto-approve
                user_data = db.get_user(deposit['user_id'])
                await query.edit_message_text(
                    f"✅ **Payment Confirmed!**\n\n"
                    f"💰 ${deposit['amount_usd']} payment received.\n"
                    f"🪙 {deposit['credits_expected']} credits added to your account.\n\n"
                    f"💰 New Balance: {user_data['balance']} credits",
                    parse_mode='Markdown'
                )
            else:
                await query.edit_message_text("✅ Payment received! Processing...")
        elif status == 'CANCELED':
            await query.edit_message_text("❌ Payment was canceled")
        else:
            await query.edit_message_text(f"⏳ Payment status: {status}\n\nPlease wait...")
    else:
        await query.edit_message_text("⏳ Checking payment status...\n\nIf payment is completed, please wait a moment.")

async def cancel_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel deposit order"""
    query = update.callback_query
    await query.answer()
    
    deposit_id = int(query.data.replace('cancel_order_', ''))
    deposit = db.get_deposit(deposit_id)
    
    if not deposit:
        await query.edit_message_text("❌ Order not found")
        return
    
    if deposit['status'] == 'APPROVED':
        await query.edit_message_text("❌ Cannot cancel - Payment already approved!")
        return
    
    # Update status to canceled
    db.update_deposit_status(deposit_id, 'CANCELED')
    
    # Edit message first
    await query.edit_message_text(
        "❌ **Order Canceled**\n\n"
        "Your deposit order has been canceled.\n"
        "You can create a new deposit anytime.",
        parse_mode='Markdown'
    )
    
    # Send main menu as new message
    try:
        await query.message.reply_text(
            "Main Menu:",
            reply_markup=get_main_menu()
        )
    except Exception as e:
        print(f"[DEBUG] Failed to send main menu: {e}")

async def support_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Support handler"""
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(
        "💬 **Support**\n\n"
        "For any issues or questions:\n"
        "1. Check your payment status\n"
        "2. Verify your Binance ID is correct\n"
        "3. Contact admin if payment not verified\n\n"
        "Admin: @AdminUsername",
        parse_mode='Markdown'
    )

async def admin_check_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin check payment status"""
    query = update.callback_query
    await query.answer()
    
    if not is_admin(query.from_user.id):
        await query.edit_message_text("❌ Admin only")
        return
    
    deposit_id = int(query.data.replace('admin_check_payment_', ''))
    deposit = db.get_deposit(deposit_id)
    
    if not deposit:
        await query.edit_message_text("❌ Deposit not found")
        return
    
    if not deposit.get('merchant_trade_no'):
        await query.edit_message_text("❌ Payment order not found")
        return
    
    # Query Binance Pay
    order_status = query_order(deposit['merchant_trade_no'])
    
    if order_status:
        status = order_status.get('status', 'UNKNOWN')
        message = f"""
📊 **Payment Status**

🆔 Deposit ID: {deposit_id}
📋 Order ID: {deposit['merchant_trade_no']}
💰 Amount: ${deposit['amount_usd']}
📊 Status: {status}
"""
        await query.edit_message_text(message, parse_mode='Markdown')
    else:
        await query.edit_message_text("❌ Could not fetch payment status")

async def admin_deposit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle admin deposit approve/reject"""
    query = update.callback_query
    await query.answer()
    
    if not is_admin(query.from_user.id):
        await query.edit_message_text("❌ Admin only")
        return
    
    if 'approve' in query.data:
        deposit_id = int(query.data.replace('admin_deposit_approve_', ''))
        print(f"[DEBUG] ===== Admin Approving Deposit {deposit_id} =====")
        
        deposit = db.get_deposit(deposit_id)
        print(f"[DEBUG] get_deposit result: {deposit}")
        
        if not deposit:
            print(f"[DEBUG] ❌ Deposit {deposit_id} not found in database")
            try:
                await query.edit_message_text("❌ Deposit not found")
            except:
                await query.message.reply_text("❌ Deposit not found")
            return
        
        # Check status - handle None case
        deposit_status = deposit.get('status')
        if deposit_status is None or deposit_status == '':
            deposit_status = 'PENDING'
            print(f"[DEBUG] ⚠️ Deposit status was None/empty, setting to PENDING")
        
        print(f"[DEBUG] Deposit status: {deposit_status}")
        if deposit_status == 'APPROVED':
            try:
                await query.edit_message_text("✅ Deposit already approved!")
            except:
                await query.message.reply_text("✅ Deposit already approved!")
            return
        
        if deposit_status != 'PENDING':
            print(f"[DEBUG] ⚠️ Deposit status is {deposit_status}, not PENDING")
            try:
                await query.edit_message_text(
                    f"❌ **Cannot Approve**\n\n"
                    f"Deposit status is: {deposit_status}\n"
                    f"Only PENDING deposits can be approved.",
                    parse_mode='Markdown'
                )
            except:
                await query.message.reply_text(
                    f"❌ **Cannot Approve**\n\n"
                    f"Deposit status is: {deposit_status}\n"
                    f"Only PENDING deposits can be approved.",
                    parse_mode='Markdown'
                )
            return
        
        # Approve deposit and add credits
        print(f"[DEBUG] ===== Admin Approving Deposit {deposit_id} =====")
        print(f"[DEBUG] Deposit data: {deposit}")
        print(f"[DEBUG] Admin ID: {query.from_user.id}")
        
        approval_result = db.approve_deposit(deposit_id, query.from_user.id)
        print(f"[DEBUG] approve_deposit returned: {approval_result}")
        
        if approval_result:
            user_data = db.get_user(deposit['user_id'])
            print(f"[DEBUG] User data after approval: {user_data}")
            
            if not user_data:
                await query.edit_message_text(
                    f"❌ **Error: User not found**\n\n"
                    f"Deposit was approved but user data could not be retrieved.",
                    parse_mode='Markdown'
                )
                return
            
            try:
                await query.edit_message_text(
                    f"✅ **Deposit Approved**\n\n"
                    f"🆔 Deposit ID: {deposit_id}\n"
                    f"📋 Order ID: `{deposit.get('order_id', 'N/A')}`\n"
                    f"💰 ${deposit['amount_usd']} → {deposit['credits_expected']} credits added\n"
                    f"👤 User: {deposit['user_id']}\n"
                    f"💰 User New Balance: {user_data['balance']} credits",
                    parse_mode='Markdown'
                )
            except Exception as e:
                print(f"[DEBUG] Failed to edit approval message: {e}")
                try:
                    await query.message.reply_text(
                        f"✅ **Deposit Approved**\n\n"
                        f"🆔 Deposit ID: {deposit_id}\n"
                        f"📋 Order ID: `{deposit.get('order_id', 'N/A')}`\n"
                        f"💰 ${deposit['amount_usd']} → {deposit['credits_expected']} credits added\n"
                        f"👤 User: {deposit['user_id']}\n"
                        f"💰 User New Balance: {user_data['balance']} credits",
                        parse_mode='Markdown'
                    )
                except Exception as e2:
                    print(f"[DEBUG] Failed to send approval message: {e2}")
            
            # Notify user
            try:
                await context.bot.send_message(
                    deposit['user_id'],
                    f"✅ **Deposit Approved!**\n\n"
                    f"💰 ${deposit['amount_usd']} deposit approved.\n"
                    f"🪙 {deposit['credits_expected']} credits added to your account.\n\n"
                    f"💰 New Balance: {user_data['balance']} credits",
                    parse_mode='Markdown'
                )
                print(f"[DEBUG] ✅ User notified of deposit approval")
            except Exception as e:
                print(f"[DEBUG] Failed to notify user: {e}")
        else:
            print(f"[DEBUG] ❌ approve_deposit returned False")
            # Get more details about why it failed
            deposit_check = db.get_deposit(deposit_id)
            print(f"[DEBUG] Deposit status after failed approval: {deposit_check}")
            
            error_msg = f"❌ **Failed to Approve Deposit**\n\n"
            error_msg += f"🆔 Deposit ID: {deposit_id}\n"
            error_msg += f"📊 Current Status: {deposit_check.get('status', 'UNKNOWN') if deposit_check else 'NOT FOUND'}\n\n"
            error_msg += f"Please check:\n"
            error_msg += f"• Deposit exists\n"
            error_msg += f"• Deposit status is PENDING\n"
            error_msg += f"• Database connection is working\n\n"
            error_msg += f"Contact support if issue persists."
            
            try:
                await query.edit_message_text(error_msg, parse_mode='Markdown')
            except Exception as e:
                print(f"[DEBUG] Failed to edit error message: {e}")
                try:
                    await query.message.reply_text(error_msg, parse_mode='Markdown')
                except Exception as e2:
                    print(f"[DEBUG] Failed to send error message: {e2}")
    
    elif 'reject' in query.data:
        deposit_id = int(query.data.replace('admin_deposit_reject_', ''))
        print(f"[DEBUG] ===== Admin Rejecting Deposit {deposit_id} =====")
        
        deposit = db.get_deposit(deposit_id)
        if not deposit:
            try:
                await query.edit_message_text("❌ Deposit not found")
            except:
                await query.message.reply_text("❌ Deposit not found")
            return
        
        db.reject_deposit(deposit_id, query.from_user.id)
        deposit_after = db.get_deposit(deposit_id)
        
        await query.edit_message_text(
            f"❌ **Deposit Rejected**\n\n"
            f"🆔 Deposit ID: {deposit_id}",
            parse_mode='Markdown'
        )
        
        # Notify user
        try:
            await context.bot.send_message(
                deposit['user_id'],
                f"❌ **Deposit Rejected**\n\n"
                f"Your deposit request (ID: {deposit_id}) has been rejected.\n"
                f"Please contact support if you have questions.",
                parse_mode='Markdown'
            )
        except:
            pass

async def admin_verify_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle admin verify complete/fail"""
    query = update.callback_query
    await query.answer()
    
    if not is_admin(query.from_user.id):
        await query.edit_message_text("❌ Admin only")
        return
    
    ticket_id = int(query.data.split('_')[-1])
    ticket = db.get_verify_ticket(ticket_id)
    
    if not ticket:
        await query.edit_message_text("❌ Ticket not found")
        return
    
    if 'complete' in query.data:
        # Credits already deducted on submission - just complete the ticket
        user_data = db.get_user(ticket['user_id'])
        
        # Complete ticket (credits already deducted, keep them)
        db.complete_verify_ticket(ticket_id, query.from_user.id, 'COMPLETE')
        
        await query.edit_message_text(
            f"✅ **Verify Request Completed**\n\n"
            f"🎫 Ticket ID: {ticket_id}\n"
            f"💰 {MIN_VERIFY_CREDITS} credits deducted (already held).",
            parse_mode='Markdown'
        )
        
        # Notify user with formatted success message
        try:
            success_message = f"""🎊🎉✨ CONGRATULATIONS! ✨🎉🎊

═══════════════════════════════════
🏆 VERIFICATION APPROVED! 🏆
═══════════════════════════════════
✅ Status: VERIFIED
💎 Cost: {MIN_VERIFY_CREDITS} Credit

═══════════════════════════════════
🎁 CLAIM YOUR FREE GOOGLE AI PRO! 🎁
═══════════════════════════════════
🚀 Enjoy 1 YEAR of Google AI Pro FREE! 🚀"""
            
            await context.bot.send_message(
                ticket['user_id'],
                success_message,
                parse_mode='Markdown'
            )
        except Exception as e:
            print(f"[DEBUG] Failed to notify user: {e}")
    
    elif 'fail' in query.data:
        # Refund credits on fail (credits were already deducted on submission)
        user_data = db.get_user(ticket['user_id'])
        
        # Refund credits
        db.add_credits(ticket['user_id'], MIN_VERIFY_CREDITS, 'VERIFY_REFUND', f'Verify request rejected - Ticket {ticket_id} refund')
        
        # Complete ticket
        db.complete_verify_ticket(ticket_id, query.from_user.id, 'FAIL')
        
        await query.edit_message_text(
            f"❌ **Verify Request Failed**\n\n"
            f"🎫 Ticket ID: {ticket_id}\n"
            f"💰 {MIN_VERIFY_CREDITS} credits refunded to user.",
            parse_mode='Markdown'
        )
        
        # Notify user with formatted failure message
        try:
            failure_message = f"""❌ Verification Failed
🌐 CHANGE YOUR VPN - You MUST use a COMPLETELY DIFFERENT VPN SERVER or DIFFERENT VPN PROVIDER
⚠️ THIS IS MANDATORY - Using the same VPN will result in the same rejection!
🖥 Use Google Chrome in Incognito Mode (Ctrl+Shift+N)

📋 Steps:
1️⃣ DISCONNECT your current VPN
2️⃣ CONNECT to a DIFFERENT VPN server (preferably USA)
3️⃣ Open Chrome Incognito (Ctrl+Shift+N)
4️⃣ Get a NEW verification link

⚠️ WARNING: If you don't change your VPN, you will get rejected again!
💡 PRO TIP FOR 100% SUCCESS RATE 💡 
Contact Admin: @shawon200"""
            
            await context.bot.send_message(
                ticket['user_id'],
                failure_message,
                parse_mode='Markdown'
            )
        except Exception as e:
            print(f"[DEBUG] Failed to notify user: {e}")

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel current operation"""
    context.user_data.clear()
    await update.message.reply_text(
        "❌ Operation cancelled.",
        reply_markup=get_main_menu()
    )
    return ConversationHandler.END

async def cancel_deposit_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel deposit conversation when user clicks other buttons"""
    context.user_data.clear()
    # Don't send cancel message, just end conversation - the button handler will handle the action
    return ConversationHandler.END

async def announcement_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start announcement flow"""
    query = update.callback_query
    if query:
        await query.answer()
        await query.message.reply_text(
            "📢 **Send Announcement**\n\n"
            "Please send your announcement message.\n"
            "You can send:\n"
            "• Text message\n"
            "• Photo with caption\n\n"
            "Type /cancel to cancel.",
            parse_mode='Markdown'
        )
    return WAITING_FOR_ANNOUNCEMENT

async def handle_announcement(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle announcement message (text or photo)"""
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin only")
        return ConversationHandler.END
    
    admin_id = update.effective_user.id
    message_text = None
    photo_file_id = None
    
    # Check if it's a photo
    if update.message.photo:
        photo_file_id = update.message.photo[-1].file_id  # Get highest quality
        message_text = update.message.caption or "🚨 **Announcement** 🚨"
    elif update.message.text:
        message_text = update.message.text
    else:
        await update.message.reply_text(
            "❌ Please send a text message or photo with caption.\n"
            "Type /cancel to cancel."
        )
        return WAITING_FOR_ANNOUNCEMENT
    
    # Get all users
    all_users = db.get_all_users(limit=10000)
    total_users = len(all_users)
    
    if total_users == 0:
        await update.message.reply_text("❌ No users found to send announcement.")
        return ConversationHandler.END
    
    # Create announcement record
    from datetime import datetime
    now = datetime.now().isoformat()
    announcement_id = db.create_announcement(admin_id, message_text, photo_file_id, total_users)
    
    # Send confirmation
    await update.message.reply_text(
        f"📢 **Announcement Created**\n\n"
        f"📊 Total Users: {total_users}\n"
        f"⏳ Sending announcement to all users...\n\n"
        f"Please wait, this may take a few minutes.",
        parse_mode='Markdown'
    )
    
    # Send announcement to all users in background
    sent_count = 0
    failed_count = 0
    
    print(f"[DEBUG] Starting to send announcement to {total_users} users...")
    
    for idx, user in enumerate(all_users, 1):
        try:
            if photo_file_id:
                await context.bot.send_photo(
                    user['user_id'],
                    photo=photo_file_id,
                    caption=message_text,
                    parse_mode='Markdown'
                )
            else:
                await context.bot.send_message(
                    user['user_id'],
                    message_text,
                    parse_mode='Markdown'
                )
            sent_count += 1
            db.record_announcement_recipient(announcement_id, user['user_id'], 'SENT')
            
            # Progress update every 50 users
            if idx % 50 == 0:
                print(f"[DEBUG] Progress: {idx}/{total_users} users processed, {sent_count} sent, {failed_count} failed")
        except Exception as e:
            failed_count += 1
            error_msg = str(e)[:200]  # Limit error message length
            db.record_announcement_recipient(announcement_id, user['user_id'], 'FAILED', error_msg)
            print(f"[DEBUG] Failed to send announcement to user {user['user_id']}: {e}")
    
    print(f"[DEBUG] Announcement sending completed: {sent_count} sent, {failed_count} failed out of {total_users} total")
    
    # Update announcement status
    db.update_announcement_status(announcement_id, sent_count, failed_count)
    
    # Send result to admin - ALWAYS send result
    success_rate = (sent_count / total_users * 100) if total_users > 0 else 0
    result_message = f"""✅ **Announcement Sent!**

📊 **Results:**
• Total Users: {total_users}
• ✅ Sent: {sent_count}
• ❌ Failed: {failed_count}
• 📈 Success Rate: {success_rate:.1f}%

🚨 **Announcement ID:** `{announcement_id}`"""
    
    try:
        await update.message.reply_text(
            result_message,
            parse_mode='Markdown'
        )
        print(f"[DEBUG] ✅ Result message sent to admin: {sent_count} sent, {failed_count} failed")
    except Exception as e:
        print(f"[DEBUG] ❌ Failed to send result message: {e}")
        import traceback
        traceback.print_exc()
        # Try to send a simple message without markdown
        try:
            simple_message = f"✅ Announcement sent to {sent_count} users. Failed: {failed_count} out of {total_users} total."
            await update.message.reply_text(simple_message)
            print(f"[DEBUG] ✅ Simple result message sent")
        except Exception as e2:
            print(f"[DEBUG] ❌ Failed to send simple result message: {e2}")
            # Last resort - print to console
            print(f"[ANNOUNCEMENT RESULT] Total: {total_users}, Sent: {sent_count}, Failed: {failed_count}")
    
    return ConversationHandler.END

