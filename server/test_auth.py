#!/usr/bin/env python3
"""Test authentication system"""

from auth import authenticate_user, create_access_token, verify_token, get_user_by_empid
from database import get_db_connection

print("=" * 60)
print("AUTHENTICATION SYSTEM TEST")
print("=" * 60)

# Test 1: Admin login
print("\n1. Testing Admin Login...")
admin_user = authenticate_user("admin", "hr2025")
if admin_user:
    print(f"✅ Admin login successful")
    print(f"   Name: {admin_user['name']}")
    print(f"   Email: {admin_user['emailid']}")
    print(f"   Role: {admin_user['role']}")
else:
    print("❌ Admin login failed")

# Test 2: JWT Token Creation
print("\n2. Testing JWT Token Creation...")
if admin_user:
    token = create_access_token(data={"sub": admin_user['empid']})
    print(f"✅ Token created: {token[:50]}...")
    
    # Test 3: Token Verification
    print("\n3. Testing Token Verification...")
    token_data = verify_token(token)
    if token_data:
        print(f"✅ Token verified successfully")
        print(f"   Empid from token: {token_data['empid']}")
    else:
        print("❌ Token verification failed")

# Test 4: Check database
print("\n4. Checking HR Login Table...")
conn = get_db_connection()
cursor = conn.cursor()
users = cursor.execute('SELECT * FROM hr_login').fetchall()
print(f"✅ Found {len(users)} user(s) in hr_login table")
for user in users:
    print(f"   - {user['name']} ({user['emailid']}) - Role: {user['role']}")
conn.close()

print("\n" + "=" * 60)
print("TEST COMPLETE")
print("=" * 60)
