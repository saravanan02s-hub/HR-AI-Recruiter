#!/usr/bin/env python3
"""Test the jobs endpoint directly"""

from database import get_db_connection

def test_jobs_query():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    print("Testing jobs query...")
    
    # Test the exact query used in the endpoint
    where_clause = 'WHERE j.is_active = 1'
    
    query = f'''
        SELECT 
            j.*,
            COUNT(DISTINCT a.id) as applicant_count
        FROM jobs j
        LEFT JOIN applications a ON j.id = a.job_id
        {where_clause}
        GROUP BY j.id ORDER BY j.created_at DESC
    '''
    
    try:
        jobs = cursor.execute(query).fetchall()
        
        print(f"\nFound {len(jobs)} active jobs:")
        for job in jobs:
            print(f"\n  Job #{job['id']}: {job['title']}")
            print(f"    Location: {job['location']}")
            print(f"    Type: {job['job_type']}")
            print(f"    Experience: {job['experience_required']}")
            print(f"    Active: {bool(job['is_active'])}")
            print(f"    Applicants: {job['applicant_count']}")
            print(f"    Created by: {job['created_by_empid']}")
            print(f"    Description: {job['description'][:100]}...")
            
            # Test accessing keys
            print(f"    Keys available: {job.keys()}")
            
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    
    conn.close()

if __name__ == "__main__":
    test_jobs_query()
