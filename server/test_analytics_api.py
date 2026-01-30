#!/usr/bin/env python3
"""Test the analytics API endpoints"""

from database import get_db_connection
from auth import get_accessible_empids, get_role_name

def test_analytics():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    print("=" * 60)
    print("Testing Analytics API")
    print("=" * 60)
    
    # Test 1: Get Saravanan's direct reports
    print("\n1. Saravanan's (CHRO) direct reports:")
    saravanan_reports = cursor.execute("""
        SELECT empid, name, role, region
        FROM hr_login
        WHERE reports_to = 500097 AND is_active = 1
        ORDER BY name
    """).fetchall()
    
    for report in saravanan_reports:
        has_subs = cursor.execute(
            "SELECT COUNT(*) FROM hr_login WHERE reports_to = ? AND is_active = 1",
            (report['empid'],)
        ).fetchone()[0]
        print(f"   - {report['name']} ({get_role_name(report['role'])}) - Has subordinates: {has_subs > 0}")
    
    # Test 2: Get Prassana's direct reports
    print("\n2. Prassana's (Head Manager) direct reports:")
    prassana_reports = cursor.execute("""
        SELECT empid, name, role, region
        FROM hr_login
        WHERE reports_to = 500099 AND is_active = 1
        ORDER BY name
    """).fetchall()
    
    for report in prassana_reports:
        has_subs = cursor.execute(
            "SELECT COUNT(*) FROM hr_login WHERE reports_to = ? AND is_active = 1",
            (report['empid'],)
        ).fetchone()[0]
        print(f"   - {report['name']} ({get_role_name(report['role'])}) - Has subordinates: {has_subs > 0}")
    
    # Test 3: Get Naveen's direct reports
    print("\n3. Naveen's (Manager) direct reports:")
    naveen_reports = cursor.execute("""
        SELECT empid, name, role, region
        FROM hr_login
        WHERE reports_to = 500100 AND is_active = 1
        ORDER BY name
    """).fetchall()
    
    for report in naveen_reports:
        has_subs = cursor.execute(
            "SELECT COUNT(*) FROM hr_login WHERE reports_to = ? AND is_active = 1",
            (report['empid'],)
        ).fetchone()[0]
        print(f"   - {report['name']} ({get_role_name(report['role'])}) - Has subordinates: {has_subs > 0}")
    
    # Test 4: Get Bose's direct reports (should be empty)
    print("\n4. Bose's (Head Manager) direct reports:")
    bose_reports = cursor.execute("""
        SELECT empid, name, role, region
        FROM hr_login
        WHERE reports_to = 500098 AND is_active = 1
        ORDER BY name
    """).fetchall()
    
    if len(bose_reports) == 0:
        print("   - No direct reports (as expected)")
    else:
        for report in bose_reports:
            print(f"   - {report['name']} ({get_role_name(report['role'])})")
    
    # Test 5: Verify accessible empids
    print("\n5. Accessible empids for Saravanan:")
    accessible = get_accessible_empids(500097, 1)  # CHRO role
    print(f"   - {accessible}")
    
    conn.close()
    print("\n" + "=" * 60)
    print("✅ All tests complete!")
    print("=" * 60)

if __name__ == "__main__":
    test_analytics()
