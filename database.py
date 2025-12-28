import sqlite3
import json
import time
from datetime import datetime
from typing import Optional, List, Dict, Tuple

class Database:
    def __init__(self, db_file: str):
        self.db_file = db_file
        self.init_database()
    
    def get_connection(self):
        """Get database connection with timeout and WAL mode"""
        conn = sqlite3.connect(self.db_file, timeout=10.0)
        # Enable WAL mode for better concurrency
        conn.execute('PRAGMA journal_mode=WAL')
        return conn
    
    def init_database(self):
        """Initialize database tables"""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        # Users table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                balance REAL DEFAULT 0,
                referred_by INTEGER,
                referral_count INTEGER DEFAULT 0,
                created_at TEXT,
                free_credit_given INTEGER DEFAULT 0,
                banned INTEGER DEFAULT 0,
                FOREIGN KEY (referred_by) REFERENCES users(user_id)
            )
        ''')
        
        # Add banned column if it doesn't exist (for existing databases)
        try:
            cursor.execute('ALTER TABLE users ADD COLUMN banned INTEGER DEFAULT 0')
        except sqlite3.OperationalError:
            pass  # Column already exists
        
        # Add last_activity column if it doesn't exist (for daily reward tracking)
        try:
            cursor.execute('ALTER TABLE users ADD COLUMN last_activity TEXT')
        except sqlite3.OperationalError:
            pass  # Column already exists
        
        # Deposits table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS deposits (
                deposit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                amount_usd REAL,
                credits_expected INTEGER,
                binance_id TEXT,
                proof TEXT,
                merchant_trade_no TEXT,
                order_id TEXT,
                status TEXT DEFAULT 'PENDING',
                payment_verified INTEGER DEFAULT 0,
                expires_at TEXT,
                approved_by INTEGER,
                created_at TEXT,
                updated_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        ''')
        
        # Add expires_at column if it doesn't exist
        try:
            cursor.execute('ALTER TABLE deposits ADD COLUMN expires_at TEXT')
        except sqlite3.OperationalError:
            pass
        
        # Add new columns if they don't exist
        try:
            cursor.execute('ALTER TABLE deposits ADD COLUMN order_id TEXT')
        except sqlite3.OperationalError:
            pass
        try:
            cursor.execute('ALTER TABLE deposits ADD COLUMN payment_verified INTEGER DEFAULT 0')
        except sqlite3.OperationalError:
            pass
        
        # Verify tickets table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS verify_tickets (
                ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                plan_id TEXT,
                verify_link TEXT,
                binance_id TEXT,
                status TEXT DEFAULT 'PENDING',
                created_at TEXT,
                handled_by INTEGER,
                updated_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        ''')
        
        # Referral bonus ledger
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS referral_bonuses (
                bonus_id INTEGER PRIMARY KEY AUTOINCREMENT,
                from_user INTEGER,
                to_user INTEGER,
                bonus_credits REAL,
                deposit_id INTEGER,
                created_at TEXT,
                FOREIGN KEY (from_user) REFERENCES users(user_id),
                FOREIGN KEY (to_user) REFERENCES users(user_id),
                FOREIGN KEY (deposit_id) REFERENCES deposits(deposit_id)
            )
        ''')
        
        # Credit transactions log
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS credit_transactions (
                transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                amount REAL,
                transaction_type TEXT,
                description TEXT,
                created_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        ''')
        
        # Plans table (managed by admin)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS plans (
                plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                created_at TEXT,
                updated_at TEXT
            )
        ''')
        
        # Announcements table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS announcements (
                announcement_id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER,
                message_text TEXT,
                photo_file_id TEXT,
                total_users INTEGER,
                sent_count INTEGER DEFAULT 0,
                failed_count INTEGER DEFAULT 0,
                created_at TEXT,
                status TEXT DEFAULT 'PENDING'
            )
        ''')
        
        # Announcement recipients table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS announcement_recipients (
                recipient_id INTEGER PRIMARY KEY AUTOINCREMENT,
                announcement_id INTEGER,
                user_id INTEGER,
                status TEXT DEFAULT 'PENDING',
                sent_at TEXT,
                error_message TEXT,
                FOREIGN KEY (announcement_id) REFERENCES announcements(announcement_id),
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        ''')
        
        # Insert default plans if table is empty
        cursor.execute('SELECT COUNT(*) FROM plans')
        if cursor.fetchone()[0] == 0:
            from config import PLANS
            now = datetime.now().isoformat()
            for plan_id, plan_info in PLANS.items():
                cursor.execute('''
                    INSERT INTO plans (name, description, created_at, updated_at)
                    VALUES (?, ?, ?, ?)
                ''', (plan_info['name'], plan_info['description'], now, now))
        
        conn.commit()
        conn.close()
    
    # User operations
    def get_user(self, user_id: int) -> Optional[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return {
                'user_id': row[0],
                'username': row[1],
                'balance': row[2],
                'referred_by': row[3],
                'referral_count': row[4],
                'created_at': row[5],
                'free_credit_given': bool(row[6]),
                'banned': bool(row[7] if len(row) > 7 else 0),
                'last_activity': row[8] if len(row) > 8 else None
            }
        return None
    
    def create_user(self, user_id: int, username: str, referred_by: Optional[int] = None) -> bool:
        """Create new user and give welcome credits if first time"""
        max_retries = 5
        for attempt in range(max_retries):
            try:
                conn = self.get_connection()
                cursor = conn.cursor()
                
                # Check if user exists
                cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
                if cursor.fetchone():
                    conn.close()
                    return False
                
                # Create user
                now = datetime.now().isoformat()
                cursor.execute('''
                    INSERT INTO users (user_id, username, balance, referred_by, created_at, free_credit_given)
                    VALUES (?, ?, 0, ?, ?, 0)
                ''', (user_id, username, referred_by, now))
                
                conn.commit()
                conn.close()
                
                # Give welcome credits (separate transaction to avoid lock)
                from config import FREE_WELCOME_CREDITS
                self.add_credits(user_id, FREE_WELCOME_CREDITS, 'WELCOME_BONUS', 'Welcome bonus credits')
                
                # Handle referral bonus (separate transaction)
                if referred_by:
                    self.handle_referral_join(referred_by, user_id)
                
                return True
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep(0.1 * (attempt + 1))  # Exponential backoff
                    continue
                else:
                    if 'conn' in locals():
                        conn.close()
                    raise
    
    def handle_referral_join(self, referrer_id: int, new_user_id: int):
        """Give referral bonus when new user joins"""
        from config import REFERRAL_JOIN_BONUS
        
        # Add credit to referrer
        self.add_credits(referrer_id, REFERRAL_JOIN_BONUS, 'REFERRAL_JOIN', f'Referral bonus for user {new_user_id}')
        
        # Update referral count
        max_retries = 5
        for attempt in range(max_retries):
            try:
                conn = self.get_connection()
                cursor = conn.cursor()
                cursor.execute('UPDATE users SET referral_count = referral_count + 1 WHERE user_id = ?', (referrer_id,))
                conn.commit()
                conn.close()
                return
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep(0.1 * (attempt + 1))
                    continue
                else:
                    if 'conn' in locals():
                        conn.close()
                    raise
    
    def add_credits(self, user_id: int, amount: float, transaction_type: str, description: str):
        """Add credits to user balance"""
        max_retries = 5
        for attempt in range(max_retries):
            try:
                conn = self.get_connection()
                cursor = conn.cursor()
                cursor.execute('UPDATE users SET balance = balance + ? WHERE user_id = ?', (amount, user_id))
                
                # Log transaction
                now = datetime.now().isoformat()
                cursor.execute('''
                    INSERT INTO credit_transactions (user_id, amount, transaction_type, description, created_at)
                    VALUES (?, ?, ?, ?, ?)
                ''', (user_id, amount, transaction_type, description, now))
                
                conn.commit()
                conn.close()
                return
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep(0.1 * (attempt + 1))  # Exponential backoff
                    continue
                else:
                    conn.close()
                    raise
    
    def deduct_credits(self, user_id: int, amount: float, transaction_type: str, description: str) -> bool:
        """Deduct credits from user balance (returns True if successful)"""
        max_retries = 5
        for attempt in range(max_retries):
            try:
                conn = self.get_connection()
                cursor = conn.cursor()
                
                # Check balance
                cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
                row = cursor.fetchone()
                if not row or row[0] < amount:
                    conn.close()
                    return False
                
                # Deduct credits
                cursor.execute('UPDATE users SET balance = balance - ? WHERE user_id = ?', (amount, user_id))
                
                # Log transaction
                now = datetime.now().isoformat()
                cursor.execute('''
                    INSERT INTO credit_transactions (user_id, amount, transaction_type, description, created_at)
                    VALUES (?, ?, ?, ?, ?)
                ''', (user_id, -amount, transaction_type, description, now))
                
                conn.commit()
                conn.close()
                return True
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep(0.1 * (attempt + 1))  # Exponential backoff
                    continue
                else:
                    if 'conn' in locals():
                        conn.close()
                    return False
    
    def update_last_activity(self, user_id: int):
        """Update user's last activity timestamp"""
        max_retries = 5
        for attempt in range(max_retries):
            try:
                conn = self.get_connection()
                cursor = conn.cursor()
                now = datetime.now().isoformat()
                cursor.execute('UPDATE users SET last_activity = ? WHERE user_id = ?', (now, user_id))
                conn.commit()
                conn.close()
                return
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep(0.1 * (attempt + 1))
                    continue
                else:
                    if 'conn' in locals():
                        conn.close()
                    return
    
    def check_daily_reward(self, user_id: int) -> Tuple[bool, int, str]:
        """
        Check if user is eligible for daily reward (24 hours since last activity)
        Returns: (is_eligible, days_missed, message)
        """
        user = self.get_user(user_id)
        if not user:
            return (False, 0, "")
        
        last_activity = user.get('last_activity')
        now = datetime.now()
        
        # If no last activity, set it to now and return no reward
        if not last_activity:
            self.update_last_activity(user_id)
            return (False, 0, "")
        
        try:
            last_activity_dt = datetime.fromisoformat(last_activity)
            time_diff = now - last_activity_dt
            hours_diff = time_diff.total_seconds() / 3600
            
            # Need at least 24 hours to get reward
            if hours_diff >= 24:
                days_missed = int(hours_diff / 24)
                # Give 1 credit per day (max 30 days to prevent abuse)
                reward_days = min(days_missed, 30)
                reward_amount = reward_days * 1  # 1 credit per day
                
                # Update last activity and give reward
                self.update_last_activity(user_id)
                self.add_credits(user_id, reward_amount, 'DAILY_REWARD', f'Daily login reward for {reward_days} day(s)')
                
                if reward_days == 1:
                    message = f"🎉 Welcome back! You received **1 credit** for returning after 24 hours!"
                else:
                    message = f"🎉 Welcome back! You received **{reward_amount} credits** for returning after {reward_days} days!"
                
                return (True, reward_days, message)
            else:
                # Update activity but no reward yet
                self.update_last_activity(user_id)
                return (False, 0, "")
        except Exception as e:
            print(f"[DEBUG] Error checking daily reward: {e}")
            # Update activity anyway
            self.update_last_activity(user_id)
            return (False, 0, "")
    
    # Deposit operations
    def create_deposit(self, user_id: int, amount_usd: float, credits_expected: int, binance_id: str, proof: str = "", merchant_trade_no: str = "", order_id: str = "", expires_at: str = "") -> int:
        """Create deposit request, returns deposit_id"""
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        
        cursor.execute('''
            INSERT INTO deposits (user_id, amount_usd, credits_expected, binance_id, proof, merchant_trade_no, order_id, status, expires_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?)
        ''', (user_id, amount_usd, credits_expected, binance_id, proof, merchant_trade_no, order_id, expires_at, now, now))
        
        deposit_id = cursor.lastrowid
        conn.commit()
        conn.close()
        if deposit_id is None:
            raise ValueError("Failed to create deposit")
        return deposit_id
    
    def get_deposit_by_order_id(self, order_id: str) -> Optional[Dict]:
        """Get deposit by order ID"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM deposits WHERE order_id = ?', (order_id,))
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return {
                'deposit_id': row[0],
                'user_id': row[1],
                'amount_usd': row[2],
                'credits_expected': row[3],
                'binance_id': row[4],
                'proof': row[5],
                'merchant_trade_no': row[6],
                'order_id': row[7] if len(row) > 7 else '',
                'status': row[8] if len(row) > 8 else 'PENDING',
                'payment_verified': bool(row[9] if len(row) > 9 else 0),
                'approved_by': row[10] if len(row) > 10 else None,
                'created_at': row[11] if len(row) > 11 else '',
                'updated_at': row[12] if len(row) > 12 else ''
            }
        return None
    
    def mark_payment_verified(self, deposit_id: int):
        """Mark payment as verified"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('UPDATE deposits SET payment_verified = 1 WHERE deposit_id = ?', (deposit_id,))
        conn.commit()
        conn.close()
    
    def get_deposit(self, deposit_id: int) -> Optional[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM deposits WHERE deposit_id = ?', (deposit_id,))
        row = cursor.fetchone()
        conn.close()
        
        if row:
            # Handle different column counts based on schema
            # Schema: deposit_id, user_id, amount_usd, credits_expected, binance_id, proof, merchant_trade_no, order_id, status, payment_verified, expires_at, approved_by, created_at, updated_at
            row_len = len(row)
            print(f"[DEBUG] get_deposit: deposit_id={deposit_id}, row_length={row_len}, row={row}")
            
            deposit_dict = {
                'deposit_id': row[0],
                'user_id': row[1],
                'amount_usd': row[2],
                'credits_expected': row[3],
                'binance_id': row[4] if row_len > 4 else '',
                'proof': row[5] if row_len > 5 else '',
                'merchant_trade_no': row[6] if row_len > 6 else '',
                'order_id': row[7] if row_len > 7 else '',
                'status': row[8] if row_len > 8 else 'PENDING',
                'payment_verified': bool(row[9] if row_len > 9 else 0),
                'expires_at': row[10] if row_len > 10 else '',
                'approved_by': row[11] if row_len > 11 else None,
                'created_at': row[12] if row_len > 12 else '',
                'updated_at': row[13] if row_len > 13 else ''
            }
            
            # Ensure status is not None
            if deposit_dict['status'] is None or deposit_dict['status'] == '':
                deposit_dict['status'] = 'PENDING'
            
            print(f"[DEBUG] get_deposit result: status={deposit_dict['status']}")
            return deposit_dict
        return None
    
    def get_deposit_by_trade_no(self, merchant_trade_no: str) -> Optional[Dict]:
        """Get deposit by merchant trade number"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM deposits WHERE merchant_trade_no = ?', (merchant_trade_no,))
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return {
                'deposit_id': row[0],
                'user_id': row[1],
                'amount_usd': row[2],
                'credits_expected': row[3],
                'binance_id': row[4],
                'proof': row[5],
                'merchant_trade_no': row[6],
                'status': row[7],
                'approved_by': row[8],
                'created_at': row[9],
                'updated_at': row[10]
            }
        return None
    
    def update_deposit_status(self, deposit_id: int, status: str):
        """Update deposit status"""
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        cursor.execute('''
            UPDATE deposits SET status = ?, updated_at = ? WHERE deposit_id = ?
        ''', (status, now, deposit_id))
        conn.commit()
        conn.close()
    
    def approve_deposit(self, deposit_id: int, admin_id: int) -> bool:
        """Approve deposit and add credits, handle referral bonus"""
        max_retries = 5
        for attempt in range(max_retries):
            try:
                conn = self.get_connection()
                cursor = conn.cursor()
                
                deposit = self.get_deposit(deposit_id)
                if not deposit:
                    print(f"[DEBUG] approve_deposit: Deposit {deposit_id} not found")
                    conn.close()
                    return False
                
                if deposit['status'] != 'PENDING':
                    print(f"[DEBUG] approve_deposit: Deposit {deposit_id} status is {deposit['status']}, not PENDING")
                    conn.close()
                    return False
                
                user_id = deposit['user_id']
                credits = deposit['credits_expected']
                
                print(f"[DEBUG] approve_deposit: Adding {credits} credits to user {user_id}")
                
                # Add credits to user
                self.add_credits(user_id, credits, 'DEPOSIT', f'Deposit approved: ${deposit["amount_usd"]}')
                
                # Handle referral bonus
                cursor.execute('SELECT referred_by FROM users WHERE user_id = ?', (user_id,))
                row = cursor.fetchone()
                if row and row[0]:
                    referrer_id = row[0]
                    from config import REFERRAL_DEPOSIT_BONUS_PERCENT
                    bonus_credits = credits * REFERRAL_DEPOSIT_BONUS_PERCENT
                    
                    print(f"[DEBUG] approve_deposit: Adding referral bonus {bonus_credits} to referrer {referrer_id}")
                    self.add_credits(referrer_id, bonus_credits, 'REFERRAL_DEPOSIT_BONUS', 
                                   f'Referral deposit bonus from user {user_id}')
                    
                    # Log referral bonus
                    now = datetime.now().isoformat()
                    cursor.execute('''
                        INSERT INTO referral_bonuses (from_user, to_user, bonus_credits, deposit_id, created_at)
                        VALUES (?, ?, ?, ?, ?)
                    ''', (user_id, referrer_id, bonus_credits, deposit_id, now))
                
                # Update deposit status
                now = datetime.now().isoformat()
                cursor.execute('''
                    UPDATE deposits SET status = 'APPROVED', approved_by = ?, updated_at = ?
                    WHERE deposit_id = ?
                ''', (admin_id, now, deposit_id))
                
                conn.commit()
                conn.close()
                print(f"[DEBUG] approve_deposit: Successfully approved deposit {deposit_id}")
                return True
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep(0.1 * (attempt + 1))
                    if 'conn' in locals():
                        conn.close()
                    continue
                else:
                    print(f"[DEBUG] approve_deposit ERROR: {e}")
                    import traceback
                    traceback.print_exc()
                    if 'conn' in locals():
                        conn.close()
                    return False
            except Exception as e:
                print(f"[DEBUG] approve_deposit ERROR: {e}")
                import traceback
                traceback.print_exc()
                if 'conn' in locals():
                    conn.close()
                return False
    
    def reject_deposit(self, deposit_id: int, admin_id: int):
        """Reject deposit"""
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        
        cursor.execute('''
            UPDATE deposits SET status = 'REJECTED', approved_by = ?, updated_at = ?
            WHERE deposit_id = ?
        ''', (admin_id, now, deposit_id))
        
        conn.commit()
        conn.close()
    
    def get_pending_deposits(self) -> List[Dict]:
        """Get all pending deposits"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM deposits WHERE status = ? ORDER BY created_at DESC', ('PENDING',))
        rows = cursor.fetchall()
        conn.close()
        
        deposits = []
        for row in rows:
            deposits.append({
                'deposit_id': row[0],
                'user_id': row[1],
                'amount_usd': row[2],
                'credits_expected': row[3],
                'binance_id': row[4],
                'proof': row[5] if len(row) > 5 else '',
                'merchant_trade_no': row[6] if len(row) > 6 else '',
                'order_id': row[7] if len(row) > 7 else '',
                'status': row[8] if len(row) > 8 else 'PENDING',
                'payment_verified': bool(row[9] if len(row) > 9 else 0),
                'expires_at': row[10] if len(row) > 10 else '',
                'approved_by': row[11] if len(row) > 11 else None,
                'created_at': row[12] if len(row) > 12 else '',
                'updated_at': row[13] if len(row) > 13 else ''
            })
        return deposits
    
    # Verify ticket operations
    def create_verify_ticket(self, user_id: int, plan_id: str, verify_link: str, binance_id: str) -> int:
        """Create verify ticket, returns ticket_id"""
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        
        cursor.execute('''
            INSERT INTO verify_tickets (user_id, plan_id, verify_link, binance_id, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?, ?)
        ''', (user_id, plan_id, verify_link, binance_id, now, now))
        
        ticket_id = cursor.lastrowid
        conn.commit()
        conn.close()
        if ticket_id is None:
            raise ValueError("Failed to create verify ticket")
        return ticket_id
    
    def get_verify_ticket(self, ticket_id: int) -> Optional[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM verify_tickets WHERE ticket_id = ?', (ticket_id,))
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return {
                'ticket_id': row[0],
                'user_id': row[1],
                'plan_id': row[2],
                'verify_link': row[3],
                'binance_id': row[4],
                'status': row[5],
                'created_at': row[6],
                'handled_by': row[7],
                'updated_at': row[8]
            }
        return None
    
    def complete_verify_ticket(self, ticket_id: int, admin_id: int, status: str):
        """Complete verify ticket (status: COMPLETE or FAIL)"""
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        
        cursor.execute('''
            UPDATE verify_tickets SET status = ?, handled_by = ?, updated_at = ?
            WHERE ticket_id = ?
        ''', (status, admin_id, now, ticket_id))
        
        conn.commit()
        conn.close()
    
    def get_pending_verify_tickets(self) -> List[Dict]:
        """Get all pending verify tickets"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM verify_tickets WHERE status = ? ORDER BY created_at DESC', ('PENDING',))
        rows = cursor.fetchall()
        conn.close()
        
        tickets = []
        for row in rows:
            tickets.append({
                'ticket_id': row[0],
                'user_id': row[1],
                'plan_id': row[2],
                'verify_link': row[3],
                'binance_id': row[4],
                'status': row[5],
                'created_at': row[6],
                'handled_by': row[7],
                'updated_at': row[8]
            })
        return tickets
    
    # Admin functions
    def ban_user(self, user_id: int):
        """Ban a user"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET banned = 1 WHERE user_id = ?', (user_id,))
        conn.commit()
        conn.close()
    
    def unban_user(self, user_id: int):
        """Unban a user"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET banned = 0 WHERE user_id = ?', (user_id,))
        conn.commit()
        conn.close()
    
    def admin_add_credits(self, user_id: int, amount: float, admin_id: int):
        """Admin add credits to user"""
        self.add_credits(user_id, amount, 'ADMIN_ADD', f'Admin {admin_id} added credits')
    
    def admin_remove_credits(self, user_id: int, amount: float, admin_id: int) -> bool:
        """Admin remove credits from user"""
        return self.deduct_credits(user_id, amount, 'ADMIN_REMOVE', f'Admin {admin_id} removed credits')
    
    # Plan management
    def get_all_plans(self) -> List[Dict]:
        """Get all plans"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM plans ORDER BY plan_id')
        rows = cursor.fetchall()
        conn.close()
        
        plans = []
        for row in rows:
            plans.append({
                'plan_id': row[0],
                'name': row[1],
                'description': row[2],
                'created_at': row[3],
                'updated_at': row[4]
            })
        return plans
    
    def add_plan(self, name: str, description: str) -> int:
        """Add a new plan"""
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        cursor.execute('''
            INSERT INTO plans (name, description, created_at, updated_at)
            VALUES (?, ?, ?, ?)
        ''', (name, description, now, now))
        plan_id = cursor.lastrowid
        conn.commit()
        conn.close()
        if plan_id is None:
            raise ValueError("Failed to create plan")
        return plan_id
    
    def update_plan(self, plan_id: int, name: str, description: str):
        """Update a plan"""
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        cursor.execute('''
            UPDATE plans SET name = ?, description = ?, updated_at = ?
            WHERE plan_id = ?
        ''', (name, description, now, plan_id))
        conn.commit()
        conn.close()
    
    def delete_plan(self, plan_id: int):
        """Delete a plan"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM plans WHERE plan_id = ?', (plan_id,))
        conn.commit()
        conn.close()
    
    def get_all_users(self, limit: int = 100) -> List[Dict]:
        """Get all users"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users ORDER BY created_at DESC LIMIT ?', (limit,))
        rows = cursor.fetchall()
        conn.close()
        
        users = []
        for row in rows:
            users.append({
                'user_id': row[0],
                'username': row[1],
                'balance': row[2],
                'referred_by': row[3],
                'referral_count': row[4],
                'created_at': row[5],
                'free_credit_given': bool(row[6]),
                'banned': bool(row[7] if len(row) > 7 else 0)
            })
        return users
    
    # Announcement operations
    def create_announcement(self, admin_id: int, message_text: str, photo_file_id: str = None, total_users: int = 0) -> int:
        """Create announcement record"""
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        
        cursor.execute('''
            INSERT INTO announcements (admin_id, message_text, photo_file_id, total_users, created_at, status)
            VALUES (?, ?, ?, ?, ?, 'SENDING')
        ''', (admin_id, message_text, photo_file_id, total_users, now))
        
        announcement_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return announcement_id
    
    def record_announcement_recipient(self, announcement_id: int, user_id: int, status: str, error_message: str = None):
        """Record announcement recipient status"""
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        
        cursor.execute('''
            INSERT INTO announcement_recipients (announcement_id, user_id, status, sent_at, error_message)
            VALUES (?, ?, ?, ?, ?)
        ''', (announcement_id, user_id, status, now if status == 'SENT' else None, error_message))
        
        conn.commit()
        conn.close()
    
    def update_announcement_status(self, announcement_id: int, sent_count: int, failed_count: int):
        """Update announcement status"""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE announcements 
            SET sent_count = ?, failed_count = ?, status = 'COMPLETED'
            WHERE announcement_id = ?
        ''', (sent_count, failed_count, announcement_id))
        
        conn.commit()
        conn.close()

