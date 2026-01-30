from database import get_db_connection

conn = get_db_connection()
cursor = conn.cursor()

candidates = cursor.execute('SELECT id, name, email, uploaded_by_empid FROM candidates ORDER BY id DESC LIMIT 5').fetchall()
print('Recent candidates:')
for c in candidates:
    print(f'  #{c["id"]}: {c["name"]} (uploaded_by: {c["uploaded_by_empid"]})')

conn.close()
