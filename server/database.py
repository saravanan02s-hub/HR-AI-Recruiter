import mysql.connector
import os
from datetime import datetime
from dotenv import load_dotenv
load_dotenv()
def get_db_connection():
    conn = mysql.connector.connect(
        host=os.getenv('MYSQL_HOST', 'localhost'),
        port=int(os.getenv('MYSQL_PORT', 3306)),
        user=os.getenv('MYSQL_USER', 'root'),
        password=os.getenv('MYSQL_PASSWORD', ''),
        database=os.getenv('MYSQL_DATABASE', 'hr_interviews'),
        charset='utf8mb4'
    )
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    # HR Login - Hierarchy Management
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS hr_login (
        empid INT PRIMARY KEY,
        emailid VARCHAR(191) NOT NULL UNIQUE,
        name VARCHAR(191) NOT NULL,
        region VARCHAR(100),
        role INT NOT NULL,
        reports_to INT,
        is_active BOOLEAN DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(reports_to) REFERENCES hr_login(empid)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')

    # Jobs
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS jobs (
        id INT PRIMARY KEY AUTO_INCREMENT,
        title VARCHAR(191) NOT NULL,
        location VARCHAR(191) NOT NULL,
        job_type VARCHAR(100) NOT NULL,
        experience_required VARCHAR(191) NOT NULL,
        description TEXT NOT NULL,
        created_by_empid INT,
        region VARCHAR(100),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        is_active BOOLEAN DEFAULT 1,
        FOREIGN KEY(created_by_empid) REFERENCES hr_login(empid)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')

    # Candidates
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS candidates (
        id INT PRIMARY KEY AUTO_INCREMENT,
        name VARCHAR(191) NOT NULL,
        email VARCHAR(191) NOT NULL UNIQUE,
        phone VARCHAR(20),
        resume_path VARCHAR(500) NOT NULL,
        resume_text TEXT,
        skills TEXT,
        experience_years INT,
        education TEXT,
        work_history TEXT,
        uploaded_by_empid INT,
        region VARCHAR(100),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(uploaded_by_empid) REFERENCES hr_login(empid)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')


# Add new fields to candidates table if they don't exist
    new_candidate_fields = [
        ('languages', 'TEXT'),
        ('certifications', 'TEXT'),
        ('achievements', 'TEXT')
    ]
    for field_name, field_type in new_candidate_fields:
        try:
            cursor.execute(f'''
                ALTER TABLE candidates
                ADD COLUMN {field_name} {field_type}
            ''')
            print(f":white_tick: Added column '{field_name}' to candidates table")
        except Exception as e:
            # Column might already exist
            if '1060' in str(e) or 'Duplicate column' in str(e):
                pass  # Column already exists, skip
            else:
                print(f":warning: Note: Could not add column '{field_name}': {e}")
    
    # Increase phone column size to accommodate multiple phone numbers
    try:
        cursor.execute('''
            ALTER TABLE candidates
            MODIFY COLUMN phone VARCHAR(100)
        ''')
        print("✅ Updated 'phone' column size to VARCHAR(100)")
    except Exception as e:
        print(f"⚠️ Note: Could not modify phone column: {e}")
    # Add new fields to jobs table if they don't exist
    new_job_fields = [
        ('question_generation_type', 'VARCHAR(50) DEFAULT "dynamic"')
    ]
    for field_name, field_type in new_job_fields:
        try:
            cursor.execute(f'''
                ALTER TABLE jobs
                ADD COLUMN {field_name} {field_type}
            ''')
            print(f":white_tick: Added column '{field_name}' to jobs table")
        except Exception as e:
            # Column might already exist
            if '1060' in str(e) or 'Duplicate column' in str(e):
                pass  # Column already exists, skip
            else:
                print(f":warning: Note: Could not add column '{field_name}': {e}")
    
    # Add new fields to applications table if they don't exist
    new_application_fields = [
        ('strengths', 'TEXT'),
        ('areas_of_improvement', 'TEXT'),
        ('extraction_details', 'TEXT'),
        ('score_breakdown', 'TEXT')
    ]
    for field_name, field_type in new_application_fields:
        try:
            cursor.execute(f'''
                ALTER TABLE applications
                ADD COLUMN {field_name} {field_type}
            ''')
            print(f":white_tick: Added column '{field_name}' to applications table")
        except Exception as e:
            # Column might already exist
            if '1060' in str(e) or 'Duplicate column' in str(e):
                pass  # Column already exists, skip
            else:
                print(f":warning: Note: Could not add column '{field_name}': {e}")
    
    # Applications
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS applications (
        id INT PRIMARY KEY AUTO_INCREMENT,
        candidate_id INT NOT NULL,
        job_id INT NOT NULL,
        match_score DECIMAL(5,2) NOT NULL,
        match_explanation TEXT,
        status VARCHAR(50) DEFAULT 'pending',
        manager_id INT,
        applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(candidate_id) REFERENCES candidates(id),
        FOREIGN KEY(job_id) REFERENCES jobs(id)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')

    # Interviews
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS interview (
        id INT PRIMARY KEY AUTO_INCREMENT,
        candidate_name VARCHAR(191),
        candidate_email VARCHAR(191),
        application_id INT,
        manager_id INT,
        warning_count INT DEFAULT 0,
        started_at TIMESTAMP,
        ended_at TIMESTAMP,
        terminated_at TIMESTAMP,
        status VARCHAR(50) DEFAULT 'in_progress',
        total_score DECIMAL(5,2),
        notes TEXT,
        candidate_photo_path VARCHAR(500)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')
    
    # Add candidate_photo_path column if it doesn't exist (migration)
    try:
        cursor.execute('ALTER TABLE interview ADD COLUMN candidate_photo_path VARCHAR(500)')
        print("✅ Added 'candidate_photo_path' column to interview table")
    except mysql.connector.Error as e:
        if '1060' not in str(e):  # Duplicate column
            pass

    # Questions
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS question (
        id INT PRIMARY KEY AUTO_INCREMENT,
        interview_id INT,
        seq INT,
        text TEXT,
        prompt_source VARCHAR(100),
        asked_at TIMESTAMP,
        FOREIGN KEY(interview_id) REFERENCES interview(id)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')

    # Answers - Added text_answer column for Indian language support
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS answer (
        id INT PRIMARY KEY AUTO_INCREMENT,
        question_id INT,
        interview_id INT,
        text_answer TEXT,
        recording_path VARCHAR(500),
        cropped_recording_path VARCHAR(500),
        start_time TIMESTAMP,
        end_time TIMESTAMP,
        duration_seconds DECIMAL(10,2),
        score DECIMAL(5,2),
        auto_score_breakdown TEXT,
        verdict TEXT,
        FOREIGN KEY(question_id) REFERENCES question(id),
        FOREIGN KEY(interview_id) REFERENCES interview(id)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')

    # Transcript Chunks
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS transcript_chunk (
        id INT PRIMARY KEY AUTO_INCREMENT,
        answer_id INT,
        timestamp TIMESTAMP,
        text TEXT,
        is_final BOOLEAN,
        FOREIGN KEY(answer_id) REFERENCES answer(id)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')

    # Proctor Events
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS proctor_event (
        id INT PRIMARY KEY AUTO_INCREMENT,
        interview_id INT,
        question_id INT,
        timestamp TIMESTAMP,
        event_type VARCHAR(100),
        confidence DECIMAL(5,2),
        frame_path VARCHAR(500),
        notes TEXT,
        FOREIGN KEY(interview_id) REFERENCES interview(id)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')

    # Candidate Invite Log - Track invitation status and source
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS candidate_invite_log (
        id INT PRIMARY KEY AUTO_INCREMENT,
        candidate_id INT NOT NULL,
        application_id INT,
        job_id INT,
        uploaded_by_empid INT,
        invite_token VARCHAR(64) UNIQUE NOT NULL,
        source VARCHAR(50) NOT NULL,
        status VARCHAR(50) DEFAULT 'invited',
        invited_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        interview_started_at TIMESTAMP NULL,
        interview_completed_at TIMESTAMP NULL,
        joined_at TIMESTAMP NULL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        FOREIGN KEY(candidate_id) REFERENCES candidates(id),
        FOREIGN KEY(application_id) REFERENCES applications(id),
        FOREIGN KEY(job_id) REFERENCES jobs(id),
        FOREIGN KEY(uploaded_by_empid) REFERENCES hr_login(empid)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')

    # HR Sessions - Track login/logout times for User Logins report
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS hr_sessions (
        id INT PRIMARY KEY AUTO_INCREMENT,
        empid INT NOT NULL,
        login_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        logout_time TIMESTAMP NULL,
        session_duration_minutes INT NULL,
        ip_address VARCHAR(50),
        user_agent VARCHAR(500),
        FOREIGN KEY(empid) REFERENCES hr_login(empid)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')

    # App Logs - Store all application logs (terminal output)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS app_logs (
        id INT PRIMARY KEY AUTO_INCREMENT,
        log_date DATE NOT NULL,
        log_time TIME NOT NULL,
        log_level VARCHAR(20),
        log_message TEXT,
        hr_user VARCHAR(191),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_app_logs_date (log_date),
        INDEX idx_app_logs_level (log_level)
    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
    ''')
    
    # Add hr_user column if it doesn't exist (migration)
    try:
        cursor.execute('ALTER TABLE app_logs ADD COLUMN hr_user VARCHAR(191)')
        print("✅ Added 'hr_user' column to app_logs table")
    except mysql.connector.Error as e:
        if '1060' not in str(e):  # Duplicate column
            pass

    # Create indexes for performance
    try:
        cursor.execute('CREATE INDEX idx_hr_sessions_empid ON hr_sessions(empid)')
        cursor.execute('CREATE INDEX idx_hr_sessions_login_time ON hr_sessions(login_time)')
    except mysql.connector.Error as e:
        if '1061' not in str(e):
            print(f"Note: hr_sessions index creation: {e}")

    # Create indexes for performance
    try:
        cursor.execute('CREATE INDEX idx_candidate_email ON candidates(email(191))')
        cursor.execute('CREATE INDEX idx_application_job ON applications(job_id)')
        cursor.execute('CREATE INDEX idx_application_candidate ON applications(candidate_id)')
        cursor.execute('CREATE INDEX idx_interview_application ON interview(application_id)')
        cursor.execute('CREATE INDEX idx_jobs_active ON jobs(is_active)')
        cursor.execute('CREATE INDEX idx_hr_login_email ON hr_login(emailid(191))')
        cursor.execute('CREATE INDEX idx_hr_login_reports_to ON hr_login(reports_to)')
        cursor.execute('CREATE INDEX idx_jobs_created_by ON jobs(created_by_empid)')
        cursor.execute('CREATE INDEX idx_candidates_uploaded_by ON candidates(uploaded_by_empid)')
        cursor.execute('CREATE INDEX idx_invite_token ON candidate_invite_log(invite_token)')
        cursor.execute('CREATE INDEX idx_invite_candidate ON candidate_invite_log(candidate_id)')
        cursor.execute('CREATE INDEX idx_invite_status ON candidate_invite_log(status)')
    except mysql.connector.Error as e:
        # Indexes might already exist or other errors
        print(f"Note: Index creation info: {e}")
        pass
    # Seed admin user if not exists
    cursor.execute('SELECT empid FROM hr_login WHERE empid = 1')
    admin_exists = cursor.fetchone()
    if not admin_exists:
        cursor.execute('''
            INSERT INTO hr_login (empid, emailid, name, role, region, is_active)
            VALUES (1, 'admin@matrimony.com', 'Admin', 0, 'All', 1)
        ''')
        print("Created admin user")

    conn.commit()
    conn.close()
    print("Database initialization complete")

if __name__ == "__main__":
    init_db()

