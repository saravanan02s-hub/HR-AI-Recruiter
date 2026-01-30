"""
Comprehensive LDAP Network Diagnostics
"""
import socket
import subprocess
import platform

def test_dns_resolution(hostname):
    """Test if hostname resolves to IP"""
    print(f"\n{'='*70}")
    print(f"DNS Resolution Test: {hostname}")
    print('='*70)
    try:
        ip = socket.gethostbyname(hostname)
        print(f"✅ Resolved to: {ip}")
        return ip
    except socket.gaierror as e:
        print(f"❌ DNS resolution failed: {e}")
        return None

def test_ping(hostname):
    """Test if host responds to ping"""
    print(f"\n{'='*70}")
    print(f"Ping Test: {hostname}")
    print('='*70)
    
    param = '-n' if platform.system().lower() == 'windows' else '-c'
    command = ['ping', param, '2', hostname]
    
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            print(f"✅ Ping successful")
            print(result.stdout)
        else:
            print(f"❌ Ping failed")
            print(result.stdout)
    except Exception as e:
        print(f"❌ Ping error: {e}")

def test_port_connection(hostname, port, timeout=5):
    """Test if specific port is open"""
    print(f"\n{'='*70}")
    print(f"Port Connection Test: {hostname}:{port}")
    print('='*70)
    
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        result = sock.connect_ex((hostname, port))
        sock.close()
        
        if result == 0:
            print(f"✅ Port {port} is OPEN")
            return True
        else:
            print(f"❌ Port {port} is CLOSED or FILTERED (error code: {result})")
            if result == 10035:
                print("   Error 10035: Operation would block (connection timeout)")
            elif result == 10060:
                print("   Error 10060: Connection timed out")
            elif result == 10061:
                print("   Error 10061: Connection refused")
            return False
    except socket.timeout:
        print(f"❌ Connection timeout after {timeout} seconds")
        return False
    except Exception as e:
        print(f"❌ Connection error: {e}")
        return False

def test_traceroute(hostname):
    """Test network path to host"""
    print(f"\n{'='*70}")
    print(f"Traceroute Test: {hostname}")
    print('='*70)
    
    command = ['tracert', '-d', '-h', '10', hostname] if platform.system().lower() == 'windows' else ['traceroute', '-m', '10', hostname]
    
    try:
        print("Running traceroute (this may take a moment)...")
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        print(result.stdout)
    except subprocess.TimeoutExpired:
        print("❌ Traceroute timed out")
    except Exception as e:
        print(f"❌ Traceroute error: {e}")

def check_vpn_connection():
    """Check if VPN is connected"""
    print(f"\n{'='*70}")
    print("VPN Connection Check")
    print('='*70)
    
    try:
        result = subprocess.run(['ipconfig'], capture_output=True, text=True)
        output = result.stdout.lower()
        
        vpn_indicators = ['vpn', 'virtual', 'tunnel', 'ppp']
        found_vpn = any(indicator in output for indicator in vpn_indicators)
        
        if found_vpn:
            print("✅ VPN adapter detected in network configuration")
        else:
            print("⚠️  No obvious VPN adapter found")
            print("   (This doesn't mean VPN isn't connected)")
        
        # Show all adapters
        print("\nNetwork Adapters:")
        lines = result.stdout.split('\n')
        for line in lines:
            if 'adapter' in line.lower() or 'ethernet' in line.lower():
                print(f"   {line.strip()}")
                
    except Exception as e:
        print(f"❌ Error checking VPN: {e}")

# Main diagnostic
print("\n" + "="*70)
print("LDAP NETWORK DIAGNOSTICS")
print("="*70)

servers_to_test = [
    "ab.matrimonycorp.com",
    "ab.matrimony.com"
]

ports_to_test = [
    389,   # LDAP
    636,   # LDAPS
    3268,  # Global Catalog
    3269   # Global Catalog SSL
]

# Check VPN first
check_vpn_connection()

# Test each server
for server in servers_to_test:
    print(f"\n\n{'#'*70}")
    print(f"# Testing Server: {server}")
    print(f"{'#'*70}")
    
    # DNS Resolution
    ip = test_dns_resolution(server)
    
    # Ping test
    test_ping(server)
    
    # Port tests
    for port in ports_to_test:
        test_port_connection(server, port, timeout=5)
    
    # Traceroute (only for first server to save time)
    if server == servers_to_test[0]:
        test_traceroute(server)

print("\n" + "="*70)
print("DIAGNOSTIC COMPLETE")
print("="*70)
print("\n📋 TROUBLESHOOTING TIPS:")
print("   1. Ensure VPN is connected and active")
print("   2. Check if firewall is blocking LDAP ports (389, 636)")
print("   3. Verify LDAP server address with your IT team")
print("   4. Try accessing from a different network/location")
print("   5. Check if your VPN profile has access to LDAP servers")
print("\n" + "="*70)
