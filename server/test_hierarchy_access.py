from auth import get_accessible_empids, get_user_by_empid

# Test for Saravanan (CHRO, empid 500097)
empid = 500097
user = get_user_by_empid(empid)
print(f"User: {user['name']} (empid: {empid}, role: {user['role']})")

accessible = get_accessible_empids(empid, user['role'])
print(f"Accessible empids: {accessible}")
print(f"Count: {len(accessible)}")
