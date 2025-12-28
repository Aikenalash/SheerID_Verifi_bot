import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ConversationHandler, filters, ContextTypes
from handlers import *
from config import BOT_TOKEN

# Enable logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

def main():
    """Start the bot"""
    # Create application with job queue for automatic payment checking
    application = Application.builder().token(BOT_TOKEN).build()
    
    # Add command handlers FIRST (before conversation handlers)
    application.add_handler(CommandHandler("start", start_command))
    
    # Add callback handlers BEFORE conversation handlers
    application.add_handler(CallbackQueryHandler(admin_deposit_callback, pattern="^admin_deposit_"))
    application.add_handler(CallbackQueryHandler(admin_verify_callback, pattern="^admin_verify_"))
    application.add_handler(CallbackQueryHandler(check_payment_status, pattern="^check_payment_"))
    application.add_handler(CallbackQueryHandler(admin_check_payment, pattern="^admin_check_payment_"))
    application.add_handler(CallbackQueryHandler(verify_payment, pattern="^verify_payment_"))
    application.add_handler(CallbackQueryHandler(cancel_order, pattern="^cancel_order_"))
    application.add_handler(CallbackQueryHandler(support_handler, pattern="^support$"))
    application.add_handler(CallbackQueryHandler(admin_user_action, pattern="^admin_user"))
    # Note: admin_menu_announcement is handled by announcement_conv, so exclude it from admin_menu handler
    application.add_handler(CallbackQueryHandler(admin_menu, pattern="^admin_menu_(deposits|verify|user)$"))
    
    # Add message handlers
    application.add_handler(MessageHandler(filters.Regex("^🪙 Balance$"), check_balance))
    application.add_handler(MessageHandler(filters.Regex("^🎁 Referral$"), referral_link))
    
    # Admin handlers
    application.add_handler(CommandHandler("admin", admin_menu))
    application.add_handler(CommandHandler("add_credits", admin_add_credits_command))
    application.add_handler(CommandHandler("remove_credits", admin_remove_credits_command))
    application.add_handler(CommandHandler("ban", admin_ban_command))
    application.add_handler(CommandHandler("unban", admin_unban_command))
    application.add_handler(CommandHandler("add_plan", admin_add_plan_command))
    application.add_handler(CommandHandler("update_plan", admin_update_plan_command))
    application.add_handler(CommandHandler("delete_plan", admin_delete_plan_command))
    application.add_handler(CommandHandler("list_plans", admin_list_plans_command))
    application.add_handler(MessageHandler(filters.Regex("^📊 Pending Deposits$"), admin_pending_deposits))
    application.add_handler(MessageHandler(filters.Regex("^📋 Pending Verify$"), admin_pending_verify))
    application.add_handler(MessageHandler(filters.Regex("^👤 User Management$"), admin_user_management))
    
    # Deposit conversation handler
    async def cancel_deposit_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Cancel deposit conversation when user clicks other buttons"""
        context.user_data.clear()
        # Don't send cancel message, just end conversation - the button handler will handle the action
        return ConversationHandler.END
    
    deposit_conv = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^💳 Deposit$"), deposit_start)],
        states={
            WAITING_FOR_DEPOSIT_AMOUNT: [
                CallbackQueryHandler(select_deposit_amount, pattern="^deposit_"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_custom_deposit_amount)
            ],
            WAITING_FOR_DEPOSIT_BINANCE_ID: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_deposit_binance_id)
            ],
        },
        fallbacks=[
            CommandHandler("start", start_command),
            CommandHandler("cancel", cancel), 
            MessageHandler(filters.Regex("^/cancel$"), cancel),
            MessageHandler(filters.Regex("^🪙 Balance$"), cancel_deposit_conversation),
            MessageHandler(filters.Regex("^✅ Verify$"), cancel_deposit_conversation),
            MessageHandler(filters.Regex("^🎁 Referral$"), cancel_deposit_conversation)
        ],
        per_message=False
    )
    
    # Verify request conversation handler
    verify_conv = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^✅ Verify$"), verify_request_start)],
        states={
            WAITING_FOR_VERIFY_LINK: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_verify_link)
            ],
        },
        fallbacks=[
            CommandHandler("start", start_command),
            CommandHandler("cancel", cancel), 
            MessageHandler(filters.Regex("^/cancel$"), cancel),
            MessageHandler(filters.Regex("^✅ Verify$"), verify_request_start)  # Allow re-entry
        ],
        per_message=False
    )
    
    # Announcement conversation handler
    announcement_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(announcement_start, pattern="^admin_menu_announcement$")],
        states={
            WAITING_FOR_ANNOUNCEMENT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_announcement),
                MessageHandler(filters.PHOTO, handle_announcement)
            ],
        },
        fallbacks=[
            CommandHandler("start", start_command),
            CommandHandler("cancel", cancel),
            MessageHandler(filters.Regex("^/cancel$"), cancel)
        ],
        per_message=False
    )
    
    # Conversation handlers (add LAST)
    application.add_handler(deposit_conv)
    application.add_handler(verify_conv)
    application.add_handler(announcement_conv)
    
    # Error handler
    async def error_handler(update: object, context):
        """Log the error and send a telegram message to notify the developer."""
        logger.error(msg="Exception while handling an update:", exc_info=context.error)
    
    application.add_error_handler(error_handler)
    
    # Start bot
    logger.info("Bot starting...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()

