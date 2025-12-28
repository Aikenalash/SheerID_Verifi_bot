import hmac
import hashlib
import json
import time
import requests
import uuid
from typing import Optional, Dict
from config import BINANCE_API_KEY, BINANCE_SECRET_KEY

# Binance Pay API endpoints
BINANCE_PAY_API_URL = "https://bpay.binanceapi.com/binancepay/openapi/v2"

def generate_signature(query_string: str, secret: str) -> str:
    """Generate HMAC SHA256 signature for Binance Pay API"""
    try:
        signature = hmac.new(
            secret.encode('utf-8'),
            query_string.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        return signature
    except Exception as e:
        print(f"[DEBUG] Signature generation error: {e}")
        raise

def create_order(amount: float, merchant_trade_no: str, binance_id: str) -> Optional[Dict]:
    """
    Create a Binance Pay order
    
    Args:
        amount: Amount in USD (minimum 0.5)
        merchant_trade_no: Unique order ID
        binance_id: Payer's Binance ID
    
    Returns:
        Order details or None if failed
    """
    if amount < 0.5:
        return None
    
    timestamp = int(time.time() * 1000)
    
    # Generate unique nonce (must be unique for each request)
    # Using UUID to ensure uniqueness
    nonce = str(uuid.uuid4()).replace('-', '')
    
    # Request body
    body = {
        "env": {
            "terminalType": "WEB"
        },
        "merchantTradeNo": merchant_trade_no,
        "orderAmount": amount,
        "currency": "USDT",
        "goods": {
            "goodsType": "01",
            "goodsCategory": "D000",
            "referenceGoodsId": "deposit",
            "goodsName": f"Deposit {amount} USDT"
        },
        "buyer": {
            "referenceBuyerId": binance_id,
            "buyerName": {
                "firstName": "User",
                "lastName": binance_id
            }
        },
        "returnUrl": "https://t.me/SheerID_Verifi_bot"
    }
    
    # Create query string (must be sorted keys for signature)
    query_string = json.dumps(body, separators=(',', ':'))
    print(f"[DEBUG] Creating order - Body: {query_string}")
    print(f"[DEBUG] API Key: {BINANCE_API_KEY[:10]}...")
    print(f"[DEBUG] Secret Key: {BINANCE_SECRET_KEY[:10]}...")
    print(f"[DEBUG] Timestamp: {timestamp}")
    print(f"[DEBUG] Nonce: {nonce}")
    
    # Generate signature
    try:
        signature = generate_signature(query_string, BINANCE_SECRET_KEY)
        print(f"[DEBUG] Signature generated: {signature[:20]}...")
    except Exception as e:
        print(f"[DEBUG] ❌ Signature generation failed: {e}")
        return None
    
    # Headers
    headers = {
        "Content-Type": "application/json",
        "BinancePay-Timestamp": str(timestamp),
        "BinancePay-Nonce": nonce,
        "BinancePay-Certificate-SN": BINANCE_API_KEY,
        "BinancePay-Signature": signature
    }
    
    print(f"[DEBUG] Request headers: {headers}")
    print(f"[DEBUG] Request URL: {BINANCE_PAY_API_URL}/order")
    
    try:
        response = requests.post(
            f"{BINANCE_PAY_API_URL}/order",
            headers=headers,
            json=body,
            timeout=15
        )
        
        print(f"[DEBUG] Response status: {response.status_code}")
        print(f"[DEBUG] Response text: {response.text[:500]}")
        
        # Parse response
        try:
            result = response.json()
        except:
            result = {}
        
        if response.status_code == 200:
            print(f"[DEBUG] Response JSON: {result}")
            
            if result.get('status') == 'SUCCESS':
                data = result.get('data')
                print(f"[DEBUG] ✅ Order created successfully: {data}")
                return data
            else:
                # Log error for debugging
                error_msg = result.get('errorMessage') or result.get('message', 'Unknown error')
                error_code = result.get('code', 'Unknown code')
                print(f"[DEBUG] ❌ Binance Pay API Error: {error_code} - {error_msg}")
                print(f"[DEBUG] Full response: {result}")
                
                # Check for specific error codes
                if error_code == '400004':
                    print(f"[DEBUG] ⚠️ CRITICAL: IP Whitelist or API Key Issue")
                    print(f"[DEBUG] Error: {error_msg}")
                    print(f"[DEBUG] Solution:")
                    print(f"[DEBUG]   1. Go to Binance Pay Merchant Dashboard")
                    print(f"[DEBUG]   2. Navigate to API Settings")
                    print(f"[DEBUG]   3. Add your server IP to IP Whitelist")
                    print(f"[DEBUG]   4. Verify API Key and Secret Key are correct")
                    print(f"[DEBUG]   5. Check API permissions are enabled")
        else:
            print(f"[DEBUG] ❌ Binance Pay API HTTP Error: {response.status_code}")
            try:
                response_text = response.text
                print(f"[DEBUG] Response text: {response_text}")
                
                # Try to parse error message
                if result:
                    error_code = result.get('code', '')
                    error_msg = result.get('errorMessage') or result.get('message', '')
                    
                    if error_code == '400004':
                        print(f"[DEBUG] ⚠️ CRITICAL: IP Whitelist or API Key Issue")
                        print(f"[DEBUG] Error Code: {error_code}")
                        print(f"[DEBUG] Error Message: {error_msg}")
                        print(f"[DEBUG] ========================================")
                        print(f"[DEBUG] SOLUTION:")
                        print(f"[DEBUG] 1. Login to Binance Pay Merchant Dashboard")
                        print(f"[DEBUG] 2. Go to: Settings > API Management")
                        print(f"[DEBUG] 3. Find 'IP Whitelist' or 'IP Access Restrictions'")
                        print(f"[DEBUG] 4. Add your server IP address")
                        print(f"[DEBUG] 5. Verify API Key and Secret Key are from Merchant Account")
                        print(f"[DEBUG] 6. Check API permissions are enabled")
                        print(f"[DEBUG] ========================================")
            except:
                pass
        return None
    except Exception as e:
        print(f"[DEBUG] ❌ Binance Pay API Exception: {str(e)}")
        import traceback
        traceback.print_exc()
        return None

def query_order(merchant_trade_no: str) -> Optional[Dict]:
    """
    Query order status
    
    Args:
        merchant_trade_no: Order ID
    
    Returns:
        Order status or None if failed
    """
    timestamp = int(time.time() * 1000)
    
    # Generate unique nonce (must be unique for each request)
    nonce = str(uuid.uuid4()).replace('-', '')
    
    body = {
        "merchantTradeNo": merchant_trade_no
    }
    
    query_string = json.dumps(body, separators=(',', ':'))
    print(f"[DEBUG] Querying order - merchant_trade_no: {merchant_trade_no}")
    print(f"[DEBUG] Timestamp: {timestamp}")
    print(f"[DEBUG] Nonce: {nonce}")
    
    try:
        signature = generate_signature(query_string, BINANCE_SECRET_KEY)
    except Exception as e:
        print(f"[DEBUG] ❌ Signature generation failed: {e}")
        return None
    
    headers = {
        "Content-Type": "application/json",
        "BinancePay-Timestamp": str(timestamp),
        "BinancePay-Nonce": nonce,
        "BinancePay-Certificate-SN": BINANCE_API_KEY,
        "BinancePay-Signature": signature
    }
    
    try:
        response = requests.post(
            f"{BINANCE_PAY_API_URL}/order/query",
            headers=headers,
            json=body,
            timeout=15
        )
        
        print(f"[DEBUG] Query response status: {response.status_code}")
        
        if response.status_code == 200:
            result = response.json()
            print(f"[DEBUG] Query response: {result}")
            
            if result.get('status') == 'SUCCESS':
                data = result.get('data')
                print(f"[DEBUG] ✅ Order query successful: {data}")
                return data
            else:
                # Log error for debugging
                error_msg = result.get('message', 'Unknown error')
                error_code = result.get('code', 'Unknown code')
                print(f"[DEBUG] ❌ Binance Pay Query Error: {error_code} - {error_msg}")
                print(f"[DEBUG] Full response: {result}")
        else:
            print(f"[DEBUG] ❌ Binance Pay Query HTTP Error: {response.status_code}")
            try:
                print(f"[DEBUG] Response text: {response.text}")
            except:
                pass
        return None
    except Exception as e:
        print(f"[DEBUG] ❌ Binance Pay Query Exception: {str(e)}")
        import traceback
        traceback.print_exc()
        return None

def verify_payment_from_binance_id(merchant_trade_no: str, expected_binance_id: str) -> bool:
    """
    Verify if payment was received from a specific Binance ID
    
    Args:
        merchant_trade_no: Order ID
        expected_binance_id: Expected Binance ID of payer
    
    Returns:
        True if payment verified from expected Binance ID, False otherwise
    """
    order_data = query_order(merchant_trade_no)
    
    if not order_data:
        return False
    
    # Check if order is paid
    if order_data.get('status') != 'PAID':
        return False
    
    # Check if payment came from expected Binance ID
    # Note: Binance Pay API might return buyer info in different format
    # This is a simplified check - you may need to adjust based on actual API response
    buyer_info = order_data.get('buyer', {})
    actual_binance_id = buyer_info.get('referenceBuyerId') or buyer_info.get('buyerId', '')
    
    return actual_binance_id == expected_binance_id

def query_transactions(receiver_binance_id: str, amount: float, start_time: int = None, end_time: int = None) -> Optional[Dict]:
    """
    Query transactions for manual payment verification
    Note: This may not be available in all Binance Pay API versions
    """
    timestamp = int(time.time() * 1000)
    
    # Try to query recent transactions
    # Note: Binance Pay API might not have direct transaction query endpoint
    # This is a placeholder - actual implementation depends on API availability
    body = {
        "receiverBinanceId": receiver_binance_id,
        "amount": amount,
        "currency": "USDT"
    }
    
    if start_time:
        body["startTime"] = start_time
    if end_time:
        body["endTime"] = end_time
    
    query_string = json.dumps(body)
    signature = generate_signature(query_string, BINANCE_SECRET_KEY)
    
    headers = {
        "Content-Type": "application/json",
        "BinancePay-Timestamp": str(timestamp),
        "BinancePay-Nonce": str(int(time.time())),
        "BinancePay-Certificate-SN": BINANCE_API_KEY,
        "BinancePay-Signature": signature
    }
    
    try:
        # Note: This endpoint might not exist - Binance Pay API may not support transaction queries
        # This is a placeholder for future implementation
        response = requests.post(
            f"{BINANCE_PAY_API_URL}/transfer/query",
            headers=headers,
            json=body,
            timeout=10
        )
        
        if response.status_code == 200:
            result = response.json()
            if result.get('status') == 'SUCCESS':
                return result.get('data')
        return None
    except Exception as e:
        print(f"[DEBUG] Transaction query not available: {e}")
        return None

def verify_webhook_signature(payload: str, signature: str) -> bool:
    """Verify webhook signature from Binance Pay"""
    expected_signature = generate_signature(payload, BINANCE_SECRET_KEY)
    return hmac.compare_digest(expected_signature, signature)

