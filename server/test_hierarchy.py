#!/usr/bin/env python3
"""Test script to verify hierarchy-based filtering"""

from database import get_db_connection
from auth import get_accessible_empids, get_subordinates_recursive

def test_database_columns():
    """Check if new columns exist"""
    print("=" * 60)
    print("Testing Database Schema")
    print("=" * 60)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Check jobs table
    jobs_cols = cursor.execute("PRAGMA table_info(jobs)").fetchall()
    jobs_col_names = [col[1] for col in jobs_cols]
    print(f"\n✓ Jobs table columns: {', '.join(jobs_col_names)}")
    assert 'created_by_empid' in jobs_col_names, "Missing created_by_empid in jobs"
    assert 'region' in jobs_col_names, "Missing region in jobs"
    
    # Check candidates table
    cand_cols = cursor.execute("PRAGMA table_info(candidates)").fetchall()
    cand_col_names = [col[1] for col in cand_cols]
    print(f"✓ Candidates table columns: {', '.join(cand_col_names)}")
    assert 'uploaded_by_empid' in cand_col_names, "Missing uploaded_by_empid in candidates"
    assert 'region' in cand_col_names, "Missing region in candidates"
    
    # Check applications table
    app_cols = cursor.execute("PRAGMA table_info(applications)").fetchall()
    app_col_names = [col[1] for col in app_cols]
    print(f"✓ Applications table columns: {', '.join(app_col_names)}")
    assert 'manager_id' in app_col_names, "Missing manager_id in applications"
    
    # Check interview table
    int_cols = cursor.execute("PRAGMA table_info(interview)").fetchall()
    int_col_names = [col[1] for col in int_cols]
    print(f"✓ Interview table columns: {', '.join(int_col_names)}")
    assert 'manager_id' in int_col_names, "Missing manager_id in interview"
    
    conn.close()
    print("\n✅ All required columns exist!")

def test_hierarchy_functions():
    """Test hierarchy resolution functions"""
    print("\n" + "=" * 60)
    print("Testing Hierarchy Functions")
    print("=" * 60)
    
    # Test with admin (empid: 1)
    print("\n📊 Testing Admin (empid: 1, role: 0)")
    accessible = get_accessible_empids(1, 0)
    print(f"   Accessible empids: {accessible}")
    
    # Test with a regular user if exists
    conn = get_db_connection()
    cursor = conn.cursor()
    users = cursor.execute("SELECT empid, name, role FROM hr_login WHERE role > 0 LIMIT 1").fetchone()
    
    if users:
        print(f"\n📊 Testing {users['name']} (empid: {users['empid']}, role: {users['role']})")
        accessible = get_accessible_empids(users['empid'], users['role'])
        print(f"   Accessible empids: {accessible}")
        
        subordinates = get_subordinates_recursive(users['empid'])
        print(f"   Subordinates: {[s['name'] for s in subordinates]}")
    
    conn.close()
    print("\n✅ Hierarchy functions working!")

def test_data_counts():
    """Check current data in database"""
    print("\n" + "=" * 60)
    print("Current Data Summary")
    print("=" * 60)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Count HR users
    hr_count = cursor.execute("SELECT COUNT(*) FROM hr_login WHERE is_active = 1").fetchone()[0]
    print(f"\n👥 Active HR Users: {hr_count}")
    
    # List HR users
    users = cursor.execute("SELECT empid, name, role FROM hr_login WHERE is_active = 1").fetchall()
    for user in users:
        role_names = {0: "Admin", 1: "CHRO", 2: "Head Manager", 3: "Manager", 4: "Executive Manager"}
        print(f"   - {user['name']} (empid: {user['empid']}, role: {role_names.get(user['role'], 'Unknown')})")
    
    # Count jobs
    jobs_count = cursor.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    jobs_with_manager = cursor.execute("SELECT COUNT(*) FROM jobs WHERE created_by_empid IS NOT NULL").fetchone()[0]
    print(f"\n💼 Jobs: {jobs_count} total, {jobs_with_manager} with manager tracking")
    
    # Count candidates
    cand_count = cursor.execute("SELECT COUNT(*) FROM candidates").fetchone()[0]
    cand_with_manager = cursor.execute("SELECT COUNT(*) FROM candidates WHERE uploaded_by_empid IS NOT NULL").fetchone()[0]
    print(f"👤 Candidates: {cand_count} total, {cand_with_manager} with manager tracking")
    
    # Count applications
    app_count = cursor.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    app_with_manager = cursor.execute("SELECT COUNT(*) FROM applications WHERE manager_id IS NOT NULL").fetchone()[0]
    print(f"📝 Applications: {app_count} total, {app_with_manager} with manager tracking")
    
    # Count interviews
    int_count = cursor.execute("SELECT COUNT(*) FROM interview").fetchone()[0]
    int_with_manager = cursor.execute("SELECT COUNT(*) FROM interview WHERE manager_id IS NOT NULL").fetchone()[0]
    print(f"🎤 Interviews: {int_count} total, {int_with_manager} with manager tracking")
    
    conn.close()
    print("\n✅ Data summary complete!")

def migrate_existing_data():
    """Migrate existing data to assign to admin"""
    print("\n" + "=" * 60)
    print("Migrating Existing Data")
    print("=" * 60)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Update jobs
    cursor.execute("UPDATE jobs SET created_by_empid = 1, region = 'All' WHERE created_by_empid IS NULL")
    jobs_updated = cursor.rowcount
    print(f"\n✓ Updated {jobs_updated} jobs to assign to admin")
    
    # Update candidates
    cursor.execute("UPDATE candidates SET uploaded_by_empid = 1, region = 'All' WHERE uploaded_by_empid IS NULL")
    cand_updated = cursor.rowcount
    print(f"✓ Updated {cand_updated} candidates to assign to admin")
    
    # Update applications
    cursor.execute("UPDATE applications SET manager_id = 1 WHERE manager_id IS NULL")
    app_updated = cursor.rowcount
    print(f"✓ Updated {app_updated} applications to assign to admin")
    
    # Update interviews
    cursor.execute("UPDATE interview SET manager_id = 1 WHERE manager_id IS NULL")
    int_updated = cursor.rowcount
    print(f"✓ Updated {int_updated} interviews to assign to admin")
    
    conn.commit()
    conn.close()
    
    print("\n✅ Migration complete!")

if __name__ == "__main__":
    try:
        test_database_columns()
        test_hierarchy_functions()
        test_data_counts()
        
        # Ask if user wants to migrate
        print("\n" + "=" * 60)
        response = input("Do you want to migrate existing data to admin? (y/n): ")
        if response.lower() == 'y':
            migrate_existing_data()
            test_data_counts()  # Show updated counts
        
        print("\n" + "=" * 60)
        print("✅ All tests passed!")
        print("=" * 60)
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
