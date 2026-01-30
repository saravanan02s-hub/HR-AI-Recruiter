#!/usr/bin/env python3
"""Seed the database with the hierarchy structure as described"""

from database import get_db_connection

def seed_hierarchy():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    print("Seeding hierarchy structure...")
    
    # CHRO: Saravanan (empid: 500097)
    cursor.execute("""
        INSERT OR REPLACE INTO hr_login (empid, emailid, name, role, region, reports_to, is_active)
        VALUES (500097, 'saravanan@matrimony.com', 'Saravanan', 1, 'South', 1, 1)
    """)
    
    # Head Manager 1: Bose (reports to Saravanan)
    cursor.execute("""
        INSERT OR REPLACE INTO hr_login (empid, emailid, name, role, region, reports_to, is_active)
        VALUES (500098, 'bose@matrimony.com', 'Bose', 2, 'South', 500097, 1)
    """)
    
    # Head Manager 2: Prassana (reports to Saravanan)
    cursor.execute("""
        INSERT OR REPLACE INTO hr_login (empid, emailid, name, role, region, reports_to, is_active)
        VALUES (500099, 'prassana@matrimony.com', 'Prassana', 2, 'South', 500097, 1)
    """)
    
    # Manager 1: Naveen (reports to Prassana)
    cursor.execute("""
        INSERT OR REPLACE INTO hr_login (empid, emailid, name, role, region, reports_to, is_active)
        VALUES (500100, 'naveen@matrimony.com', 'Naveen', 3, 'South', 500099, 1)
    """)
    
    # Manager 2: Bhavadharini (reports to Prassana)
    cursor.execute("""
        INSERT OR REPLACE INTO hr_login (empid, emailid, name, role, region, reports_to, is_active)
        VALUES (500101, 'bhavadharini@matrimony.com', 'Bhavadharini', 3, 'South', 500099, 1)
    """)
    
    # Executive Manager 1: Kavin (reports to Naveen)
    cursor.execute("""
        INSERT OR REPLACE INTO hr_login (empid, emailid, name, role, region, reports_to, is_active)
        VALUES (500102, 'kavin@matrimony.com', 'Kavin', 4, 'South', 500100, 1)
    """)
    
    # Executive Manager 2: Navabharathi (reports to Naveen)
    cursor.execute("""
        INSERT OR REPLACE INTO hr_login (empid, emailid, name, role, region, reports_to, is_active)
        VALUES (500095, 'navabharathi@matrimony.com', 'Navabharathi', 4, 'South', 500100, 1)
    """)
    
    conn.commit()
    
    # Verify the structure
    print("\n✅ Hierarchy structure created:")
    print("\nSaravanan (CHRO)")
    print("  ├── Bose (Head Manager)")
    print("  └── Prassana (Head Manager)")
    print("      ├── Naveen (Manager)")
    print("      │   ├── Kavin (Executive Manager)")
    print("      │   └── Navabharathi (Executive Manager)")
    print("      └── Bhavadharini (Manager)")
    
    # Show all users
    users = cursor.execute("""
        SELECT empid, name, role, reports_to 
        FROM hr_login 
        WHERE is_active = 1 
        ORDER BY role, empid
    """).fetchall()
    
    print("\n📊 All Users:")
    role_names = {0: "Admin", 1: "CHRO", 2: "Head Manager", 3: "Manager", 4: "Executive Manager"}
    for user in users:
        reports_to_name = ""
        if user['reports_to']:
            manager = cursor.execute(
                "SELECT name FROM hr_login WHERE empid = ?", 
                (user['reports_to'],)
            ).fetchone()
            reports_to_name = f" → Reports to: {manager['name']}" if manager else ""
        
        print(f"  {user['name']} (empid: {user['empid']}, {role_names[user['role']]}){reports_to_name}")
    
    conn.close()
    print("\n✅ Seeding complete!")

if __name__ == "__main__":
    seed_hierarchy()
