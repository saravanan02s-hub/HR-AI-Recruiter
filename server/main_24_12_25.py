import os
import json
import asyncio
import base64
from typing import List, Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Form, HTTPException, BackgroundTasks, Header, Cookie, Response, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.requests import Request
from pydantic import BaseModel
from datetime import datetime, timedelta
import secrets
from database import get_db_connection, init_db
from auth import (
    authenticate_user, get_user_by_empid, get_accessible_empids,
    get_role_name, get_subordinates_recursive
)
from yolo_proctoring import YOLOProctoring
import uuid
from datetime import datetime
from pathlib import Path

# Session storage (in-memory for now, use Redis in production)
sessions = {}

# Initialize DB
init_db()

app = FastAPI()

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


#data path from .env
DATA_ROOT = os.getenv("DATA_ROOT")
print(DATA_ROOT)


#make dirs in home/dssllmai/hra/
DATA_PATH = Path(DATA_ROOT)
UPLOADS_DIR = os.getenv("UPLOADS_DIR")
MEDIA_DIR = os.getenv("MEDIA_DIR")
# Create directories inside DATA_ROOT
(DATA_PATH / "media").mkdir(parents=True, exist_ok=True)
(DATA_PATH / "frames").mkdir(parents=True, exist_ok=True)
(DATA_PATH / "uploads").mkdir(parents=True, exist_ok=True)

# Ensure directories exist
#os.makedirs("data/media", exist_ok=True)
#os.makedirs("data/frames", exist_ok=True)

#MEDIA_ROOT = os.getenv("MEDIA_ROOT")

#if not MEDIA_ROOT:
#    raise RuntimeError("MEDIA_ROOT is not set in .env")
#MEDIA_PATH = Path(MEDIA_ROOT)

#if not MEDIA_PATH.exists():
#    raise RuntimeError(f"MEDIA_ROOT path does not exist: {MEDIA_ROOT}")


# Mount static files for media
#app.mount("/data", StaticFiles(directory=str()), name="data")


#removed mount as it will be serving from the nginx
#app.mount("/data", StaticFiles(directory="data"), name="data")
# --- Models ---


class InterviewCreate(BaseModel):
    candidate_name: str
    candidate_email: str
    application_id: Optional[int] = None


class QuestionGenerate(BaseModel):
    count: int = 1
    language: str = "English"
    difficulty: str = "Medium"


class ProctorEvent(BaseModel):
    event_type: str
    confidence: float
    frame_base64: Optional[str] = None
    notes: Optional[str] = None
    timestamp: Optional[str] = None


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    success: bool
    user: dict
    message: str = ""


class HrUserCreate(BaseModel):
    empid: int
    emailid: str
    name: str
    role: int
    region: str
    reports_to: Optional[int] = None


class HrUserUpdate(BaseModel):
    emailid: str
    name: str
    role: int
    region: str
    reports_to: Optional[int] = None


class JobCreate(BaseModel):
    title: str
    location: str
    job_type: str
    experience_required: str
    description: str


class JobUpdate(BaseModel):
    title: Optional[str] = None
    location: Optional[str] = None
    job_type: Optional[str] = None
    experience_required: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None


class ApplicationSubmit(BaseModel):
    job_id: int
    name: str
    email: str


class TranscriptChunk(BaseModel):
    timestamp: str
    text: str
    is_final: bool

# --- Helper Functions ---


yolo_proctor = YOLOProctoring()


def get_current_user(session_id: str = Cookie(None)):
    """Get current user from session"""
    if not session_id or session_id not in sessions:
        raise HTTPException(status_code=401, detail="Not authenticated")

    session_data = sessions[session_id]

    # Check if session expired (24 hours)
    if datetime.now() > session_data['expires']:
        del sessions[session_id]
        raise HTTPException(status_code=401, detail="Session expired")

    user = get_user_by_empid(session_data['empid'])
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    return user

# --- Authentication Endpoints ---


@app.post("/api/auth/login", response_model=LoginResponse)
async def login(form_data: LoginRequest, response: Response):
    """Login endpoint with LDAP authentication"""
    user = authenticate_user(form_data.username, form_data.password)

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Incorrect username or password"
        )

    # Create session
    session_id = secrets.token_urlsafe(32)
    sessions[session_id] = {
        'empid': user["empid"],
        'created': datetime.now(),
        'expires': datetime.now() + timedelta(days=7)  # 7 days session
    }

    # Set session cookie
    response.set_cookie(
        key="session_id",
        value=session_id,
        httponly=True,
        max_age=86400 * 7,  # 7 days
        samesite="lax"
    )

    return {
        "success": True,
        "user": {
            "empid": user["empid"],
            "emailid": user["emailid"],
            "name": user["name"],
            "role": user["role"],
            "role_name": get_role_name(user["role"]),
            "region": user["region"]
        },
        "message": "Login successful"
    }


@app.get("/api/auth/me")
async def get_current_user_info(session_id: str = Cookie(None)):
    """Get current user information"""
    user = get_current_user(session_id)
    return {
        "empid": user["empid"],
        "emailid": user["emailid"],
        "name": user["name"],
        "role": user["role"],
        "role_name": get_role_name(user["role"]),
        "region": user["region"]
    }


@app.post("/api/auth/logout")
async def logout(response: Response, session_id: str = Cookie(None)):
    """Logout endpoint"""
    if session_id and session_id in sessions:
        del sessions[session_id]

    response.delete_cookie("session_id")
    return {"success": True, "message": "Logged out successfully"}

# --- Hierarchy Management Endpoints ---


@app.get("/api/hierarchy/users")
async def get_all_hr_users(session_id: str = Cookie(None)):
    """Get all HR users (Admin only)"""
    current_user = get_current_user(session_id)

    if current_user["role"] != 0:
        raise HTTPException(status_code=403, detail="Admin access required")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        'SELECT * FROM hr_login WHERE is_active = 1 ORDER BY role, name'
    )
    users = cursor.fetchall()
    conn.close()

    result = []
    for u in users:
        user_dict = dict(u)
        # Get manager name
        if user_dict['reports_to']:
            manager = get_user_by_empid(user_dict['reports_to'])
            user_dict['manager_name'] = manager['name'] if manager else None
        else:
            user_dict['manager_name'] = None
        user_dict['role_name'] = get_role_name(user_dict['role'])
        result.append(user_dict)

    return result


@app.post("/api/hierarchy/users")
async def create_hr_user(
    user_data: HrUserCreate,
    session_id: str = Cookie(None)):
    """Create new HR user (Admin only)"""
    current_user = get_current_user(session_id)

    if current_user["role"] != 0:
        raise HTTPException(status_code=403, detail="Admin access required")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Check if empid already exists
    cursor.execute(
        'SELECT empid FROM hr_login WHERE empid = %s',
        (user_data.empid,)
    )
    existing = cursor.fetchone()

    if existing:
        conn.close()
        raise HTTPException(
            status_code=400, detail=f"Employee ID {user_data.empid} already exists")

    cursor.execute('''
        INSERT INTO hr_login (empid, emailid, name, role, region, reports_to, is_active)
        VALUES (%s, %s, %s, %s, %s, %s, 1)
    ''', (user_data.empid, user_data.emailid, user_data.name, user_data.role,
          user_data.region, user_data.reports_to))

    conn.commit()
    conn.close()

    return {
        "message": f"User {user_data.name} created successfully",
        "empid": user_data.empid}


@app.put("/api/hierarchy/users/{empid}")
async def update_hr_user(
    empid: int,
    user_data: HrUserUpdate,
    session_id: str = Cookie(None)):
    """Update HR user (Admin only)"""
    current_user = get_current_user(session_id)

    if current_user["role"] != 0:
        raise HTTPException(status_code=403, detail="Admin access required")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute('''
        UPDATE hr_login
        SET emailid = %s, name = %s, role = %s, region = %s, reports_to = %s
        WHERE empid = %s
    ''', (user_data.emailid, user_data.name, user_data.role,
          user_data.region, user_data.reports_to, empid))

    if cursor.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")

    conn.commit()
    conn.close()

    return {"message": f"User updated successfully"}


@app.delete("/api/hierarchy/users/{empid}")
async def deactivate_hr_user(empid: int, session_id: str = Cookie(None)):
    """Deactivate HR user (Admin only)"""
    current_user = get_current_user(session_id)

    if current_user["role"] != 0:
        raise HTTPException(status_code=403, detail="Admin access required")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        'UPDATE hr_login SET is_active = 0 WHERE empid = %s', (empid,))

    if cursor.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")

    conn.commit()
    conn.close()

    return {"message": "User deactivated successfully"}


@app.get("/api/hierarchy/subordinates")
async def get_my_subordinates(session_id: str = Cookie(None)):
    """Get all subordinates for current user"""
    current_user = get_current_user(session_id)
    subordinates = get_subordinates_recursive(current_user["empid"])

    for sub in subordinates:
        sub['role_name'] = get_role_name(sub['role'])

    return subordinates

# --- Team Analytics Endpoints ---


@app.get("/api/analytics/team-performance/{empid}")
async def get_team_performance_for_member(
    empid: int, session_id: str = Cookie(None)):
    """Get team performance analytics for a specific team member"""
    current_user = get_current_user(session_id)

    # Verify the current user has access to view this empid's team
    accessible_empids = get_accessible_empids(
        current_user["empid"], current_user["role"])

    if current_user["role"] != 0 and empid not in accessible_empids:
        raise HTTPException(status_code=403, detail="Access denied")

    # Get the target user info
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT empid, name, emailid, role, region
        FROM hr_login
        WHERE empid = %s AND is_active = 1
    """, (empid,))
    target_user = cursor.fetchone()

    if not target_user:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")

    # Get direct reports of the target user
    cursor.execute("""
        SELECT empid, name, emailid, role, region
        FROM hr_login
        WHERE reports_to = %s AND is_active = 1
        ORDER BY role, name
    """, (empid,))
    direct_reports = cursor.fetchall()

    team_stats = []

    for member in direct_reports:
        # Get stats for this team member and their subordinates
        member_accessible = get_accessible_empids(
            member["empid"], member["role"])

        if member_accessible:
            empid_list = ','.join(map(str, member_accessible))

            # Count jobs
            cursor.execute(
                f"SELECT COUNT(*) as cnt FROM jobs WHERE created_by_empid IN ({empid_list})"
            )
            jobs_count = cursor.fetchone()['cnt']

            # Count candidates
            cursor.execute(
                f"SELECT COUNT(*) as cnt FROM candidates WHERE uploaded_by_empid IN ({empid_list})"
            )
            candidates_count = cursor.fetchone()['cnt']

            # Count assessments
            cursor.execute(
                f"SELECT COUNT(*) as cnt FROM interview WHERE manager_id IN ({empid_list})"
            )
            assessments_count = cursor.fetchone()['cnt']

            # Calculate average score
            cursor.execute(f"""
                SELECT
                    COALESCE(AVG(
                        (SELECT COALESCE(SUM(score), 0) FROM answer WHERE interview_id = i.id) * 1.0 /
                        NULLIF((SELECT COUNT(*) FROM answer WHERE interview_id = i.id), 0)
                    ), 0) as avg_score
                FROM interview i
                WHERE i.manager_id IN ({empid_list}) AND i.status = 'completed'
            """)
            avg_score_data = cursor.fetchone()

            avg_score = avg_score_data['avg_score'] if avg_score_data else 0
        else:
            jobs_count = 0
            candidates_count = 0
            assessments_count = 0
            avg_score = 0

        # Check if this member has subordinates
        cursor.execute(
            "SELECT COUNT(*) as cnt FROM hr_login WHERE reports_to = %s AND is_active = 1",
            (member["empid"],)
        )
        has_subordinates = cursor.fetchone()['cnt'] > 0

        team_stats.append({
            "empid": member["empid"],
            "name": member["name"],
            "email": member["emailid"],
            "role": member["role"],
            "role_name": get_role_name(member["role"]),
            "region": member["region"],
            "jobs_posted": jobs_count,
            "candidates": candidates_count,
            "assessments": assessments_count,
            "avg_score": round(avg_score, 1),
            "has_subordinates": has_subordinates
        })

    conn.close()

    return {
        "current_user": {
            "empid": target_user["empid"],
            "name": target_user["name"],
            "role": target_user["role"],
            "role_name": get_role_name(target_user["role"])
        },
        "team_members": team_stats
    }


@app.get("/api/analytics/team-performance")
async def get_team_performance(session_id: str = Cookie(None)):
    """Get team performance analytics with drill-down capability"""
    current_user = get_current_user(session_id)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Admin sees all top-level users (those who report to admin or have no manager)
    # Others see only their direct reports
    if current_user["role"] == 0:  # Admin
        cursor.execute("""
            SELECT empid, name, emailid, role, region
            FROM hr_login
            WHERE (reports_to = %s OR reports_to IS NULL OR empid != 1) AND is_active = 1
            ORDER BY role, name
        """, (current_user["empid"],))
    else:
        cursor.execute("""
            SELECT empid, name, emailid, role, region
            FROM hr_login
            WHERE reports_to = %s AND is_active = 1
            ORDER BY role, name
        """, (current_user["empid"],))

    direct_reports = cursor.fetchall()

    team_stats = []

    for member in direct_reports:
        # Get stats for this team member and their subordinates
        accessible_empids = get_accessible_empids(
            member["empid"], member["role"])

        if accessible_empids:
            empid_list = ','.join(map(str, accessible_empids))

            # Count jobs
            cursor.execute(
                f"SELECT COUNT(*) as cnt FROM jobs WHERE created_by_empid IN ({empid_list})"
            )
            jobs_count = cursor.fetchone()['cnt']

            # Count candidates
            cursor.execute(
                f"SELECT COUNT(*) as cnt FROM candidates WHERE uploaded_by_empid IN ({empid_list})"
            )
            candidates_count = cursor.fetchone()['cnt']

            # Count assessments
            cursor.execute(
                f"SELECT COUNT(*) as cnt FROM interview WHERE manager_id IN ({empid_list})"
            )
            assessments_count = cursor.fetchone()['cnt']

            # Calculate average score
            cursor.execute(f"""
                SELECT
                    COALESCE(AVG(
                        (SELECT COALESCE(SUM(score), 0) FROM answer WHERE interview_id = i.id) * 1.0 /
                        NULLIF((SELECT COUNT(*) FROM answer WHERE interview_id = i.id), 0)
                    ), 0) as avg_score
                FROM interview i
                WHERE i.manager_id IN ({empid_list}) AND i.status = 'completed'
            """)
            avg_score_data = cursor.fetchone()

            avg_score = avg_score_data['avg_score'] if avg_score_data else 0
        else:
            jobs_count = 0
            candidates_count = 0
            assessments_count = 0
            avg_score = 0

        # Check if this member has subordinates
        cursor.execute(
            "SELECT COUNT(*) as cnt FROM hr_login WHERE reports_to = %s AND is_active = 1",
            (member["empid"],)
        )
        has_subordinates = cursor.fetchone()['cnt'] > 0

        team_stats.append({
            "empid": member["empid"],
            "name": member["name"],
            "email": member["emailid"],
            "role": member["role"],
            "role_name": get_role_name(member["role"]),
            "region": member["region"],
            "jobs_posted": jobs_count,
            "candidates": candidates_count,
            "assessments": assessments_count,
            "avg_score": round(avg_score, 1),
            "has_subordinates": has_subordinates
        })

    conn.close()

    return {
        "current_user": {
            "empid": current_user["empid"],
            "name": current_user["name"],
            "role": current_user["role"],
            "role_name": get_role_name(current_user["role"])
        },
        "team_members": team_stats
    }


@app.get("/api/analytics/region-performance")
async def get_region_performance(session_id: str = Cookie(None)):
    """Get region-wise performance analytics"""
    current_user = get_current_user(session_id)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get accessible employee IDs
    accessible_empids = get_accessible_empids(
        current_user["empid"], current_user["role"])

    if current_user["role"] == 0:  # Admin sees all regions
        empid_filter = ""
    else:
        empid_list = ','.join(map(str, accessible_empids))
        empid_filter = f"WHERE uploaded_by_empid IN ({empid_list})"

    # Get region-wise stats
    cursor.execute(f"""
        SELECT
            COALESCE(c.region, 'Not Specified') as region,
            COUNT(DISTINCT c.id) as candidates,
            COALESCE(AVG(
                (SELECT COALESCE(SUM(score), 0) FROM answer
                 WHERE interview_id = i.id)
            ), 0) as avg_score
        FROM candidates c
        LEFT JOIN applications a ON c.id = a.candidate_id
        LEFT JOIN interview i ON a.id = i.application_id AND i.status = 'completed'
        {empid_filter}
        GROUP BY c.region
        ORDER BY candidates DESC
    """)
    region_stats = cursor.fetchall()

    conn.close()

    return {
        "regions": [
            {
                "region": row["region"],
                "candidates": row["candidates"],
                "avg_score": round(row["avg_score"], 1) if row["avg_score"] else 0
            }
            for row in region_stats
        ]
    }


@app.get("/api/analytics/role-distribution")
async def get_role_distribution(session_id: str = Cookie(None)):
    """Get role distribution analytics"""
    current_user = get_current_user(session_id)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get accessible employee IDs
    accessible_empids = get_accessible_empids(
        current_user["empid"], current_user["role"])

    if current_user["role"] == 0:  # Admin sees all
        cursor.execute("""
            SELECT role, COUNT(*) as count
            FROM hr_login
            WHERE is_active = 1
            GROUP BY role
            ORDER BY role
        """)
        role_stats = cursor.fetchall()
    else:
        empid_list = ','.join(map(str, accessible_empids))
        cursor.execute(f"""
            SELECT role, COUNT(*) as count
            FROM hr_login
            WHERE is_active = 1 AND empid IN ({empid_list})
            GROUP BY role
            ORDER BY role
        """)
        role_stats = cursor.fetchall()

    conn.close()

    return {
        "roles": [
            {
                "role": row["role"],
                "role_name": get_role_name(row["role"]),
                "count": row["count"]
            }
            for row in role_stats
        ]
    }

# --- WebSocket Manager ---


class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def send_personal_message(self, message: str, websocket: WebSocket):
        await websocket.send_text(message)

    async def broadcast(self, message: str):
        for connection in self.active_connections:
            await connection.send_text(message)


manager = ConnectionManager()

# --- Routes ---

# Jobs Management API


@app.post("/api/jobs/parse-jd")
async def parse_job_description(file: UploadFile = File(...)):
    """Parse job description from uploaded PDF or DOCX file"""
    from jd_parser import JDParserService
    import secrets
    
    # Validate file format - only PDF and DOCX
    allowed_extensions = ['.pdf', '.docx']
    file_extension = os.path.splitext(file.filename)[1].lower()
    
    if file_extension not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail="Only PDF and DOCX files are accepted for job description upload"
        )
    
    file_path = None
    try:
        # Generate unique filename
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        random_str = secrets.token_hex(4)
        filename = f"jd_{random_str}_{timestamp}{file_extension}"
        file_path = os.path.join(UPLOADS_DIR, filename)
        
        # Save uploaded file (async read, sync write in thread)
        content = await file.read()
        
        # Write file in thread pool to avoid blocking
        def write_file():
            with open(file_path, "wb") as f:
                f.write(content)
        
        await asyncio.to_thread(write_file)
        
        # Parse JD file in thread pool to avoid blocking event loop
        def parse_file():
            parser = JDParserService()
            return parser.parse_jd_file(file_path)
        
        parsed_data = await asyncio.to_thread(parse_file)
        
        # Clean up uploaded file after parsing (in thread pool)
        def cleanup_file():
            try:
                if file_path and os.path.exists(file_path):
                    os.remove(file_path)
            except:
                pass
        
        await asyncio.to_thread(cleanup_file)
        
        return {
            "status": "success",
            "data": {
                "title": parsed_data.get('title', ''),
                "location": parsed_data.get('location', ''),
                "job_type": parsed_data.get('job_type', 'Full-Time'),
                "experience_required": parsed_data.get('experience_required', ''),
                "description": parsed_data.get('description', '')
            }
        }
        
    except Exception as e:
        # Clean up file on error (in thread pool)
        if file_path:
            def cleanup_on_error():
                try:
                    if os.path.exists(file_path):
                        os.remove(file_path)
                except:
                    pass
            asyncio.create_task(asyncio.to_thread(cleanup_on_error))
        
        print(f"Error parsing JD file: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to parse job description: {str(e)}"
        )


@app.post("/api/jobs")
async def create_job(job: JobCreate, session_id: str = Cookie(None)):
    """Create a new job posting"""
    current_user = get_current_user(session_id)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute('''
        INSERT INTO jobs (title, location, job_type, experience_required, description, is_active, created_by_empid, region)
        VALUES (%s, %s, %s, %s, %s, 1, %s, %s)
    ''', (job.title, job.location, job.job_type, job.experience_required, job.description,
          current_user["empid"], current_user["region"]))

    job_id = cursor.lastrowid
    conn.commit()

    # Fetch the created job
    cursor.execute('SELECT * FROM jobs WHERE id = %s', (job_id,))
    created_job = cursor.fetchone()
    conn.close()

    return {
        "id": created_job['id'],
        "title": created_job['title'],
        "location": created_job['location'],
        "job_type": created_job['job_type'],
        "experience_required": created_job['experience_required'],
        "description": created_job['description'],
        "is_active": bool(created_job['is_active']),
        "created_at": created_job['created_at'],
        "created_by_empid": created_job['created_by_empid']
    }

#changing here 
@app.get("/api/jobs")
async def get_jobs(active_only: bool = True, session_id: str = Cookie(None)):
    """Get all jobs with applicant counts - visible to all authenticated users"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # If active_only=true, show only active jobs
    # If active_only=false, show all jobs (active and inactive)
    # Jobs are visible to ALL authenticated users regardless of hierarchy
    if not active_only:
        # Admin/HR view - requires authentication but shows ALL jobs
        current_user = get_current_user(session_id)
        where_clause = ''  # No filtering - all users see all jobs
    else:
        # Public view or filtered view - only show active jobs
        where_clause = 'WHERE j.is_active = 1'

    query = f'''
        SELECT
            j.id, j.title, j.location, j.job_type, j.experience_required,
            j.description, j.created_by_empid, j.region, j.created_at, j.is_active,
            COUNT(DISTINCT a.id) as applicant_count
        FROM jobs j
        LEFT JOIN applications a ON j.id = a.job_id
        {where_clause}
        GROUP BY j.id, j.title, j.location, j.job_type, j.experience_required,
                 j.description, j.created_by_empid, j.region, j.created_at, j.is_active
        ORDER BY j.created_at DESC
    '''

    cursor.execute(query)
    jobs = cursor.fetchall()
    conn.close()

    return {
        "jobs": [
            {
                "id": job['id'],
                "title": job['title'],
                "location": job['location'],
                "job_type": job['job_type'],
                "experience_required": job['experience_required'],
                "description": job['description'],
                "is_active": bool(job['is_active']),
                "created_at": job['created_at'],
                "applicant_count": job['applicant_count'],
                "created_by_empid": job['created_by_empid']
            }
            for job in jobs
        ]
    }

#change new
@app.get("/api/jobs/{job_id}")
async def get_job(job_id: int):
    """Get job details with applicants"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute('SELECT * FROM jobs WHERE id = %s', (job_id,))
    job = cursor.fetchone()
    if not job:
        conn.close()
        raise HTTPException(status_code=404, detail="Job not found")

    # Get applicants for this job
    cursor.execute('''
        SELECT
            a.id as application_id,
            a.match_score,
            a.status,
            a.applied_at,
            c.id as candidate_id,
            c.name,
            c.email
        FROM applications a
        JOIN candidates c ON a.candidate_id = c.id
        WHERE a.job_id = %s
        ORDER BY a.match_score DESC, a.applied_at DESC
    ''', (job_id,))
    applicants = cursor.fetchall()

    conn.close()

    return {
        "id": job['id'],
        "title": job['title'],
        "location": job['location'],
        "job_type": job['job_type'],
        "experience_required": job['experience_required'],
        "description": job['description'],
        "is_active": bool(job['is_active']),
        "created_at": job['created_at'],
        "applicants": [
            {
                "application_id": app['application_id'],
                "candidate_id": app['candidate_id'],
                "name": app['name'],
                "email": app['email'],
                "match_score": app['match_score'],
                "status": app['status'],
                "applied_at": app['applied_at']
            }
            for app in applicants
        ]
    }


@app.put("/api/jobs/{job_id}")
async def update_job(job_id: int, job_update: JobUpdate):
    """Update job details"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Check if job exists
    cursor.execute('SELECT * FROM jobs WHERE id = %s', (job_id,))
    existing = cursor.fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Job not found")

    # Build update query dynamically
    updates = []
    values = []

    if job_update.title is not None:
        updates.append('title = %s')
        values.append(job_update.title)
    if job_update.location is not None:
        updates.append('location = %s')
        values.append(job_update.location)
    if job_update.job_type is not None:
        updates.append('job_type = %s')
        values.append(job_update.job_type)
    if job_update.experience_required is not None:
        updates.append('experience_required = %s')
        values.append(job_update.experience_required)
    if job_update.description is not None:
        updates.append('description = %s')
        values.append(job_update.description)
    if job_update.is_active is not None:
        updates.append('is_active = %s')
        values.append(1 if job_update.is_active else 0)

    if updates:
        values.append(job_id)
        query = f"UPDATE jobs SET {', '.join(updates)} WHERE id = %s"
        cursor.execute(query, values)
        conn.commit()

    # Fetch updated job
    cursor.execute('SELECT * FROM jobs WHERE id = %s', (job_id,))
    updated_job = cursor.fetchone()
    conn.close()

    return {
        "id": updated_job['id'],
        "title": updated_job['title'],
        "location": updated_job['location'],
        "job_type": updated_job['job_type'],
        "experience_required": updated_job['experience_required'],
        "description": updated_job['description'],
        "is_active": bool(updated_job['is_active']),
        "created_at": updated_job['created_at']
    }


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: int, permanent: bool = False):
    """Delete a job permanently or mark as inactive"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if permanent:
        # Permanent delete - remove from database
        # First check if there are applications
        cursor.execute(
            'SELECT COUNT(*) as cnt FROM applications WHERE job_id = %s', (job_id,)
        )
        app_count = cursor.fetchone()['cnt']

        if app_count > 0:
            conn.close()
            raise HTTPException(
                status_code=400,
                detail=f"Cannot permanently delete job with {app_count} applications. Mark as inactive instead."
            )

        cursor.execute('DELETE FROM jobs WHERE id = %s', (job_id,))
        message = "Job permanently deleted"
    else:
        # Soft delete - just mark as inactive
        cursor.execute(
            'UPDATE jobs SET is_active = 0 WHERE id = %s', (job_id,))
        message = "Job marked as inactive"

    if cursor.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="Job not found")

    conn.commit()
    conn.close()

    return {"status": "deleted", "message": message}

# Applications API

#change new
@app.post("/api/applications")
async def submit_application(
    job_id: int = Form(...),
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    email: Optional[str] = Form(None),
    session_id: str = Cookie(None)
):
    """Submit job application with resume upload - PUBLIC endpoint, no authentication required"""
    # Try to get current user if logged in, but don't require it
    current_user = None
    try:
        if session_id and session_id in sessions:
            current_user = get_current_user(session_id)
    except:
        pass  # Not logged in, that's okay for public applications

    import hashlib
    from resume_parser import ResumeParserService
    from ats_service import ATSService

    # Validate file format
    allowed_extensions = ['.pdf', '.docx', '.doc']
    file_extension = os.path.splitext(file.filename)[1].lower()

    if file_extension not in allowed_extensions:
        raise HTTPException(status_code=400,
                            detail="Only PDF and DOCX files are accepted")

    # Check if job exists
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        'SELECT * FROM jobs WHERE id = %s AND is_active = 1', (job_id,))
    job = cursor.fetchone()
    if not job:
        conn.close()
        raise HTTPException(
            status_code=404,
            detail="Job not found or inactive")

    file_path = None
    try:
        # Generate unique filename using timestamp and random string
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        random_str = secrets.token_hex(4)
        filename = f"{random_str}_{timestamp}{file_extension}"
        #file_path = f"data/uploads/{filename}"
        file_path = os.path.join(UPLOADS_DIR, filename)
        
        # Save file (async read, sync write in thread pool)
        content = await file.read()
        
        # Write file in thread pool to avoid blocking
        def write_file():
            with open(file_path, "wb") as f:
                f.write(content)
        
        await asyncio.to_thread(write_file)

        # Parse resume in thread pool to avoid blocking event loop
        def parse_resume():
            parser = ResumeParserService()
            return parser.parse_resume_file(file_path)
        
        parsed_data = await asyncio.to_thread(parse_resume)

        # Extract name and email from parsed resume (use form values as fallback)
        candidate_name = parsed_data.get('name') or name
        candidate_email = parsed_data.get('email') or email

        # Validate that we have name and email
        if not candidate_name or not candidate_email:
            conn.close()
            # Clean up uploaded file in thread pool
            def cleanup_file():
                try:
                    if file_path and os.path.exists(file_path):
                        os.remove(file_path)
                except:
                    pass
            asyncio.create_task(asyncio.to_thread(cleanup_file))
            raise HTTPException(
                status_code=400,
                detail="Could not extract name and email from resume. Please ensure the resume contains contact information."
            )

        # Check if candidate exists
        cursor.execute(
            'SELECT * FROM candidates WHERE email = %s', (candidate_email,)
        )
        existing_candidate = cursor.fetchone()

        if existing_candidate:
            candidate_id = existing_candidate['id']
            # Update candidate data
            cursor.execute('''
                UPDATE candidates
                SET name = %s, phone = %s, resume_path = %s, resume_text = %s,
                    skills = %s, experience_years = %s, education = %s, work_history = %s
                WHERE id = %s
            ''', (
                candidate_name,
                parsed_data.get('phone', ''),
                file_path,
                parsed_data.get('resume_text', ''),
                json.dumps(parsed_data.get('skills', [])),
                parsed_data.get('experience_years', 0),
                json.dumps(parsed_data.get('education', [])),
                json.dumps(parsed_data.get('work_history', [])),
                candidate_id
            ))
        else:
            # Create new candidate - track who uploaded it (if logged in, otherwise NULL)
            uploaded_by = current_user["empid"] if current_user else None
            region = current_user["region"] if current_user else None

            cursor.execute('''
                INSERT INTO candidates
                (name, email, phone, resume_path, resume_text, skills, experience_years, education, work_history, uploaded_by_empid, region)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ''', (
                candidate_name,
                candidate_email,
                parsed_data.get('phone', ''),
                file_path,
                parsed_data.get('resume_text', ''),
                json.dumps(parsed_data.get('skills', [])),
                parsed_data.get('experience_years', 0),
                json.dumps(parsed_data.get('education', [])),
                json.dumps(parsed_data.get('work_history', [])),
                uploaded_by,  # NULL if public application
                region
            ))
            candidate_id = cursor.lastrowid

        conn.commit()

        # Calculate ATS match score in thread pool to avoid blocking
        def calculate_ats_score():
            ats = ATSService()
            return ats.calculate_match_score(parsed_data, job['description'])
        
        match_result = await asyncio.to_thread(calculate_ats_score)

        # Determine status based on score
        resume_threshold = int(os.getenv('RESUME_THRESHOLD', 50))
        print(resume_threshold)
        #status = 'qualified' if match_result['score'] >= 50 else 'rejected'
        status = 'qualified' if match_result['score'] >= resume_threshold else 'rejected'
        # Create application - track manager (if logged in, otherwise NULL)
        manager_id = current_user["empid"] if current_user else None

        cursor.execute('''
            INSERT INTO applications (candidate_id, job_id, match_score, match_explanation, status, manager_id)
            VALUES (%s, %s, %s, %s, %s, %s)
        ''', (
            candidate_id,
            job_id,
            match_result['score'],
            match_result['explanation'],
            status,
            manager_id  # NULL if public application
        ))
        application_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return {
            "application_id": application_id,
            "candidate_id": candidate_id,
            "match_score": match_result['score'],
            "match_explanation": match_result['explanation'],
            "strengths": match_result.get('strengths', []),
            "gaps": match_result.get('gaps', []),
            "status": status,
            "next_step": "assessment" if status == 'qualified' else "rejected"
        }

    except Exception as e:
        if conn:
            conn.close()
        # Clean up uploaded file on error (in thread pool, non-blocking)
        if file_path:
            def cleanup_on_error():
                try:
                    if os.path.exists(file_path):
                        os.remove(file_path)
                except:
                    pass
            asyncio.create_task(asyncio.to_thread(cleanup_on_error))
        
        print(f"Error processing application: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to process application: {str(e)}")


@app.get("/api/applications/{application_id}")
async def get_application(application_id: int):
    """Get application details"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute('''
        SELECT a.*, c.name, c.email, c.phone, c.skills, c.experience_years, c.education, c.work_history,
               j.title as job_title
        FROM applications a
        JOIN candidates c ON a.candidate_id = c.id
        JOIN jobs j ON a.job_id = j.id
        WHERE a.id = %s
    ''', (application_id,))
    application = cursor.fetchone()

    if not application:
        conn.close()
        raise HTTPException(status_code=404, detail="Application not found")

    conn.close()

    return {
        "id": application['id'],
        "candidate": {
            "id": application['candidate_id'],
            "name": application['name'],
            "email": application['email'],
            "phone": application['phone'],
            "skills": json.loads(application['skills']) if application['skills'] else [],
            "experience_years": application['experience_years'],
            "education": json.loads(application['education']) if application['education'] else [],
            "work_history": json.loads(application['work_history']) if application['work_history'] else []
        },
        "job": {
            "id": application['job_id'],
            "title": application['job_title']
        },
        "match_score": application['match_score'],
        "match_explanation": application['match_explanation'],
        "status": application['status'],
        "applied_at": application['applied_at']
    }


@app.get("/api/applications/{application_id}/match-result")
async def get_match_result(application_id: int):
    """Get match result for application"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute('''
        SELECT a.*, c.name, j.title as job_title, j.description
        FROM applications a
        JOIN candidates c ON a.candidate_id = c.id
        JOIN jobs j ON a.job_id = j.id
        WHERE a.id = %s
    ''', (application_id,))
    application = cursor.fetchone()

    if not application:
        conn.close()
        raise HTTPException(status_code=404, detail="Application not found")

    conn.close()

    return {
        "application_id": application['id'],
        "candidate_name": application['name'],
        "job_title": application['job_title'],
        "match_score": application['match_score'],
        "match_explanation": application['match_explanation'],
        "status": application['status']
    }

#changed here
@app.get("/api/metrics/overview")
async def get_metrics_overview(
    range: str = "30d",
    session_id: str = Cookie(None)):
    """Get dashboard KPI metrics filtered by user hierarchy"""
    current_user = get_current_user(session_id)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get accessible employee IDs based on hierarchy
    accessible_empids = get_accessible_empids(
        current_user["empid"], current_user["role"])

    # Build WHERE clause for filtering
    if current_user["role"] == 0:  # Admin sees everything
        jobs_filter = "WHERE is_active = 1"
        candidates_filter = ""
        interviews_filter = "WHERE i.status = 'completed'"
    else:
        # Filter by accessible managers
        empid_list = ','.join(map(str, accessible_empids))
        # Jobs: All users see all active jobs (no hierarchy filter)
        jobs_filter = f"WHERE is_active = 1"
        # Candidates: Check both uploaded_by_empid AND application manager_id
        candidates_filter = f"""WHERE id IN (
            SELECT DISTINCT c.id FROM candidates c
            LEFT JOIN applications a ON c.id = a.candidate_id
            WHERE c.uploaded_by_empid IN ({empid_list}) OR a.manager_id IN ({empid_list})
        )"""
        interviews_filter = f"WHERE i.status = 'completed' AND i.manager_id IN ({empid_list})"

    # Count total jobs (all active jobs visible to all users)
    cursor.execute(f"SELECT COUNT(*) as cnt FROM jobs {jobs_filter}")
    total_jobs = cursor.fetchone()['cnt']

    # Count total candidates (uploaded by user OR managed by user)
    cursor.execute(f"SELECT COUNT(*) as cnt FROM candidates {candidates_filter}")
    total_candidates = cursor.fetchone()['cnt']

    # Count completed assessments
    cursor.execute(
        f"SELECT COUNT(*) as cnt FROM interview i {interviews_filter}"
    )
    completed = cursor.fetchone()['cnt']

    # Calculate average score using same algorithm as assessment page
    # Get all interviews with their answer scores
    cursor.execute(f"""
        SELECT
            i.id,
            (SELECT COALESCE(SUM(score), 0) FROM answer WHERE interview_id = i.id) as calculated_score,
            (SELECT COUNT(*) FROM answer WHERE interview_id = i.id) as answer_count
        FROM interview i
        {interviews_filter}
    """)
    interviews = cursor.fetchall()

    total_score = 0
    total_max_score = 0

    for interview in interviews:
        actual_score = float(interview['calculated_score']) if interview['calculated_score'] and interview['calculated_score'] > 0 else 0.0
        max_score = float(interview['answer_count']) * 5.0 if interview['answer_count'] and interview['answer_count'] > 0 else 5.0
        total_score += actual_score
        total_max_score += max_score

    avg_score = (
        float(total_score) /
        float(total_max_score) *
        5.0) if total_max_score > 0 else 0.0

    conn.close()

    return {
        "totalJobs": total_jobs,
        "totalCandidates": total_candidates,
        "completedAssessments": completed,
        "avgScore": round(avg_score, 2),
        "interviewsToday": 2,
        "deltas": {"totalCandidates": 0.12, "avgScore": 0.05},
        "user": {
            "name": current_user["name"],
            "role": get_role_name(current_user["role"]),
            "region": current_user["region"]
        }
    }


@app.get("/api/candidates")
async def get_candidates(
    page: int = 1,
    limit: int = 20,
    status: str = "all",
    search: str = "",
    session_id: str = Cookie(None)):
    """Get paginated candidates list with application data filtered by user hierarchy"""
    current_user = get_current_user(session_id)
    print("printing currentUser from backend",current_user)
    if session_id:
        print("printing session_id", session_id)
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    offset = (page - 1) * limit

    # Get accessible employee IDs based on hierarchy
    accessible_empids = get_accessible_empids(
        current_user["empid"], current_user["role"])

    # Build WHERE clause for filtering
    # Filter candidates by who uploaded them OR by application manager_id
    if current_user["role"] == 0:  # Admin sees everything
        hierarchy_filter = ""
        count_filter = "WHERE 1=1"
    else:
        # Filter by accessible managers - check both uploaded_by_empid AND application manager_id
        empid_list = ','.join(map(str, accessible_empids))
        # Since we're using subqueries, we need to check manager_id in the WHERE clause differently
        hierarchy_filter = f"""AND (
            c.uploaded_by_empid IN ({empid_list}) 
            OR EXISTS (
                SELECT 1 FROM applications a2 
                WHERE a2.candidate_id = c.id 
                AND a2.manager_id IN ({empid_list})
            )
        )"""
        count_filter = f"""WHERE id IN (
            SELECT DISTINCT c2.id FROM candidates c2
            LEFT JOIN applications a2 ON c2.id = a2.candidate_id
            WHERE c2.uploaded_by_empid IN ({empid_list}) 
            OR (a2.manager_id IS NOT NULL AND a2.manager_id IN ({empid_list}))
        )"""

    # --- FIX 1: Corrected SQL Query ---
    # Using subqueries instead of ANY_VALUE() for compatibility with older MySQL/MariaDB
    # We also use placeholders (%s) for security
    query = f"""
        SELECT
            c.id,
            c.name,
            c.email,
            c.phone,
            c.experience_years,
            c.created_at as createdAt,
            c.uploaded_by_empid,
            (SELECT j2.title FROM applications a2 
             LEFT JOIN jobs j2 ON a2.job_id = j2.id 
             WHERE a2.candidate_id = c.id 
             ORDER BY a2.applied_at DESC LIMIT 1) as appliedRole,
            (SELECT a2.match_score FROM applications a2 
             WHERE a2.candidate_id = c.id 
             ORDER BY a2.applied_at DESC LIMIT 1) as overallScore,
            (SELECT a2.status FROM applications a2 
             WHERE a2.candidate_id = c.id 
             ORDER BY a2.applied_at DESC LIMIT 1) as application_status,
            (SELECT a2.applied_at FROM applications a2 
             WHERE a2.candidate_id = c.id 
             ORDER BY a2.applied_at DESC LIMIT 1) as applied_at,
            (SELECT a2.id FROM applications a2 
             WHERE a2.candidate_id = c.id 
             ORDER BY a2.applied_at DESC LIMIT 1) as application_id,
            (SELECT i2.status FROM applications a2 
             LEFT JOIN interview i2 ON a2.id = i2.application_id 
             WHERE a2.candidate_id = c.id 
             ORDER BY a2.applied_at DESC LIMIT 1) as interview_status,
            (SELECT i2.id FROM applications a2 
             LEFT JOIN interview i2 ON a2.id = i2.application_id 
             WHERE a2.candidate_id = c.id 
             ORDER BY a2.applied_at DESC LIMIT 1) as interview_id
        FROM candidates c
        WHERE 1=1 {hierarchy_filter}
    """

    # --- FIX 2: Securely add search clause and execute ---
    params = []
    if search:
        query += " AND (c.name LIKE %s OR c.email LIKE %s)"
        # Add the search parameters to the list
        params.append(f'%{search}%')
        params.append(f'%{search}%')

    query += " ORDER BY c.created_at DESC LIMIT %s OFFSET %s"
    # Add pagination parameters to the list
    params.append(limit)
    params.append(offset)

    # Execute the query with the parameter list
    cursor.execute(query, params)
    candidates = cursor.fetchall()
    
    # The count query also needs to be secured if it uses dynamic filters
    # In this case, it doesn't take user input directly, so it's okay, but good to be aware of.
    cursor.execute(f"SELECT COUNT(*) as cnt FROM candidates {count_filter}")
    total = cursor.fetchone()['cnt']

    conn.close()

    # Determine dynamic status (this part of the logic is fine)
    items = []
    for c in candidates:
        # Determine status based on application and interview
        if c['interview_status'] == 'completed':
            current_status = 'completed'
        elif c['interview_status'] in ['in_progress', 'started']:
            current_status = 'in_progress'
        elif c['application_status'] == 'qualified':
            current_status = 'passed'
        elif c['application_status'] == 'rejected':
            current_status = 'rejected'
        else:
            current_status = 'pending'

        items.append({
            "id": c['id'],
            "name": c['name'],
            "email": c['email'],
            "phone": c['phone'] or '',
            "appliedRole": c['appliedRole'] or 'N/A',
            "createdAt": c['createdAt'],
            "overallScore": c['overallScore'] or 0,
            "status": current_status, # Use the new variable name
            "applicationId": c['application_id'],
            "interviewId": c['interview_id']
        })

    return {
        "items": items,
        "page": page,
        "limit": limit,
        "total": total
    }

@app.get("/api/candidates/{candidate_id}")
async def get_candidate_profile(candidate_id: int):
    """Get full candidate profile with resume data"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute('SELECT * FROM candidates WHERE id = %s', (candidate_id,))
    candidate = cursor.fetchone()
    if not candidate:
        conn.close()
        raise HTTPException(status_code=404, detail="Candidate not found")

    # Get applications for this candidate
    cursor.execute('''
        SELECT a.*, j.title as job_title
        FROM applications a
        JOIN jobs j ON a.job_id = j.id
        WHERE a.candidate_id = %s
        ORDER BY a.applied_at DESC
    ''', (candidate_id,))
    applications = cursor.fetchall()

    # Get interviews for this candidate
    cursor.execute('''
        SELECT * FROM interview WHERE candidate_email = %s
        ORDER BY started_at DESC
    ''', (candidate['email'],))
    interviews = cursor.fetchall()

    conn.close()

    return {
        "id": candidate['id'],
        "name": candidate['name'],
        "email": candidate['email'],
        "phone": candidate['phone'],
        "skills": json.loads(candidate['skills']) if candidate['skills'] else [],
        "experience_years": candidate['experience_years'],
        "education": json.loads(candidate['education']) if candidate['education'] else [],
        "work_history": json.loads(candidate['work_history']) if candidate['work_history'] else [],
        "created_at": candidate['created_at'],
        "applications": [
            {
                "id": app['id'],
                "job_title": app['job_title'],
                "match_score": app['match_score'],
                "status": app['status'],
                "applied_at": app['applied_at']
            }
            for app in applications
        ],
        "interviews": [
            {
                "id": interview['id'],
                "status": interview['status'],
                "total_score": interview['total_score'],
                "started_at": interview['started_at']
            }
            for interview in interviews
        ]
    }


@app.get("/api/assessments")
async def get_assessments(
    page: int = 1,
    limit: int = 20,
    status: str = "all",
    session_id: str = Cookie(None)):
    """Get paginated assessments list filtered by user hierarchy"""
    current_user = get_current_user(session_id)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    offset = (page - 1) * limit

    # Get accessible employee IDs based on hierarchy
    accessible_empids = get_accessible_empids(
        current_user["empid"], current_user["role"])

    # Build WHERE clause for filtering
    if current_user["role"] == 0:  # Admin sees everything
        where_clause = ""
        count_where = ""
    else:
        # Filter by accessible managers
        empid_list = ','.join(map(str, accessible_empids))
        where_clause = f"WHERE i.manager_id IN ({empid_list})"
        count_where = f"WHERE manager_id IN ({empid_list})"

    # Get interviews with candidate name from candidates table (not interview table)
    query = f"""
        SELECT
            i.id,
            i.status as interview_status,
            i.started_at as createdAt,
            i.total_score as total_score,
            i.application_id,
            i.manager_id,
            a.match_score,
            a.candidate_id,
            c.name as candidate_name,
            c.email as candidate_email,
            c.region as candidate_region,
            j.title as jobTitle,
            j.location as job_location,
            j.region as job_region,
            j.job_type as job_type,
            (SELECT COUNT(*) FROM answer WHERE interview_id = i.id AND recording_path IS NOT NULL) as hasRecordings,
            (SELECT COALESCE(SUM(score), 0) FROM answer WHERE interview_id = i.id) as calculated_score,
            (SELECT COUNT(*) FROM answer WHERE interview_id = i.id) as answer_count
        FROM interview i
        LEFT JOIN applications a ON i.application_id = a.id
        LEFT JOIN candidates c ON a.candidate_id = c.id
        LEFT JOIN jobs j ON a.job_id = j.id
        {where_clause}
        ORDER BY i.started_at DESC
        LIMIT %s OFFSET %s
    """

    cursor.execute(query, (limit, offset))
    interviews = cursor.fetchall()
    cursor.execute(f"SELECT COUNT(*) as cnt FROM interview {count_where}")
    total = cursor.fetchone()['cnt']

    conn.close()

    items = []
    for i in interviews:
        # Determine dynamic status
        if i['interview_status'] == 'completed':
            status = 'completed'
        elif i['interview_status'] in ['in_progress', 'started']:
            status = 'in_progress'
        else:
            status = 'passed'  # If interview exists but not started, they passed ATS

        # Use calculated score from answers, fallback to total_score
        actual_score = i['calculated_score'] if i['calculated_score'] > 0 else (
            i['total_score'] or 0.0)
        max_score = i['answer_count'] * 5.0 if i['answer_count'] > 0 else 5.0

        items.append({
            "id": i['id'],
            "candidate": {
                "id": i['candidate_id'] or i['id'],
                "name": i['candidate_name'] or 'Unknown',
                "region": i['candidate_region'] or 'Not Specified'
            },
            "jobTitle": i['jobTitle'] or 'N/A',
            "jobLocation": i['job_location'] or 'Not Specified',
            "jobDepartment": i['job_type'] or i['job_region'] or 'Not Specified',  # Use job_type as department, fallback to job_region
            "jobRegion": i['job_region'] or 'Not Specified',
            "matchScore": i['match_score'] or 0.0,
            "score": actual_score,
            "maxScore": max_score,
            "status": status,
            "createdAt": i['createdAt'],
            "hasRecordings": bool(i['hasRecordings'])
        })

    return {
        "items": items,
        "page": page,
        "limit": limit,
        "total": total
    }


@app.get("/api/assessments/{assessment_id}")
async def get_assessment_detail(assessment_id: int):
    """Get detailed assessment data for report page"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get interview with application and job data
    cursor.execute("""
        SELECT
            i.*,
            a.match_score,
            a.match_explanation,
            j.title as job_title,
            c.name as candidate_name,
            c.email as candidate_email,
            c.phone as candidate_phone
        FROM interview i
        LEFT JOIN applications a ON i.application_id = a.id
        LEFT JOIN jobs j ON a.job_id = j.id
        LEFT JOIN candidates c ON a.candidate_id = c.id
        WHERE i.id = %s
    """, (assessment_id,))
    interview = cursor.fetchone()

    if not interview:
        conn.close()
        raise HTTPException(status_code=404, detail="Assessment not found")

    # Get questions with answers and transcripts
    cursor.execute("""
        SELECT
            q.id as question_id,
            q.seq,
            q.text as question_text,
            a.id as answer_id,
            a.recording_path,
            a.cropped_recording_path,
            a.score as answer_score,
            a.verdict,
            a.auto_score_breakdown
        FROM question q
        LEFT JOIN answer a ON q.id = a.question_id
        WHERE q.interview_id = %s
        ORDER BY q.seq
    """, (assessment_id,))
    questions = cursor.fetchall()

    # Get proctoring events
    cursor.execute("""
        SELECT * FROM proctor_event
        WHERE interview_id = %s
        ORDER BY timestamp
    """, (assessment_id,))
    proctor_events = cursor.fetchall()

    # Calculate metrics from answers
    total_score = 0
    max_score = 0
    good_count = 0
    average_count = 0
    below_count = 0

    answers_list = []
    for q in questions:
        score = float(q['answer_score']) if q['answer_score'] else 0.0
        max_q_score = 5.0
        max_score += max_q_score
        total_score +=  score

        score_percent = (score / max_q_score * 100) if max_q_score > 0 else     0

        if score_percent >= 80:
            good_count += 1
        elif score_percent >= 40:
            average_count += 1
        else:
            below_count += 1
        # Get transcript for this answer
        transcript_segments = []
        if q['answer_id']:
            cursor.execute("""
                SELECT timestamp, text, is_final
                FROM transcript_chunk
                WHERE answer_id = %s
                ORDER BY timestamp
            """, (q['answer_id'],))
            transcript_data = cursor.fetchall()
            transcript_segments = [dict(t) for t in transcript_data]

        answers_list.append({
            "id": f"a{q['seq']}",
            "question": q['question_text'] or '',
            "type": "video",
            "mediaId": q['recording_path'],
            "scorePercent": score_percent,
            "score": score,
            "verdict": q['verdict'] or '',
            "transcriptSegments": transcript_segments
        })

    conn.close()

    overall_score = total_score
    overall_score_percent = (
        total_score /
        max_score *
        100) if max_score > 0 else 0

    # Build topic breakdown (mock for now - would need to parse auto_score_breakdown)
    topic_breakdown = []

    # Parse feedback from notes field
    feedback_data = {}
    if interview['notes']:
        try:
            feedback_data = json.loads(interview['notes'])
        except:
            feedback_data = {
                'overall_feedback': interview['notes'],
                'detailed_feedback': interview['notes']
            }

    # Get topic breakdown from feedback data
    topic_breakdown = feedback_data.get('topics', [])

    return {
        "id": assessment_id,
        "candidate": {
            "id": assessment_id,
            "name": interview['candidate_name'] or interview['candidate_name'] or "Unknown",
            "email": interview['candidate_email'] or interview['candidate_email'] or "N/A",
            "phone": interview['candidate_phone'] or "N/A",
            "position": interview['job_title'] or "N/A"
        },
        "overallScorePercent": round(overall_score_percent, 1),
        "overallScore": round(overall_score, 1),
        "maxScore": round(max_score, 1),
        "topicBreakdown": topic_breakdown,
        "metrics": {
            "good": good_count,
            "average": average_count,
            "below": below_count,
            "warnings": len(proctor_events)
        },
        "feedback": {
            "aiOverall": feedback_data.get('overall_feedback', "Assessment feedback not yet generated."),
            "detailed": feedback_data.get('detailed_feedback', "Detailed feedback not yet generated."),
            "keyStrengths": feedback_data.get('key_strengths', []),
            "areasForImprovement": feedback_data.get('areas_for_improvement', []),
            "confidenceLevel": feedback_data.get('confidence_level', 'N/A'),
            "communicationQuality": feedback_data.get('communication_quality', 'N/A'),
            "suitabilityScore": feedback_data.get('suitability_score', overall_score_percent)
        },
        "answers": answers_list,
        "proctoring": [
            {
                "id": e['id'],
                "timestamp": e['timestamp'],
                "eventType": e['event_type'],
                "confidence": e['confidence'],
                "framePath": e['frame_path'],
                "notes": e['notes']
            }
            for e in proctor_events
        ]
    }


def recompute_assessment_background(assessment_id: int):
    """Background task to recompute assessment scores"""
    from answer_evaluator import AnswerEvaluator
    import json

    print(f"?? Starting background recomputation for assessment {assessment_id}")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        # Get all answers with questions and transcripts
        cursor.execute("""
            SELECT
                a.id as answer_id,
                q.id as question_id,
                q.text as question,
                q.seq
            FROM answer a
            JOIN question q ON a.question_id = q.id
            WHERE a.interview_id = %s
            ORDER BY q.seq
        """, (assessment_id,))
        answers = cursor.fetchall()

        if not answers:
            print(f" No answers found for assessment {assessment_id}")
            conn.close()
            return

        evaluator = AnswerEvaluator()

        # Re-evaluate each answer
        for ans in answers:
            # Get transcript
            cursor.execute("""
                SELECT text FROM transcript_chunk
                WHERE answer_id = %s AND is_final = 1
                ORDER BY timestamp
            """, (ans['answer_id'],))
            transcripts = cursor.fetchall()

            answer_text = ' '.join([t['text'] for t in transcripts])

            if answer_text and len(answer_text) >= 5:
                # Evaluate
                evaluation = evaluator.evaluate_answer(
                    question=ans['question'],
                    answer_text=answer_text
                )

                # Update answer
                cursor.execute("""
                    UPDATE answer
                    SET score = %s, verdict = %s, auto_score_breakdown = %s
                    WHERE id = %s
                """, (
                    evaluation['score'],
                    evaluation['verdict'],
                    json.dumps({
                        'strengths': evaluation['strengths'],
                        'weaknesses': evaluation['weaknesses']
                    }),
                    ans['answer_id']
                ))

        # Compute overall score
        cursor.execute("""
            SELECT score FROM answer WHERE interview_id = %s AND score IS NOT NULL
        """, (assessment_id,))
        all_scores = cursor.fetchall()

        if all_scores:
            scores = [s['score'] for s in all_scores]
            overall_score = sum(scores) / len(scores)
            overall_score_percent = (overall_score / 10) * 100

            # Update interview
            cursor.execute("""
                UPDATE interview
                SET total_score = %s, status = 'completed'
                WHERE id = %s
            """, (overall_score, assessment_id))

        conn.commit()
        print(f" Background recomputation completed for assessment {assessment_id}")

    except Exception as e:
        print(f" Background recomputation error for assessment {assessment_id}: {e}")
        import traceback
        traceback.print_exc()
        conn.rollback()
    finally:
        conn.close()


@app.post("/api/assessments/{assessment_id}/recompute")
async def recompute_assessment(
    assessment_id: int,
    background_tasks: BackgroundTasks):
    """Recompute assessment scores and feedback (async)"""

    # Quick check if assessment exists
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        "SELECT id, status FROM interview WHERE id = %s", (assessment_id,)
    )
    interview = cursor.fetchone()

    conn.close()

    if not interview:
        raise HTTPException(status_code=404, detail="Assessment not found")

    # Add background task for recomputation
    background_tasks.add_task(recompute_assessment_background, assessment_id)

    return {
        "status": "processing",
        "message": "Assessment recomputation started in background",
        "assessment_id": assessment_id
    }


@app.delete("/api/assessments/{assessment_id}")
async def delete_assessment(assessment_id: int):
    """Delete an assessment and optionally the candidate"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get interview details
    cursor.execute(
        "SELECT application_id FROM interview WHERE id = %s", (assessment_id,)
    )
    interview = cursor.fetchone()

    if not interview:
        conn.close()
        raise HTTPException(status_code=404, detail="Assessment not found")

    try:
        # Delete transcript chunks for this interview
        cursor.execute("""
            DELETE FROM transcript_chunk
            WHERE answer_id IN (
                SELECT id FROM answer WHERE interview_id = %s
            )
        """, (assessment_id,))

        # Delete answers
        cursor.execute(
            "DELETE FROM answer WHERE interview_id = %s", (assessment_id,))

        # Delete questions
        cursor.execute(
            "DELETE FROM question WHERE interview_id = %s", (assessment_id,))

        # Delete proctoring events
        cursor.execute(
            "DELETE FROM proctor_event WHERE interview_id = %s", (assessment_id,))

        # Delete interview
        cursor.execute("DELETE FROM interview WHERE id = %s", (assessment_id,))

        # If there's an application, update its status
        if interview['application_id']:
            cursor.execute(
                "UPDATE applications SET status = 'qualified' WHERE id = %s",
                (interview['application_id'],)
            )

        conn.commit()
        conn.close()

        return {
            "status": "deleted",
            "message": "Assessment deleted successfully"
        }

    except Exception as e:
        conn.close()
        print(f"Error deleting assessment: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to delete assessment: {str(e)}")


@app.post("/api/interviews")
async def create_interview(interview: InterviewCreate):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    now = datetime.now()

    candidate_name = interview.candidate_name
    candidate_email = interview.candidate_email

    # If application_id is provided, get candidate info from application
    if interview.application_id:    
        cursor.execute(
            "UPDATE applications SET status = 'interviewed' WHERE id = %s",
            (interview.application_id,)
        )

        # Get candidate info from application
        cursor.execute("""
            SELECT c.name, c.email
            FROM applications a
            JOIN candidates c ON a.candidate_id = c.id
            WHERE a.id = %s
        """, (interview.application_id,))
        app_data = cursor.fetchone()

        if app_data:
            candidate_name = app_data['name']
            candidate_email = app_data['email']

    # Get manager_id from application if available
    manager_id = None
    if interview.application_id:
        cursor.execute(
            "SELECT manager_id FROM applications WHERE id = %s",
            (interview.application_id,)
        )
        app_manager = cursor.fetchone()
        if app_manager:
            manager_id = app_manager['manager_id']

    cursor.execute(
        "INSERT INTO interview (candidate_name, candidate_email, started_at, status, application_id, manager_id) VALUES (%s, %s, %s, %s, %s, %s)",
        (candidate_name, candidate_email, now,
         "in_progress", interview.application_id, manager_id)
    )
    interview_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return {
        "interview_id": interview_id,
        "session_token": "dummy_token_123",
        "application_id": interview.application_id}


@app.get("/api/interviews/{interview_id}")
async def get_interview(interview_id: int):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM interview WHERE id = %s", (interview_id,))
    interview = cursor.fetchone()
    if not interview:
        raise HTTPException(status_code=404, detail="Interview not found")

    # Get questions with their answers
    cursor.execute(
        "SELECT * FROM question WHERE interview_id = %s ORDER BY seq", (interview_id,))
    questions_raw = cursor.fetchall()
    questions = []

    for q in questions_raw:
        q_dict = dict(q)
        # Get answer for this question
        cursor.execute(
            "SELECT * FROM answer WHERE question_id = %s", (q['id'],))
        answer = cursor.fetchone()
        q_dict['answer'] = dict(answer) if answer else None
        questions.append(q_dict)

    conn.close()
    return {
        **dict(interview),
        "questions": questions
    }


@app.post("/api/interviews/{interview_id}/answers/{answer_id}/evaluate")
async def evaluate_answer(interview_id: int, answer_id: int):
    """Evaluate a candidate's answer using AI"""
    from answer_evaluator import AnswerEvaluator

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get answer with question and transcript
    cursor.execute("""
        SELECT
            a.id as answer_id,
            q.text as question,
            q.id as question_id,
            a.interview_id
        FROM answer a
        JOIN question q ON a.question_id = q.id
        WHERE a.id = %s AND a.interview_id = %s
    """, (answer_id, interview_id))
    answer_data = cursor.fetchone()

    if not answer_data:
        conn.close()
        raise HTTPException(status_code=404, detail="Answer not found")

    # Get transcript for this answer
    cursor.execute("""
        SELECT text FROM transcript_chunk
        WHERE answer_id = %s AND is_final = 1
        ORDER BY timestamp
    """, (answer_id,))
    transcripts = cursor.fetchall()

    answer_text = ' '.join([t['text'] for t in transcripts])

    if not answer_text or len(answer_text) < 5:
        conn.close()
        return {
            "score": 0.0,
            "verdict": "No answer provided",
            "strengths": [],
            "weaknesses": ["No response recorded"]
        }

    # Evaluate using AI
    evaluator = AnswerEvaluator()
    
    # Get job title from the specific job the candidate applied for
    cursor.execute("""
    SELECT j.title as job_title
    FROM interview i
    LEFT JOIN applications a ON i.application_id = a.id
    LEFT JOIN jobs j ON a.job_id = j.id
    WHERE i.id = %s""", (interview_id,))
    interview_data = cursor.fetchone()
    job_title = interview_data['job_title'] if interview_data and interview_data['job_title'] else "Telesales"
    
    
    evaluation = evaluator.evaluate_answer(
        question=answer_data['question'],
        answer_text=answer_text,
        job_role=job_title
    )

    # Store evaluation in database
    cursor.execute("""
        UPDATE answer
        SET score = %s, verdict = %s, auto_score_breakdown = %s
        WHERE id = %s
    """, (
        evaluation['score'],
        evaluation['verdict'],
        json.dumps({
            'strengths': evaluation['strengths'],
            'weaknesses': evaluation['weaknesses']
        }),
        answer_id
    ))

    conn.commit()
    conn.close()

    return evaluation


@app.post("/api/interviews/{interview_id}/readiness-assessment")
async def save_readiness_assessment(interview_id: int, request: Request, background_tasks: BackgroundTasks):
    """Save readiness assessment responses from candidate and trigger completion in background"""
    import json
    import asyncio
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Check if interview exists
    cursor.execute("SELECT id FROM interview WHERE id = %s", (interview_id,))
    interview = cursor.fetchone()
    
    if not interview:
        conn.close()
        raise HTTPException(status_code=404, detail="Interview not found")
    
    try:
        data = await request.json()
        responses = data.get('responses', {})
        submitted_at = data.get('submitted_at')
        
        # Prepare readiness assessment data
        readiness_data = {
            'travel_willingness': responses.get('travelWillingness'),
            'onsite_willingness': responses.get('onsiteWillingness'),
            'adaptability': responses.get('adaptability'),
            'upskilling_willingness': responses.get('upskillingWillingness'),
            'work_life_balance': responses.get('workLifeBalance'),
            'submitted_at': submitted_at
        }
        
        # Check if readiness_assessment column exists, if not add it
        try:
            # Try to query the column to see if it exists
            cursor.execute("SELECT readiness_assessment FROM interview WHERE id = %s", (interview_id,))
            # Consume the result to avoid "Unread result found" on subsequent queries
            cursor.fetchone()
        except Exception:
            # Column doesn't exist, add it
            try:
                cursor.execute("""
                    ALTER TABLE interview 
                    ADD COLUMN readiness_assessment TEXT
                """)
                conn.commit()
            except Exception as alter_error:
                # Column might already exist or other error
                print(f"Note: readiness_assessment column handling: {alter_error}")
        
        # Update interview with readiness assessment data as JSON
        cursor.execute("""
            UPDATE interview 
            SET readiness_assessment = %s
            WHERE id = %s
        """, (json.dumps(readiness_data), interview_id))
        
        conn.commit()

        # Always trigger completion + feedback generation in background to avoid UI wait
        async def _complete():
            try:
                await complete_interview(interview_id, BackgroundTasks())
            except Exception as exc:
                print(f"Background completion failed for interview {interview_id}: {exc}")

        background_tasks.add_task(lambda: asyncio.run(_complete()))

        conn.close()

        return {
            "status": "success",
            "message": "Readiness assessment saved. Finalizing in background.",
            "interview_id": interview_id
        }

    except Exception as e:
        conn.close()
        print(f"Error saving readiness assessment: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to save readiness assessment: {str(e)}")


@app.post("/api/interviews/{interview_id}/complete")
async def complete_interview(
    interview_id: int,
    background_tasks: BackgroundTasks):
    """Mark interview as completed and generate overall feedback"""
    import logging
    logger = logging.getLogger(__name__)
    from answer_evaluator import AnswerEvaluator

    logger.info(f"?? Completing interview {interview_id}")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get all answers with questions and transcripts
    cursor.execute("""
        SELECT
            a.id as answer_id,
            a.score,
            a.verdict,
            q.text as question,
            q.seq
        FROM answer a
        JOIN question q ON a.question_id = q.id
        WHERE a.interview_id = %s
        ORDER BY q.seq
    """, (interview_id,))
    answers = cursor.fetchall()

    # Prepare data for overall feedback
    answers_data = []
    for ans in answers:
        # Get transcript for this answer
        cursor.execute("""
            SELECT text FROM transcript_chunk
            WHERE answer_id = %s AND is_final = 1
            ORDER BY timestamp
        """, (ans['answer_id'],))
        transcripts = cursor.fetchall()

        answer_text = ' '.join([t['text'] for t in transcripts])

        answers_data.append({
            'question': ans['question'],
            'answer_text': answer_text,
            'score': ans['score'] or 0.0,
            'verdict': ans['verdict'] or 'Not evaluated'
        })

    # Generate overall feedback in thread pool to avoid blocking
    def generate_feedback():
        evaluator = AnswerEvaluator()
        return evaluator.generate_overall_feedback(answers_data)
    
    overall_feedback = await asyncio.to_thread(generate_feedback)

    # Update interview with feedback and scores - include all feedback fields
    feedback_json = {
        'overall_feedback': overall_feedback.get('overall_feedback', ''),
        'detailed_feedback': overall_feedback.get('detailed_feedback', ''),
        'overall_score_percent': overall_feedback.get('overall_score_percent', 0),
        'key_strengths': overall_feedback.get('key_strengths', []),
        'areas_for_improvement': overall_feedback.get('areas_for_improvement', []),
        'confidence_level': overall_feedback.get('confidence_level', 'N/A'),
        'communication_quality': overall_feedback.get('communication_quality', 'N/A'),
        'suitability_score': overall_feedback.get('suitability_score', overall_feedback.get('overall_score_percent', 0)),
        'topics': overall_feedback.get('topics', [])
    }
    
    cursor.execute("""
        UPDATE interview
        SET status = 'completed',
            ended_at = %s,
            total_score = %s,
            notes = %s
        WHERE id = %s
    """, (
        datetime.now(),
        overall_feedback['overall_score'],
        json.dumps(feedback_json),
        interview_id
    ))

    if cursor.rowcount == 0:
        conn.close()
        logger.error(f" Interview {interview_id} not found")
        raise HTTPException(status_code=404, detail="Interview not found")

    # Generate proctoring summary report
    try:
        cursor.execute(
            '''SELECT id, event_type, confidence, timestamp, notes
               FROM proctor_event
               WHERE interview_id = %s
               ORDER BY timestamp''',
            (interview_id,)
        )
        proctor_events = cursor.fetchall()

        if proctor_events:
            from proctoring import ProctorEngine
            engine = ProctorEngine()

            # Add severity to events
            events_list = []
            for event in proctor_events:
                event_dict = dict(event)
                if event_dict['event_type'] in [
                    'no_face', 'multi_face', 'device_detected', 'no_eyes']:
                    event_dict['severity'] = 'critical'
                elif event_dict['event_type'] in ['eyes_partial', 'low_light', 'cursor_left', 'window_blur']:
                    event_dict['severity'] = 'warning'
                else:
                    event_dict['severity'] = 'info'
                events_list.append(event_dict)

            summary = engine.generate_proctoring_summary(
                interview_id, events_list)
            logger.info(
                f" Proctoring summary: {summary['overall_status']} - {summary['status_reason']}")
        else:
            logger.info(f" No proctoring violations detected for interview {interview_id}")
    except Exception as e:
        logger.error(
            f" Failed to generate proctoring summary: {e}",
            exc_info=True)

    conn.commit()
    conn.close()

    logger.info(f" Interview {interview_id} completed successfully")

    return {
        "status": "completed",
        "message": "Interview marked as completed",
        "overall_score": overall_feedback['overall_score'],
        "overall_score_percent": overall_feedback['overall_score_percent']
    }


@app.get("/api/interviews/{interview_id}/greeting")
async def get_interview_greeting(interview_id: int, language: str = "English"):
    """Generate personalized greeting for interview start"""
    from gemini_service import GeminiService

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get interview details with application and job info
    cursor.execute("""
        SELECT
            i.candidate_name,
            j.title as job_title
        FROM interview i
        LEFT JOIN applications a ON i.application_id = a.id
        LEFT JOIN jobs j ON a.job_id = j.id
        WHERE i.id = %s
    """, (interview_id,))
    interview_data = cursor.fetchone()

    conn.close()

    if not interview_data:
        raise HTTPException(status_code=404, detail="Interview not found")

    candidate_name = interview_data['candidate_name'] or "Candidate"
    job_title = interview_data['job_title'] or "Telesales"

    gemini = GeminiService()
    greeting_text = gemini.generate_greeting(
        candidate_name, job_title, language)

    # Generate TTS audio for greeting
    audio_base64 = gemini.text_to_speech(greeting_text, language=language)

    return {
        "greeting": greeting_text,
        "audio": audio_base64,
        "candidate_name": candidate_name,
        "job_title": job_title
    }


@app.post("/api/interviews/{interview_id}/questions/generate")
async def generate_question(interview_id: int, params: QuestionGenerate):
    from gemini_service import GeminiService

    gemini = GeminiService()

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get current question count
    cursor.execute(
        "SELECT COUNT(*) as cnt FROM question WHERE interview_id = %s",
        (interview_id,)
    )
    current_count = cursor.fetchone()['cnt']

    question_number = current_count + 1

    # Get question counts from environment
    resume_count = int(os.getenv('RESUME_QUESTIONS_COUNT', 2))
    technical_count = int(os.getenv('TECHNICAL_QUESTIONS_COUNT', 2))
    hr_count = int(os.getenv('HR_QUESTIONS_COUNT', 1))
    total_questions = resume_count + technical_count + hr_count
    
    cursor.execute("""
    SELECT j.title as job_title
    FROM interview i
    LEFT JOIN applications a ON i.application_id = a.id
    LEFT JOIN jobs j ON a.job_id = j.id
    WHERE i.id = %s""", (interview_id,))
    interview_data = cursor.fetchone()
    job_title = interview_data['job_title'] if interview_data and interview_data['job_title'] else "Telesales"

    # Determine question type based on current count
    if question_number <= resume_count:
        question_type = "resume"
    elif question_number <= resume_count + technical_count:
        question_type = "technical"
    else:
        question_type = "hr"

    # Generate question using Gemini
    question_text = gemini.generate_question(
        difficulty=params.difficulty,
        language=params.language,
        job_role=job_title,
        question_number=question_number,
        total_questions=total_questions,
        question_type=question_type
    )

    # Generate TTS audio with the selected language
    audio_base64 = gemini.text_to_speech(
        question_text, language=params.language)

    # Get next sequence number
    cursor.execute(
        "SELECT MAX(seq) as max_seq FROM question WHERE interview_id = %s",
        (interview_id,)
    )
    last_seq_row = cursor.fetchone()
    last_seq = last_seq_row['max_seq'] if last_seq_row else None
    next_seq = (last_seq or 0) + 1

    cursor.execute(
        "INSERT INTO question (interview_id, seq, text, prompt_source, asked_at) VALUES (%s, %s, %s, %s, %s)",
        (interview_id, next_seq, question_text,
         f"{question_type}_question", datetime.now())
    )
    question_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return {
        "question": {
            "id": question_id,
            "seq": next_seq,
            "text": question_text,
            "audio": audio_base64,
            "question_number": question_number,
            "total_questions": total_questions,
            "question_type": question_type
        }
    }


@app.post("/api/interviews/{interview_id}/answers/{question_id}/upload")
async def upload_answer(
    interview_id: int,
    question_id: int,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    start_time: str = Form(...),
    end_time: str = Form(...)
):
    # --- FIX FOR DATETIME FORMAT ---
    # 3. CONVERT ISO 8601 FORMAT to MySQL-compatible DATETIME format
    try:
        # Replace 'Z' with '+00:00' to make it a valid ISO 8601 offset for parsing
        start_dt_obj = datetime.fromisoformat(start_time.replace('Z', '+00:00'))
        end_dt_obj = datetime.fromisoformat(end_time.replace('Z', '+00:00'))
        
        mysql_start_time = start_dt_obj.strftime('%Y-%m-%d %H:%M:%S')
        mysql_end_time = end_dt_obj.strftime('%Y-%m-%d %H:%M:%S')
        
        # 4. (IMPROVEMENT) Calculate actual duration
        duration = int((end_dt_obj - start_dt_obj).total_seconds())

    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid datetime format: {e}")

    # --- IMPROVEMENT FOR UNIQUE FILENAMES ---
    # 5. Use UUID to prevent filename collisions
    #unique_id = str(uuid.uuid4())
    filename = f"{interview_id}_{question_id}.webm"
    print("filenameeeeeeeeee", filename)
    #file_location = f"data/media/{filename}"
    file_location = os.path.join(MEDIA_DIR, filename)
    db_videopath = os.getenv('DB_VIDEOPATH', 'data/media/')
    database_file_location = file_location.split('/')[-1]
    db_insert_path = str(db_videopath + database_file_location)
    print("DB INsert PATHHHHHH",db_insert_path)
    print("file locationnnnnn",file_location)
    cropped_filename = f"cropped_{filename}"
    #cropped_location = f"data/media/cropped_{filename}"
    cropped_location = os.path.join(MEDIA_DIR, cropped_filename)
    print(cropped_location)

    with open(file_location, "wb+") as file_object:
        file_object.write(await file.read())

    # Trigger cropping task (background)
    from media_processor import crop_video_to_face
    background_tasks.add_task(
        crop_video_to_face,
        file_location,
        cropped_location)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Check if answer already exists (from transcript)
    cursor.execute(
        "SELECT id FROM answer WHERE question_id = %s AND interview_id = %s",
        (question_id, interview_id)
    )
    existing_answer = cursor.fetchone()

    if existing_answer:
        # Update existing answer with video
        answer_id = existing_answer['id']
        cursor.execute(
            '''UPDATE answer
               SET recording_path = %s, cropped_recording_path = %s, end_time = %s, duration_seconds = %s
               WHERE id = %s''',
            (db_insert_path, cropped_location, mysql_end_time, duration, answer_id) # <-- USE CORRECTED VALUES
        )
    else:
        # Create new answer
        cursor.execute(
            '''INSERT INTO answer
               (question_id, interview_id, recording_path, cropped_recording_path, start_time, end_time, duration_seconds)
               VALUES (%s, %s, %s, %s, %s, %s, %s)''',
            (question_id, interview_id, db_insert_path,
             cropped_location, mysql_start_time, mysql_end_time, duration) # <-- USE CORRECTED VALUES
        )
        answer_id = cursor.lastrowid

    conn.commit()
    conn.close()

    # Trigger answer evaluation in background (this part remains the same)
    from answer_evaluator import AnswerEvaluator

    async def evaluate_answer_task():
        try:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute(
                "SELECT text FROM question WHERE id = %s", (question_id,)
            )
            question_data = cursor.fetchone()

            cursor.execute("""
                SELECT text FROM transcript_chunk
                WHERE answer_id = %s AND is_final = 1
                ORDER BY timestamp
            """, (answer_id,))
            transcripts = cursor.fetchall()

            answer_text = ' '.join([t['text'] for t in transcripts])

            if answer_text and len(answer_text) >= 5:
                evaluator = AnswerEvaluator()
                evaluation = evaluator.evaluate_answer(
                    question=question_data['text'],
                    answer_text=answer_text
                )

                cursor.execute("""
                    UPDATE answer
                    SET score = %s, verdict = %s, auto_score_breakdown = %s
                    WHERE id = %s
                """, (
                    evaluation['score'],
                    evaluation['verdict'],
                    json.dumps({
                        'strengths': evaluation['strengths'],
                        'weaknesses': evaluation['weaknesses']
                    }),
                    answer_id
                ))

                conn.commit()
                print(f"Answer {answer_id} evaluated: {evaluation['score']}/5")

            conn.close()
        except Exception as e:
            print(f"Error in answer evaluation task: {e}")
            import traceback
            traceback.print_exc()

    background_tasks.add_task(evaluate_answer_task)

    return {"answer_id": answer_id}



@app.post("/api/interviews/{interview_id}/transcript")
async def save_transcript_chunk(interview_id: int, chunk: TranscriptChunk):
    """Save transcript chunk to database"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get the current question being answered
    cursor.execute(
        "SELECT id FROM question WHERE interview_id = %s ORDER BY seq DESC LIMIT 1",
        (interview_id,)
    )
    current_question = cursor.fetchone()

    if not current_question:
        conn.close()
        raise HTTPException(status_code=404, detail="No active question found")

    question_id = current_question['id']

    # Get or create answer for this question
    cursor.execute(
        "SELECT id FROM answer WHERE question_id = %s AND interview_id = %s",
        (question_id, interview_id)
    )
    answer = cursor.fetchone()

    if not answer:
        # Create a placeholder answer if it doesn't exist yet
        cursor.execute(
            '''INSERT INTO answer (question_id, interview_id, start_time)
               VALUES (%s, %s, %s)''',
            (question_id, interview_id, datetime.now())
        )
        answer_id = cursor.lastrowid
    else:
        answer_id = answer['id']

    # Save transcript chunk
    cursor.execute(
        '''INSERT INTO react_hr.transcript_chunk (answer_id, timestamp, text, is_final)
           VALUES (%s, %s, %s, %s)''',
        (answer_id, chunk.timestamp, chunk.text, chunk.is_final)
    )

    conn.commit()
    conn.close()

    return {"status": "ok", "answer_id": answer_id}


@app.post("/api/interviews/{interview_id}/proctor/event")
async def proctor_event(interview_id: int, event: ProctorEvent):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    violations = []
    should_terminate = False
    
    # print(event.frame_base64)
    
    # Use YOLO for frame analysis
    if event.frame_base64:
        violations = yolo_proctor.analyze_frame(event.frame_base64)
        #print(violations)

    # Get current warning count
    cursor.execute(
        "SELECT warning_count FROM interview WHERE id = %s",
        (interview_id,)
    )
    interview_data = cursor.fetchone()
    current_warnings = interview_data['warning_count'] if interview_data else 0

    # Process violations
    for violation in violations:
        # Save proctor event
        #print("violationnnnnnnnnnn",violation)
        cursor.execute("""
            INSERT INTO proctor_event (interview_id, timestamp, event_type, confidence, notes)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            interview_id,
            datetime.now(),
            violation['type'],
            violation['confidence'],
            violation['notes']
        ))

        # Increment warning count for critical violations
        if violation['severity'] == 'critical':
            current_warnings += 1

    # Update warning count
    if violations:
        cursor.execute(
            "UPDATE interview SET warning_count = %s WHERE id = %s",
            (current_warnings, interview_id)
        )

    # Check if should terminate (3 warnings)
    if current_warnings >= 500: ## change here
        should_terminate = True
        cursor.execute(
            "UPDATE interview SET status = 'terminated', terminated_at = %s WHERE id = %s",
            (datetime.now(), interview_id)
        )

    conn.commit()
    conn.close()

    return {
        "status": "processed",
        "violations": violations,
        "warning_count": current_warnings,
        "should_terminate": should_terminate,
        "detections": violations
    }


@app.get("/api/interviews/{interview_id}/proctor/warnings")
async def get_warning_count(interview_id: int):
    """Get current warning count for an interview"""
    import logging
    logger = logging.getLogger(__name__)

    logger.info(f" Fetching warning count for interview {interview_id}")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        'SELECT warning_count, status FROM interview WHERE id = %s',
        (interview_id,)
    )
    interview = cursor.fetchone()

    if not interview:
        conn.close()
        logger.warning(f" Interview {interview_id} not found")
        raise HTTPException(status_code=404, detail="Interview not found")

    conn.close()

    warning_count = interview['warning_count'] or 0
    logger.info(
        f" Warning count for interview {interview_id}: {warning_count}/3 (status: {interview['status']})")

    return {
        "interview_id": interview_id,
        "warning_count": warning_count,
        "status": interview['status']
    }


@app.get("/api/interviews/{interview_id}/proctor/violations")
async def get_violations(interview_id: int):
    """Get all proctoring violations for an interview"""
    import logging
    logger = logging.getLogger(__name__)

    logger.info(f" Fetching violations for interview {interview_id}")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Check if interview exists
    cursor.execute(
        'SELECT id, status, warning_count, terminated_at FROM interview WHERE id = %s',
        (interview_id,)
    )
    interview = cursor.fetchone()

    if not interview:
        conn.close()
        logger.warning(f" Interview {interview_id} not found")
        raise HTTPException(status_code=404, detail="Interview not found")

    # Get all proctoring events
    cursor.execute(
        '''SELECT id, event_type, confidence, timestamp, notes, frame_path
           FROM proctor_event
           WHERE interview_id = %s
           ORDER BY timestamp DESC''',
        (interview_id,)
    )
    violations = cursor.fetchall()

    conn.close()

    logger.info(
        f" Found {len(violations)} violation(s) for interview {interview_id}")

    return {
        "interview_id": interview_id,
        "status": interview['status'],
        "warning_count": interview['warning_count'] or 0,
        "terminated_at": interview['terminated_at'],
        "violations": [
            {
                "id": v['id'],
                "event_type": v['event_type'],
                "confidence": v['confidence'],
                "timestamp": v['timestamp'],
                "notes": v['notes'],
                "frame_path": v['frame_path']
            }
            for v in violations
        ]
    }


@app.post("/api/interviews/{interview_id}/terminate")
async def terminate_interview(interview_id: int):
    """Manually terminate an interview due to violations"""
    import logging
    logger = logging.getLogger(__name__)

    logger.warning(
        f" Manual termination requested for interview {interview_id}")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Check if interview exists
    cursor.execute(
        'SELECT * FROM interview WHERE id = %s',
        (interview_id,)
    )
    interview = cursor.fetchone()

    if not interview:
        conn.close()
        logger.error(f" Interview {interview_id} not found for termination")
        raise HTTPException(status_code=404, detail="Interview not found")

    # Update interview status
    cursor.execute(
        '''UPDATE interview
           SET status = 'terminated_violations',
               terminated_at = %s,
               ended_at = %s
           WHERE id = %s''',
        (datetime.now(), datetime.now(), interview_id)
    )

    conn.commit()
    conn.close()

    logger.error(
        f" Interview {interview_id} manually terminated successfully")

    return {
        "status": "terminated",
        "interview_id": interview_id,
        "terminated_at": datetime.now().isoformat()
    }


@app.get("/api/interviews/{interview_id}/proctor/summary")
async def get_proctoring_summary(interview_id: int):
    """Generate comprehensive proctoring summary report for an interview"""
    import logging
    logger = logging.getLogger(__name__)

    logger.info(
        f" Generating proctoring summary for interview {interview_id}")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Check if interview exists
    cursor.execute(
        'SELECT id, status, warning_count, started_at, ended_at, terminated_at FROM interview WHERE id = %s',
        (interview_id,)
    )
    interview = cursor.fetchone()

    if not interview:
        conn.close()
        logger.warning(f" Interview {interview_id} not found")
        raise HTTPException(status_code=404, detail="Interview not found")

    # Get all proctoring events
    cursor.execute(
        '''SELECT id, event_type, confidence, timestamp, notes, frame_path
           FROM proctor_event
           WHERE interview_id = %s
           ORDER BY timestamp''',
        (interview_id,)
    )
    events = cursor.fetchall()

    conn.close()

    # Convert to list of dicts
    events_list = [dict(e) for e in events]

    # Generate summary using ProctorEngine
    try:
        from proctoring import ProctorEngine
        engine = ProctorEngine()

        # Add severity to events based on event type
        for event in events_list:
            if event['event_type'] in [
                'no_face',
                'multi_face',
                'device_detected',
                'no_eyes']:
                event['severity'] = 'critical'
            elif event['event_type'] in ['eyes_partial', 'low_light', 'cursor_left', 'window_blur']:
                event['severity'] = 'warning'
            else:
                event['severity'] = 'info'

        summary = engine.generate_proctoring_summary(interview_id, events_list)

        # Add interview metadata
        summary['interview_status'] = interview['status']
        summary['started_at'] = interview['started_at']
        summary['ended_at'] = interview['ended_at']
        summary['terminated_at'] = interview['terminated_at']
        summary['duration_minutes'] = None

        if interview['started_at'] and interview['ended_at']:
            from datetime import datetime
            start = datetime.fromisoformat(interview['started_at'])
            end = datetime.fromisoformat(interview['ended_at'])
            duration = (end - start).total_seconds() / 60
            summary['duration_minutes'] = round(duration, 2)

        logger.info(
            f" Proctoring summary generated for interview {interview_id}: {summary['overall_status']}")

        return summary

    except Exception as e:
        logger.error(
            f" Error generating proctoring summary: {e}",
            exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate summary: {str(e)}")


@app.get("/api/interviews/recent")
async def get_recent_interviews():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get interviews with question count
    cursor.execute("""
        SELECT i.*, COUNT(q.id) as question_count
        FROM interview i
        LEFT JOIN question q ON i.id = q.interview_id
        GROUP BY i.id
        ORDER BY i.started_at DESC
        LIMIT 50
    """)
    interviews = cursor.fetchall()

    conn.close()

    return {
        "interviews": [dict(i) for i in interviews]
    }

 
@app.get("/api/dashboard/interviews")
async def list_interviews():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM interview ORDER BY started_at DESC")
    interviews = cursor.fetchall()
    conn.close()
    return [dict(i) for i in interviews]

# --- WebSocket ---


@app.websocket("/ws/interview/{interview_id}")
async def websocket_endpoint(websocket: WebSocket, interview_id: int):
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            print(f"Received WS message: {data}")

            try:
                msg = json.loads(data)

                # Handle transcript chunks from client
                if msg.get('type') == 'transcript_chunk':
                    iso_timestamp = msg.get('timestamp')
                    if iso_timestamp:
                        mysql_timestamp = datetime.fromisoformat(iso_timestamp.replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M:%S')
                    else:
                        mysql_timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    conn = get_db_connection()
                    cursor = conn.cursor(dictionary=True)

                    # Get the current question being answered
                    cursor.execute(
                        "SELECT id FROM question WHERE interview_id = %s ORDER BY seq DESC LIMIT 1",
                        (interview_id,)
                    )
                    current_question = cursor.fetchone()

                    if current_question:
                        question_id = current_question['id']

                        # Get or create answer for this question
                        cursor.execute(
                            "SELECT id FROM answer WHERE question_id = %s AND interview_id = %s",
                            (question_id, interview_id)
                        )
                        answer = cursor.fetchone()

                        if not answer:
                            # Create a placeholder answer if it doesn't exist yet
                            cursor.execute(
                                '''INSERT INTO answer (question_id, interview_id, start_time)
                                   VALUES (%s, %s, %s)''',
                                (question_id, interview_id, datetime.now())
                            )
                            answer_id = cursor.lastrowid
                        else:
                            answer_id = answer['id']

                        # Save transcript chunk
                        cursor.execute(
                            '''INSERT INTO transcript_chunk (answer_id, timestamp, text, is_final)
                               VALUES (%s, %s, %s, %s)''',
                            (answer_id, mysql_timestamp, msg.get('text'), msg.get('is_final', False))
                        )

                        conn.commit()
                        print(f"Saved transcript chunk for answer {answer_id}: {msg.get('text')}")

                    conn.close()

            except json.JSONDecodeError:
                print(f"Invalid JSON received: {data}")
            except Exception as e:
                print(f"Error processing WebSocket message: {e}")
                import traceback
                traceback.print_exc()

    except WebSocketDisconnect:
        manager.disconnect(websocket)

# Candidate Management Endpoints


@app.get("/api/candidates/{candidate_id}/resume")
async def view_candidate_resume(candidate_id: int):
    """View candidate resume - returns the file path for viewing"""
    from fastapi.responses import FileResponse

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        'SELECT resume_path, name FROM candidates WHERE id = %s',
        (candidate_id,)
    )
    candidate = cursor.fetchone()

    conn.close()

    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    resume_path = candidate['resume_path']
    #resume_path = os.getenv('DIRRESUMEPATH') + str(candidate['resume_path'])
    print("resumeeeeeeee pathhhhh", resume_path)
    if not os.path.exists(resume_path):
        raise HTTPException(status_code=404, detail="Resume file not found")

    # Return the URL path that can be accessed via the /data mount
    #file_url = f"http://localhost:8000/{resume_path}"
    file_url = f"{os.getenv('BASE_URL', 'http://localhost:8000')}/{resume_path}"

    PUBLIC_MEDIA_PREFIX = "/data/uploads"
    final_path = file_url.split('/')[-1]
    file_url = str(os.getenv('BASE_URL') + PUBLIC_MEDIA_PREFIX + "/" + final_path)
    print("File URL AFter update",file_url)

    return {
        "candidate_name": candidate['name'],
        "resume_url": file_url,
        "resume_path": resume_path
    }


@app.get("/api/candidates/{candidate_id}/resume/download")
async def download_candidate_resume(candidate_id: int):
    """Download candidate resume"""
    from fastapi.responses import FileResponse

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        'SELECT resume_path, name FROM candidates WHERE id = %s',
        (candidate_id,)
    )
    candidate = cursor.fetchone()

    conn.close()

    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    resume_path = candidate['resume_path']

    if not os.path.exists(resume_path):
        raise HTTPException(status_code=404, detail="Resume file not found")

    # Get file extension
    file_ext = os.path.splitext(resume_path)[1]
    filename = f"{candidate['name']}_resume{file_ext}"

    return FileResponse(
        path=resume_path,
        filename=filename,
        media_type='application/octet-stream'
    )


@app.delete("/api/candidates/{candidate_id}")
async def delete_candidate(candidate_id: int):
    """Delete a candidate and all associated data"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        # Check if candidate exists
        cursor.execute(
            'SELECT id, resume_path FROM candidates WHERE id = %s',
            (candidate_id,)
        )
        candidate = cursor.fetchone()

        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")

        # Get all applications for this candidate
        cursor.execute(
            'SELECT id FROM applications WHERE candidate_id = %s',
            (candidate_id,)
        )
        applications = cursor.fetchall()

        # Delete all interviews associated with these applications
        for app in applications:
            app_id = app['id']

            # Get interview for this application
            cursor.execute(
                'SELECT id FROM interview WHERE application_id = %s',
                (app_id,)
            )
            interview = cursor.fetchone()

            if interview:
                interview_id = interview['id']

                # Delete transcript chunks
                cursor.execute("""
                    DELETE FROM transcript_chunk
                    WHERE answer_id IN (
                        SELECT id FROM answer WHERE interview_id = %s
                    )
                """, (interview_id,))

                # Delete answers
                cursor.execute("DELETE FROM answer WHERE interview_id = %s", (interview_id,))

                # Delete questions
                cursor.execute("DELETE FROM question WHERE interview_id = %s", (interview_id,))

                # Delete proctoring events
                cursor.execute("DELETE FROM proctor_event WHERE interview_id = %s", (interview_id,))

                # Delete interview
                cursor.execute("DELETE FROM interview WHERE id = %s", (interview_id,))

        # Delete all applications
        cursor.execute('DELETE FROM applications WHERE candidate_id = %s', (candidate_id,))

        # Delete the resume file if it exists
        resume_path = candidate['resume_path']
        if resume_path and os.path.exists(resume_path):
            try:
                os.remove(resume_path)
            except Exception as e:
                print(f"Warning: Could not delete resume file: {e}")

        # Finally, delete the candidate
        cursor.execute('DELETE FROM candidates WHERE id = %s', (candidate_id,))

        conn.commit()
        conn.close()

        return {
            "status": "deleted",
            "message": "Candidate and all associated data deleted successfully"
        }

    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        conn.close()
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Failed to delete candidate: {str(e)}")


# Token Usage API Endpoints
@app.get("/api/token-usage/session")
async def get_session_token_usage():
    """Get current session token usage statistics"""
    from token_tracker import get_tracker

    tracker = get_tracker()
    return tracker.get_session_stats()


@app.get("/api/token-usage/by-operation")
async def get_token_usage_by_operation(operation: str = None):
    """Get token usage aggregated by operation type"""
    from token_tracker import get_tracker

    tracker = get_tracker()
    return tracker.get_usage_by_operation(operation)


@app.get("/api/token-usage/by-interview/{interview_id}")
async def get_token_usage_by_interview(interview_id: int):
    """Get token usage for a specific interview"""
    from token_tracker import get_tracker

    tracker = get_tracker()
    return tracker.get_usage_by_interview(interview_id)


@app.get("/api/token-usage/recent")
async def get_recent_token_usage(limit: int = 50):
    """Get recent token usage logs"""
    from token_tracker import get_tracker

    tracker = get_tracker()
    return {
        "logs": tracker.get_recent_logs(limit),
        "session_stats": tracker.get_session_stats()
    }


@app.post("/api/token-usage/reset-session")
async def reset_session_token_usage():
    """Reset session token usage statistics"""
    from token_tracker import get_tracker

    tracker = get_tracker()
    tracker.reset_session_stats()
    return {"status": "reset", "message": "Session statistics reset successfully"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

