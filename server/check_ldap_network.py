#!/usr/bin/env python3
"""
LDAP Network Connectivity Diagnostic Tool
"""

import socket
import sys

print("=" * 70)
print("LDAP NETWORK CONNECTIVITY DIAGNOSTIC")
print("=" * 70)

ldap_servers = [
    ("ab.matrimonycorp.com", 389, "Primary LDAP Server"),
    ("ab.matrimony.com", 389, "Fallback LDAP Server"),
]

print("\n1. DNS Resolution Test")
print("-" * 70)
for server, port, description in ldap_servers:
    try:
        ip = socket.gethostbyname(server)
        print(f"✅ {description}")
        print(f"   Hostname: {server}")
        print(f"   IP Address: {ip}")
    except socket.gaierror as e:
        print(f"❌ {description}")
        print(f"   Hostname: {server}")
        print(f"   Error: DNS resolution failed - {e}")
    print()

print("\n2. Port Connectivity Test")
print("-" * 70)
for server, port, description in ldap_servers:
    print(f"Testing {description} ({server}:{port})...")
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(5)
        result = sock.connect_ex((server, port))
        sock.close()
        
        if result == 0:
            print(f"✅ Port {port} is OPEN and accessible")
            print(f"   Status: LDAP authentication should work")
        else:
            print(f"❌ Port {port} is CLOSED or filtered")
            print(f"   Status: LDAP authentication will fail")
            print(f"   Error code: {result}")
    except socket.timeout:
        print(f"❌ Connection TIMEOUT")
        print(f"   Status: Server not reachable or port blocked")
    except Exception as e:
        print(f"❌ Connection ERROR: {e}")
    print()

print("\n3. Your Network Information")
print("-" * 70)
try:
    hostname = socket.gethostname()
    local_ip = socket.gethostbyname(hostname)
    print(f"Your Hostname: {hostname}")
    print(f"Your Local IP: {local_ip}")
    
    # Check if on corporate network (10.x.x.x range)
    if local_ip.startswith('10.'):
        print("✅ You appear to be on a corporate network (10.x.x.x)")
        print("   However, LDAP port may still be blocked by firewall")
    else:
        print("⚠️  You may not be on the corporate network")
        print("   LDAP server might require VPN connection")
except Exception as e:
    print(f"Could not determine network info: {e}")

print("\n4. Recommendations")
print("-" * 70)
print("If LDAP is not working:")
print("")
print("Option A: Use Admin Account (No LDAP Required)")
print("   Username: admin")
print("   Password: hr2025")
print("   ✅ Works immediately without network requirements")
print("")
print("Option B: Connect to Corporate Network")
print("   1. Connect to corporate VPN")
print("   2. Verify you can access ab.matrimonycorp.com")
print("   3. Run this diagnostic again")
print("   4. Try LDAP login")
print("")
print("Option C: Contact IT Support")
print("   Request: Access to LDAP server ab.matrimonycorp.com:389")
print("   From IP: " + local_ip)
print("   Purpose: HR application authentication")

print("\n5. Current Status")
print("-" * 70)

# Try to connect to LDAP
can_connect = False
for server, port, description in ldap_servers:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2)
        result = sock.connect_ex((server, port))
        sock.close()
        if result == 0:
            can_connect = True
            break
    except:
        pass

if can_connect:
    print("✅ LDAP SERVER IS ACCESSIBLE")
    print("   You can use LDAP authentication")
    print("   Login with your LDAP credentials")
else:
    print("❌ LDAP SERVER IS NOT ACCESSIBLE")
    print("   Use admin account: admin / hr2025")
    print("   Or connect to VPN and try again")

print("\n" + "=" * 70)
print("DIAGNOSTIC COMPLETE")
print("=" * 70)
