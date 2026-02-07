import os
import sqlite3
import asyncio
from datetime import datetime, timedelta
from keep_alive import keep_alive

from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters

# ================= CONFIG =================
BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

TASK_REWARD = 5  # coins per task
TASK_RESET_TIME = timedelta(hours=24)

# ================= TASKS =================
TASKS = {
    "watch": {"name": "🎥 Watch Video", "secret": "VIDEO123"},
    "visit": {"name": "🌐 Visit Website", "secret": "VISIT123"},
    "airdrop": {"name": "🪂 Claim Airdrop", "secret": "AIRDROP123"},
}

# ================= DATABASE =================
DB_FILE = "bot_db.sqlite3"
conn = sqlite3.connect(DB_FILE, check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    balance INTEGER DEFAULT 0,
    ref_code TEXT UNIQUE,
    referred_by TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS tasks (
    user_id INTEGER,
    task TEXT,
    completed INTEGER DEFAULT 0,
    UNIQUE(user_id, task)
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS withdrawals (
    user_id INTEGER,
    method TEXT,
    info TEXT,
    amount INTEGER,
    status TEXT DEFAULT 'Pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
conn.commit()

# ================= HELPERS =================
def ref_code(uid):
    return f"REF{uid}"

def add_user(uid, referred_by=None):
    cursor.execute("INSERT OR IGNORE INTO users (user_id, ref_code, referred_by) VALUES (?, ?, ?)",
                   (uid, ref_code(uid), referred_by))
    conn.commit()

def add_balance(uid, amount):
    cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, uid))
    conn.commit()

def get_balance(uid):
    cursor.execute("SELECT balance FROM users WHERE user_id = ?", (uid,))
    row = cursor.fetchone()
    return row[0] if row else 0

def has_done_task(uid, task):
    cursor.execute("SELECT completed FROM tasks WHERE user_id=? AND task=?", (uid, task))
    row = cursor.fetchone()
    return row[0] == 1 if row else False

def complete_task(uid, task):
    cursor.execute("INSERT OR REPLACE INTO tasks (user_id, task, completed) VALUES (?, ?, 1)", (uid, task))
    add_balance(uid, TASK_REWARD)
    conn.commit()

# ================= MENUS =================
menu = ReplyKeyboardMarkup([
    ["💰 Earn Crypto", "📋 Tasks"],
    ["👥 Refer & Earn", "📊 My Stats"],
    ["💸 Withdraw"],
], resize_keyboard=True)

def task_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["name"], callback_data=f"task_{k}")] for k, t in TASKS.items()
    ])

# ================= KEEP ALIVE =================
keep_alive()  # Starts a small web server for uptime monitor

# ================= HANDLERS =================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    referred_by = context.args[0] if context.args else None
    add_user(uid, referred_by)
    await update.message.reply_text("👋 Welcome! Complete tasks and earn coins.", reply_markup=menu)

async def messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    text = update.message.text.strip()

    # Tasks menu
    if text in ["💰 Earn Crypto", "📋 Tasks"]:
        await update.message.reply_text("Choose a task:", reply_markup=task_keyboard())
        return

    # My Stats
    if text == "📊 My Stats":
        stats = []
        for key, t in TASKS.items():
            status = "✅" if has_done_task(uid, key) else "❌"
            stats.append(f"{t['name']}: {status}")
        await update.message.reply_text(f"💰 Balance: {get_balance(uid)} coins\n\n" + "\n".join(stats))
        return

    # Referral
    if text == "👥 Refer & Earn":
        await update.message.reply_text(f"Invite link: https://t.me/YOUR_BOT_USERNAME?start={ref_code(uid)}")
        return

    # Withdraw
    if text == "💸 Withdraw":
        await update.message.reply_text("Send withdraw info (wallet/address):")
        context.user_data["withdraw_method"] = "pending"
        return

    if context.user_data.get("withdraw_method") == "pending":
        cursor.execute("INSERT INTO withdrawals (user_id, method, info, amount) VALUES (?, ?, ?, ?)",
                       (uid, "Manual", text, get_balance(uid)))
        conn.commit()
        await update.message.reply_text("✅ Withdrawal request submitted.")
        context.user_data.pop("withdraw_method")
        return

    # Secret code submission
    for key, t in TASKS.items():
        if text.upper() == t["secret"]:
            if has_done_task(uid, key):
                await update.message.reply_text("⏳ Task already done. Try next task.")
                return
            complete_task(uid, key)
            await update.message.reply_text(f"🎉 Task completed! +{TASK_REWARD} coins added.")
            return

    await update.message.reply_text("❌ Invalid input or secret code.")

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data.startswith("task_"):
        task = q.data.replace("task_", "")
        t = TASKS[task]
        await q.edit_message_text(f"{t['name']}\nSend secret code to claim reward.")

# ================= RUN =================
async def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, messages))
    app.add_handler(CallbackQueryHandler(callback_handler))
    await asyncio.sleep(2)
    await app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    asyncio.run(main())
