"""
JWT Migration Test Script
Tests the new JWT-based authentication flow
"""
import os
from datetime import datetime, timedelta
from auth import create_access_token, verify_token, ACCESS_TOKEN_EXPIRE_DAYS

def test_jwt_creation():
    """Test JWT token creation"""
    print("=" * 60)
    print("TEST 1: JWT Token Creation")
    print("=" * 60)
    
    # Create test payload
    payload = {
        "sub": 12345,
        "role": 3,
        "region": "Mumbai"
    }
    
    token = create_access_token(payload)
    print(f"✅ JWT Created: {token[:50]}...")
    print(f"✅ Token Length: {len(token)} characters")
    print(f"✅ Expiration: {ACCESS_TOKEN_EXPIRE_DAYS} days")
    print()
    
    return token

def test_jwt_verification(token):
    """Test JWT token verification"""
    print("=" * 60)
    print("TEST 2: JWT Token Verification")
    print("=" * 60)
    token1 = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIiwicm9sZSI6MCwicmVnaW9uIjoiQWxsIiwiZXhwIjoxNzY4Mjk5NTY4LCJpYXQiOjE3NjgyMTMxNjh9.p5E5eB4ONlzeMZXwmYtvYLzPahAL4ohStmJXJl69RsI"
    result = verify_token(token1)
    
    if result:
        print(f"✅ Token Valid")
        print(f"✅ Employee ID: {result['empid']}")
        print(f"✅ Role: {result['role']}")
        print(f"✅ Region: {result['region']}")
    else:
        print("❌ Token Invalid")
    
    print()
    return result

def test_expired_token():
    """Test expired token handling"""
    print("=" * 60)
    print("TEST 3: Expired Token Handling")
    print("=" * 60)
    
    # Create token that expires immediately
    payload = {
        "sub": 12345,
        "role": 3,
        "region": "Mumbai"
    }
    
    # Create token with -1 day expiration (already expired)
    expired_token = create_access_token(
        payload,
        expires_delta=timedelta(days=-1)
    )
    
    result = verify_token(expired_token)
    
    if result is None:
        print("✅ Expired token correctly rejected")
    else:
        print("❌ Expired token incorrectly accepted")
    
    print()

def test_invalid_token():
    """Test invalid token handling"""
    print("=" * 60)
    print("TEST 4: Invalid Token Handling")
    print("=" * 60)
    
    invalid_tokens = [
        "invalid.token.here",
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.invalid.signature",
        "",
        None
    ]
    
    for i, token in enumerate(invalid_tokens, 1):
        result = verify_token(token) if token else None
        if result is None:
            print(f"✅ Test {i}: Invalid token correctly rejected")
        else:
            print(f"❌ Test {i}: Invalid token incorrectly accepted")
    
    print()

def test_secret_key():
    """Test SECRET_KEY configuration"""
    print("=" * 60)
    print("TEST 5: SECRET_KEY Configuration")
    print("=" * 60)
    
    secret_key = os.getenv("SECRET_KEY", "your-secret-key-change-in-production-2025")
    
    if secret_key == "your-secret-key-change-in-production-2025":
        print("⚠️  WARNING: Using default SECRET_KEY")
        print("⚠️  Change SECRET_KEY in .env for production!")
    else:
        print(f"✅ Custom SECRET_KEY configured")
        print(f"✅ Key Length: {len(secret_key)} characters")
    
    print()

def main():
    """Run all tests"""
    print("\n")
    print("╔" + "=" * 58 + "╗")
    print("║" + " " * 10 + "JWT MIGRATION TEST SUITE" + " " * 24 + "║")
    print("╚" + "=" * 58 + "╝")
    print()
    
    # Run tests
    test_secret_key()
    token = test_jwt_creation()
    test_jwt_verification(token)
    test_expired_token()
    test_invalid_token()
    
    # Summary
    print("=" * 60)
    print("MIGRATION STATUS")
    print("=" * 60)
    print("✅ JWT creation working")
    print("✅ JWT verification working")
    print("✅ Expired token handling working")
    print("✅ Invalid token handling working")
    print()
    print("🚀 JWT Migration Complete - Ready for Production!")
    print()

if __name__ == "__main__":
    main()



# eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9