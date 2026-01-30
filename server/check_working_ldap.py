"""
Run this in your WORKING project to diagnose what's different
Copy this file to your working project and run it there
"""
import socket
import sys

print("="*70)
print("LDAP CONNECTIVITY CHECK - Run in WORKING project")
print("="*70)

# Test 1: Check which LDAP servers are reachable
servers = [
    "ab.matrimonycorp.com",
    "ab.matrimony.com",
    "115.112.200.25"
]

print("\n1. Testing LDAP Server Connectivity:")
print("-"*70)
for server in servers:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(3)
        result = sock.connect_ex((server, 389))
        sock.close()
        
        if result == 0:
            print(f"✅ {server}:389 - REACHABLE")
        else:
            print(f"❌ {server}:389 - NOT REACHABLE (error: {result})")
    except Exception as e:
        print(f"❌ {server}:389 - ERROR: {e}")

# Test 2: Try actual LDAP connection
print("\n2. Testing LDAP3 Library Connection:")
print("-"*70)
try:
    from ldap3 import Server, Connection, ALL
    
    for server in servers:
        try:
            print(f"\nTrying {server}...")
            ldap_server = Server(server, get_info=ALL, connect_timeout=3)
            conn = Connection(ldap_server, auto_bind=True, receive_timeout=5)
            print(f"✅ {server} - LDAP3 connection SUCCESS")
            print(f"   Server info: {ldap_server.info.naming_contexts if ldap_server.info else 'N/A'}")
            conn.unbind()
            break
        except Exception as e:
            print(f"❌ {server} - LDAP3 connection FAILED: {e}")
except ImportError:
    print("❌ ldap3 library not installed")

# Test 3: Check network interfaces
print("\n3. Network Interface Check:")
print("-"*70)
import subprocess
try:
    result = subprocess.run(['ipconfig'], capture_output=True, text=True)
    lines = result.stdout.split('\n')
    
    print("Active network adapters:")
    for i, line in enumerate(lines):
        if 'adapter' in line.lower():
            print(f"\n{line.strip()}")
            # Print next few lines for this adapter
            for j in range(i+1, min(i+10, len(lines))):
                if lines[j].strip() and 'adapter' not in lines[j].lower():
                    print(f"  {lines[j].strip()}")
                elif 'adapter' in lines[j].lower():
                    break
except Exception as e:
    print(f"Error: {e}")

# Test 4: Check Python and library versions
print("\n4. Environment Info:")
print("-"*70)
print(f"Python version: {sys.version}")
try:
    import ldap3
    print(f"ldap3 version: {ldap3.__version__}")
except:
    print("ldap3: Not installed")

# Test 5: DNS resolution
print("\n5. DNS Resolution:")
print("-"*70)
for server in servers:
    try:
        ip = socket.gethostbyname(server)
        print(f"✅ {server} -> {ip}")
    except Exception as e:
        print(f"❌ {server} -> DNS failed: {e}")

print("\n" + "="*70)
print("DIAGNOSTIC COMPLETE")
print("="*70)
print("\n📋 COPY THIS OUTPUT and compare with the non-working project")
print("   Look for differences in:")
print("   - Which servers are reachable")
print("   - Network adapter names (VPN adapters)")
print("   - IP addresses resolved")
print("="*70)
