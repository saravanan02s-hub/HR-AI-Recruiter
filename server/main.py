import os
import re
import json
import csv
import io
import asyncio
import base64
import logging
import sys
from typing import List, Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Form, HTTPException, BackgroundTasks, Header, Cookie, Response, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse
from starlette.requests import Request
from pydantic import BaseModel
from datetime import datetime, timedelta
import secrets
from database import get_db_connection, init_db
from auth import (
    authenticate_user, get_user_by_empid, get_accessible_empids,
    get_role_name, get_subordinates_recursive, create_access_token,
    ACCESS_TOKEN_EXPIRE_DAYS, verify_token
)
from yolo_proctoring import YOLOProctoring
import uuid
from datetime import datetime
from pathlib import Path

# ============================================================================
# CUSTOM DATABASE LOGGING HANDLER - Captures all terminal output
# ============================================================================

# Global variable to track current HR user (set during request processing)
current_hr_user = None

class DatabaseLogHandler(logging.Handler):
    """Custom logging handler that stores logs in the database"""
    
    def __init__(self):
        super().__init__()
        self.buffer = []
        self.buffer_size = 10  # Flush every 10 logs
    
    def emit(self, record):
        global current_hr_user
        try:
            log_entry = self.format(record)
            now = datetime.now()
            
            # Determine log level
            level = record.levelname if hasattr(record, 'levelname') else 'INFO'
            
            # Try to extract HR user from log message if not set globally
            hr_user = current_hr_user
            if not hr_user:
                # Try to extract from common log patterns
                if 'user=' in log_entry:
                    import re
                    match = re.search(r'user=(\S+)', log_entry)
                    if match:
                        hr_user = match.group(1)
            
            self.buffer.append({
                'log_date': now.strftime('%Y-%m-%d'),
                'log_time': now.strftime('%H:%M:%S'),
                'log_level': level,
                'log_message': log_entry[:2000],  # Limit message length
                'hr_user': hr_user
            })
            
            # Flush buffer when it reaches buffer_size
            if len(self.buffer) >= self.buffer_size:
                self.flush_to_db()
                
        except Exception:
            pass  # Don't let logging errors crash the app
    
    def flush_to_db(self):
        if not self.buffer:
            return
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.executemany('''
                INSERT INTO app_logs (log_date, log_time, log_level, log_message, hr_user)
                VALUES (%(log_date)s, %(log_time)s, %(log_level)s, %(log_message)s, %(hr_user)s)
            ''', self.buffer)
            conn.commit()
            cursor.close()
            conn.close()
            self.buffer = []
        except Exception:
            pass  # Don't let DB errors crash the app

# Custom stream that captures print statements
class LogCapture:
    """Captures stdout/stderr and logs to database"""
    
    def __init__(self, original_stream, log_level='INFO'):
        self.original_stream = original_stream
        self.log_level = log_level
        self.db_handler = None  # Will be set after initialization
        self._is_logging = False  # Prevent recursive logging
    
    def set_db_handler(self, handler):
        """Set the database handler for direct logging"""
        self.db_handler = handler
    
    def write(self, message):
        # Write to original stream (terminal)
        self.original_stream.write(message)
        
        # Prevent recursive logging
        if self._is_logging or not self.db_handler:
            return
        
        # Log non-empty messages directly to database handler
        message = message.strip()
        if message:
            self._is_logging = True
            try:
                # Create a log record and emit directly to DB handler
                record = logging.LogRecord(
                    name='app_capture',
                    level=logging.ERROR if self.log_level == 'ERROR' else logging.INFO,
                    pathname='',
                    lineno=0,
                    msg=message,
                    args=(),
                    exc_info=None
                )
                self.db_handler.emit(record)
            finally:
                self._is_logging = False
    
    def flush(self):
        self.original_stream.flush()
    
    def isatty(self):
        """Required by uvicorn's logging formatter"""
        return self.original_stream.isatty() if hasattr(self.original_stream, 'isatty') else False
    
    def fileno(self):
        """Required for some stream operations"""
        return self.original_stream.fileno() if hasattr(self.original_stream, 'fileno') else -1

# Setup logging to capture all output
def setup_app_logging():
    """Configure logging to capture all application output"""
    # Create logger
    logger = logging.getLogger('app_capture')
    logger.setLevel(logging.DEBUG)
    
    # Add database handler
    db_handler = DatabaseLogHandler()
    db_handler.setLevel(logging.DEBUG)
    db_handler.setFormatter(logging.Formatter('%(message)s'))
    logger.addHandler(db_handler)
    
    # Also capture uvicorn logs
    uvicorn_logger = logging.getLogger('uvicorn')
    uvicorn_logger.addHandler(db_handler)
    
    uvicorn_access = logging.getLogger('uvicorn.access')
    uvicorn_access.addHandler(db_handler)
    
    # Capture stdout and stderr - pass db_handler directly to avoid recursion
    stdout_capture = LogCapture(sys.__stdout__, 'INFO')
    stdout_capture.set_db_handler(db_handler)
    sys.stdout = stdout_capture
    
    stderr_capture = LogCapture(sys.__stderr__, 'ERROR')
    stderr_capture.set_db_handler(db_handler)
    sys.stderr = stderr_capture
    
    return logger

# Initialize logging
app_logger = setup_app_logging()

# ============================================================================
# JWT-BASED AUTHENTICATION - Stateless, works across multiple servers
# ============================================================================
# No in-memory session storage needed - JWT is self-contained and stateless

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

# Middleware to track current HR user for logging
@app.middleware("http")
async def track_hr_user_middleware(request: Request, call_next):
    global current_hr_user
    current_hr_user = None
    
    # Try to get HR user from JWT cookie
    try:
        access_token = request.cookies.get("access_token")
        if access_token:
            token_data = verify_token(access_token)
            if token_data and token_data.get("empid"):
                user = get_user_by_empid(token_data["empid"])
                if user:
                    current_hr_user = user.get("name", str(token_data["empid"]))
    except Exception:
        pass
    
    response = await call_next(request)
    current_hr_user = None  # Reset after request
    return response

@app.on_event("startup")
async def startup_event():
    print("=" * 80)
    print("[STARTUP] FastAPI application starting...")
    print("[STARTUP] Registered routes:")
    for route in app.routes:
        if hasattr(route, 'methods') and hasattr(route, 'path'):
            print(f"  {list(route.methods)[0]:6} {route.path}")
    print("=" * 80)



#data path from .env
DATA_ROOT = os.getenv("DATA_ROOT")
print(DATA_ROOT)


#make dirs in home/dssllmai/hra/
DATA_PATH = Path(DATA_ROOT)
UPLOADS_DIR = os.getenv("UPLOADS_DIR")
MEDIA_DIR = os.getenv("MEDIA_DIR")
FRAMES_DIR = os.getenv("FRAMES_DIR")
DB_FRAMESPATH = os.getenv("DB_FRAMESPATH", "data/frames/")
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
    question_generation_type: str = "dynamic"


class JobUpdate(BaseModel):
    title: Optional[str] = None
    location: Optional[str] = None
    job_type: Optional[str] = None
    experience_required: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None
    question_generation_type: Optional[str] = None


class ApplicationSubmit(BaseModel):
    job_id: int
    name: str
    email: str


class TranscriptChunk(BaseModel):
    timestamp: str
    text: str
    is_final: bool

# --- Helper Functions ---


# Lazy initialization of YOLO to avoid blocking startup
yolo_proctor = None

def get_yolo_proctor():
    global yolo_proctor
    if yolo_proctor is None:
        yolo_proctor = YOLOProctoring()
    return yolo_proctor


def get_current_user(access_token: str = Cookie(None)):
    """
    FastAPI dependency to get current authenticated user from JWT
    
    This replaces the old session-based authentication.
    Reads JWT from 'access_token' cookie, verifies it, and fetches user from database.
    
    Args:
        access_token: JWT token from HttpOnly cookie
        
    Returns:
        User dict from database
        
    Raises:
        HTTPException 401: If authentication fails
    """
    from auth import verify_token
    
    # Check if JWT token exists in cookie
    if not access_token:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated - missing access token"
        )
    
    # Verify JWT signature and expiration
    token_data = verify_token(access_token)
    if not token_data:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated - invalid or expired token"
        )
    
    # Fetch fresh user data from database
    # This ensures deactivated users are immediately blocked
    user = get_user_by_empid(token_data["empid"])
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated - user not found or deactivated"
        )
    
    return user

# --- Authentication Endpoints ---


@app.post("/api/auth/login", response_model=LoginResponse)
async def login(form_data: LoginRequest, response: Response):
    """
    Login endpoint with LDAP authentication and JWT token generation
    
    Authenticates user via LDAP, generates stateless JWT token,
    and sets it as HttpOnly cookie for security.
    """
    # Authenticate user via LDAP or admin credentials
    user = authenticate_user(form_data.username, form_data.password)

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Incorrect username or password"
        )

    # ========================================================================
    # JWT TOKEN GENERATION - Stateless authentication for multi-server setup
    # ========================================================================
    # Create JWT with minimal payload: empid (sub), role, region
    jwt_payload = {
        "sub": user["empid"],  # Standard JWT claim for subject (user ID)
        "role": user["role"],
        "region": user["region"]
    }
    
    access_token = create_access_token(data=jwt_payload)
    
    # Set JWT as HttpOnly cookie for security
    # - httponly=True: JavaScript cannot access (prevents XSS)
    # - samesite="lax": CSRF protection
    # - max_age: 7 days in seconds
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        max_age=86400 * ACCESS_TOKEN_EXPIRE_DAYS,  # 7 days
        samesite="lax"
    )

    # Record login session for User Logins report
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO hr_sessions (empid, login_time)
            VALUES (%s, NOW())
        ''', (user["empid"],))
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"[WARNING] Failed to record login session: {e}")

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
async def get_current_user_info(access_token: str = Cookie(None)):
    """Get current user information from JWT"""
    user = get_current_user(access_token)
    return {
        "empid": user["empid"],
        "emailid": user["emailid"],
        "name": user["name"],
        "role": user["role"],
        "role_name": get_role_name(user["role"]),
        "region": user["region"]
    }


@app.post("/api/auth/logout")
async def logout(response: Response, access_token: str = Cookie(None)):
    """
    Logout endpoint - clears JWT cookie and records logout time
    
    Note: JWT is stateless, so we only delete the cookie.
    The token itself remains valid until expiration, but the browser won't send it.
    """
    # Record logout time for User Logins report
    if access_token:
        try:
            token_data = verify_token(access_token)
            if token_data and token_data.get("empid"):
                conn = get_db_connection()
                cursor = conn.cursor()
                # Update the most recent session for this user that doesn't have a logout time
                cursor.execute('''
                    UPDATE hr_sessions 
                    SET logout_time = NOW(),
                        session_duration_minutes = TIMESTAMPDIFF(MINUTE, login_time, NOW())
                    WHERE empid = %s AND logout_time IS NULL
                    ORDER BY login_time DESC
                    LIMIT 1
                ''', (token_data["empid"],))
                conn.commit()
                cursor.close()
                conn.close()
        except Exception as e:
            print(f"[WARNING] Failed to record logout time: {e}")
    
    # Delete JWT cookie from browser
    response.delete_cookie("access_token")
    return {"success": True, "message": "Logged out successfully"}

# --- Hierarchy Management Endpoints ---


@app.get("/api/hierarchy/users")
async def get_all_hr_users(access_token: str = Cookie(None)):
    """Get all HR users (Admin only)"""
    current_user = get_current_user(access_token)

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


@app.get("/api/hierarchy/accessible-users")
async def get_accessible_hr_users(access_token: str = Cookie(None)):
    """Get HR users accessible to current user based on hierarchy"""
    current_user = get_current_user(access_token)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if current_user["role"] == 0:  # Admin sees all
        cursor.execute(
            'SELECT * FROM hr_login WHERE is_active = 1 ORDER BY role, name'
        )
    else:
        # Get subordinates recursively
        subordinates = get_subordinates_recursive(current_user["empid"])
        subordinate_ids = [s['empid'] for s in subordinates]
        subordinate_ids.append(current_user["empid"])  # Include self
        
        if subordinate_ids:
            empid_list = ','.join(map(str, subordinate_ids))
            cursor.execute(
                f'SELECT * FROM hr_login WHERE empid IN ({empid_list}) AND is_active = 1 ORDER BY role, name'
            )
        else:
            cursor.execute(
                'SELECT * FROM hr_login WHERE empid = %s AND is_active = 1',
                (current_user["empid"],)
            )
    
    users = cursor.fetchall()
    conn.close()

    result = []
    for u in users:
        user_dict = dict(u)
        user_dict['role_name'] = get_role_name(user_dict['role'])
        result.append(user_dict)

    return result


@app.post("/api/hierarchy/users")
async def create_hr_user(
    user_data: HrUserCreate,
    access_token: str = Cookie(None)):
    """Create new HR user (Admin only)"""
    current_user = get_current_user(access_token)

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
    access_token: str = Cookie(None)):
    """Update HR user (Admin only)"""
    current_user = get_current_user(access_token)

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
async def deactivate_hr_user(empid: int, access_token: str = Cookie(None)):
    """Deactivate HR user (Admin only)"""
    current_user = get_current_user(access_token)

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
async def get_my_subordinates(access_token: str = Cookie(None)):
    """Get all subordinates for current user"""
    current_user = get_current_user(access_token)
    subordinates = get_subordinates_recursive(current_user["empid"])

    for sub in subordinates:
        sub['role_name'] = get_role_name(sub['role'])

    return subordinates

# --- Team Analytics Endpoints ---


@app.get("/api/analytics/team-performance/{empid}")
async def get_team_performance_for_member(
    empid: int, access_token: str = Cookie(None)):
    """Get team performance analytics for a specific team member"""
    current_user = get_current_user(access_token)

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
async def get_team_performance(access_token: str = Cookie(None)):
    """Get team performance analytics with drill-down capability"""
    current_user = get_current_user(access_token)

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
async def get_region_performance(access_token: str = Cookie(None)):
    """Get region-wise performance analytics"""
    current_user = get_current_user(access_token)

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
async def get_role_distribution(access_token: str = Cookie(None)):
    """Get role distribution analytics"""
    current_user = get_current_user(access_token)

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
async def create_job(job: JobCreate, access_token: str = Cookie(None)):
    """Create a new job posting"""
    current_user = get_current_user(access_token)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute('''
        INSERT INTO jobs (title, location, job_type, experience_required, description, is_active, created_by_empid, region, question_generation_type)
        VALUES (%s, %s, %s, %s, %s, 1, %s, %s, %s)
    ''', (job.title, job.location, job.job_type, job.experience_required, job.description,
          current_user["empid"], current_user["region"], job.question_generation_type))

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
        "created_by_empid": created_job['created_by_empid'],
        "question_generation_type": created_job.get('question_generation_type', 'dynamic')
    }

#changing here
@app.get("/api/jobs")
async def get_jobs(active_only: bool = True, access_token: str = Cookie(None)):
    """Get all jobs with applicant counts - visible to all authenticated users"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # If active_only=true, show only active jobs
    # If active_only=false, show all jobs (active and inactive)
    # Jobs are visible to ALL authenticated users regardless of hierarchy
    if not active_only:
        # Admin/HR view - requires authentication but shows ALL jobs
        current_user = get_current_user(access_token)
        where_clause = ''  # No filtering - all users see all jobs
    else:
        # Public view or filtered view - only show active jobs
        where_clause = 'WHERE j.is_active = 1'

    query = f'''
        SELECT
            j.id, j.title, j.location, j.job_type, j.experience_required,
            j.description, j.created_by_empid, j.region, j.created_at, j.is_active, j.question_generation_type,
            COUNT(DISTINCT a.id) as applicant_count
        FROM jobs j
        LEFT JOIN applications a ON j.id = a.job_id
        {where_clause}
        GROUP BY j.id, j.title, j.location, j.job_type, j.experience_required,
                 j.description, j.created_by_empid, j.region, j.created_at, j.is_active, j.question_generation_type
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
                "created_by_empid": job['created_by_empid'],
                "question_generation_type": job.get('question_generation_type', 'dynamic')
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
        "question_generation_type": job.get('question_generation_type', 'dynamic'),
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
    if job_update.question_generation_type is not None:
        updates.append('question_generation_type = %s')
        values.append(job_update.question_generation_type)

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
        "created_at": updated_job['created_at'],
        "question_generation_type": updated_job.get('question_generation_type', 'dynamic')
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

# #change new
# @app.post("/api/applications")
# async def submit_application(
#     job_id: int = Form(...),
#     file: UploadFile = File(...),
#     name: Optional[str] = Form(None),
#     email: Optional[str] = Form(None),
#     custom_prompt: Optional[str] = Form(None),
#     access_token: str = Cookie(None)
# ):
#     """Submit job application with resume upload - PUBLIC endpoint, no authentication required"""
#     # Try to get current user if logged in, but don't require it
#     current_user = None
#     try:
#         if access_token:
#             current_user = get_current_user(access_token)
#     except:
#         pass  # Not logged in, that's okay for public applications

#     import hashlib
#     from resume_parser import ResumeParserService
#     from ats_service import ATSService

#     # Validate file format
#     allowed_extensions = ['.pdf', '.docx', '.doc']
#     file_extension = os.path.splitext(file.filename)[1].lower()

#     if file_extension not in allowed_extensions:
#         raise HTTPException(status_code=400,
#                             detail="Only PDF and DOCX files are accepted")

#     # Check if job exists
#     conn = get_db_connection()
#     cursor = conn.cursor(dictionary=True)

#     cursor.execute(
#         'SELECT * FROM jobs WHERE id = %s AND is_active = 1', (job_id,))
#     job = cursor.fetchone()
#     if not job:
#         conn.close()
#         raise HTTPException(
#             status_code=404,
#             detail="Job not found or inactive")

#     file_path = None
#     try:
#         # Generate unique filename using timestamp and random string
#         timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
#         random_str = secrets.token_hex(4)
#         filename = f"{random_str}_{timestamp}{file_extension}"
#         #file_path = f"data/uploads/{filename}"
#         file_path = os.path.join(UPLOADS_DIR, filename)

#         # Save file (async read, sync write in thread pool)
#         content = await file.read()

#         # Write file in thread pool to avoid blocking
#         def write_file():
#             with open(file_path, "wb") as f:
#                 f.write(content)

#         await asyncio.to_thread(write_file)

#         # Parse resume in thread pool to avoid blocking event loop
#         def parse_resume():
#             parser = ResumeParserService()
#             return parser.parse_resume_file(file_path)

#         parsed_data = await asyncio.to_thread(parse_resume)

#         # Extract name and email from parsed resume (use form values as fallback)
#         candidate_name = parsed_data.get('name') or name
#         candidate_email = parsed_data.get('email') or email

#         # Validate that we have name and email
#         if not candidate_name or not candidate_email:
#             conn.close()
#             # Clean up uploaded file in thread pool
#             def cleanup_file():
#                 try:
#                     if file_path and os.path.exists(file_path):
#                         os.remove(file_path)
#                 except:
#                     pass
#             asyncio.create_task(asyncio.to_thread(cleanup_file))
#             raise HTTPException(
#                 status_code=400,
#                 detail="Could not extract name and email from resume. Please ensure the resume contains contact information."
#             )

#         # Check if candidate exists
#         cursor.execute(
#             'SELECT * FROM candidates WHERE email = %s', (candidate_email,)
#         )
#         existing_candidate = cursor.fetchone()

#         if existing_candidate:
#             candidate_id = existing_candidate['id']
#             # Update candidate data
#             cursor.execute('''
#                 UPDATE candidates
#                 SET name = %s, phone = %s, resume_path = %s, resume_text = %s,
#                     skills = %s, experience_years = %s, education = %s, work_history = %s, languages = %s, certifications = %s, achievements = %s
#                 WHERE id = %s
#             ''', (
#                 candidate_name,
#                 parsed_data.get('phone', ''),
#                 file_path,
#                 parsed_data.get('resume_text', ''),
#                 json.dumps(parsed_data.get('skills', [])),
#                 parsed_data.get('experience_years', 0),
#                 json.dumps(parsed_data.get('education', [])),
#                 json.dumps(parsed_data.get('work_history', [])),
#                 json.dumps(parsed_data.get('languages', [])),
#                 json.dumps(parsed_data.get('certifications', [])),
#                 json.dumps(parsed_data.get('achievements', [])),
#                 candidate_id
#             ))
#         else:
#             # Create new candidate - track who uploaded it (if logged in, otherwise NULL)
#             uploaded_by = current_user["empid"] if current_user else None
#             region = current_user["region"] if current_user else None

#             cursor.execute('''
#                 INSERT INTO candidates
#                 (name, email, phone, resume_path, resume_text, skills, experience_years, education, work_history, uploaded_by_empid, region,languages, certifications, achievements)
#                 VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
#             ''', (
#                 candidate_name,
#                 candidate_email,
#                 parsed_data.get('phone', ''),
#                 file_path,
#                 parsed_data.get('resume_text', ''),
#                 json.dumps(parsed_data.get('skills', [])),
#                 parsed_data.get('experience_years', 0),
#                 json.dumps(parsed_data.get('education', [])),
#                 json.dumps(parsed_data.get('work_history', [])),
#                 uploaded_by,
#                 region,
#                 json.dumps(parsed_data.get('languages', [])),
#                 json.dumps(parsed_data.get('certifications', [])),
#                 json.dumps(parsed_data.get('achievements', []))
#             ))
#             candidate_id = cursor.lastrowid

#         conn.commit()

#         # Calculate ATS match score in thread pool to avoid blocking
#         def calculate_ats_score():
#             ats = ATSService()
#             return ats.calculate_match_score(parsed_data, job['description'], custom_prompt)

#         match_result = await asyncio.to_thread(calculate_ats_score)

#         # Determine status based on score
#         resume_threshold = int(os.getenv('RESUME_THRESHOLD', 50))
#         print(resume_threshold)
#         #status = 'qualified' if match_result['score'] >= 50 else 'rejected'
#         status = 'qualified' if match_result['score'] >= resume_threshold else 'rejected'
#         # Create application - track manager (if logged in, otherwise NULL)
#         manager_id = current_user["empid"] if current_user else None

#         # Extract extraction_details and score_breakdown from match_result
#         extraction_details = match_result.get('extraction_details', {})
#         score_breakdown = extraction_details.get('score_breakdown', {}) if extraction_details else {}

#         cursor.execute('''
#             INSERT INTO applications (candidate_id, job_id, match_score, match_explanation, status, manager_id, strengths, areas_of_improvement, extraction_details, score_breakdown)
#             VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
#         ''', (
#             candidate_id,
#             job_id,
#             match_result['score'],
#             match_result['explanation'],
#             status,
#             manager_id,  # NULL if public application
#             json.dumps(match_result.get('strengths', [])),
#             json.dumps(match_result.get('gaps', [])),
#             json.dumps(extraction_details),
#             json.dumps(score_breakdown)
#         ))
#         application_id = cursor.lastrowid
#         conn.commit()
#         conn.close()

#         return {
#             "application_id": application_id,
#             "candidate_id": candidate_id,
#             "match_score": match_result['score'],
#             "match_explanation": match_result['explanation'],
#             "strengths": match_result.get('strengths', []),
#             "gaps": match_result.get('gaps', []),
#             "status": status,
#             "next_step": "assessment" if status == 'qualified' else "rejected"
#         }

#     except Exception as e:
#         if conn:
#             conn.close()
#         # Clean up uploaded file on error (in thread pool, non-blocking)
#         if file_path:
#             def cleanup_on_error():
#                 try:
#                     if os.path.exists(file_path):
#                         os.remove(file_path)
#                 except:
#                     pass
#             asyncio.create_task(asyncio.to_thread(cleanup_on_error))

#         print(f"Error processing application: {e}")
#         import traceback
#         traceback.print_exc()
#         raise HTTPException(
#             status_code=500,
#             detail=f"Failed to process application: {str(e)}")



##### new implementation to validate phone before insertion to avoid errors
# #change new
@app.post("/api/applications")
async def submit_application(
    job_id: int = Form(...),
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    email: Optional[str] = Form(None),
    custom_prompt: Optional[str] = Form(None),
    access_token: str = Cookie(None)
):
    """Submit job application with resume upload - PUBLIC endpoint, no authentication required"""
    # Try to get current user if logged in, but don't require it
    current_user = None
    try:
        if access_token:
            current_user = get_current_user(access_token)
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

    def normalize_phone(phone, max_len=20) -> str:
        if not isinstance(phone, str):
            return ""
        phone = phone.strip()
        if not phone:
            return ""
        phone = re.sub(r"[^\d+]", "", phone)

        if phone.count("+") > 1:
            phone.replace("+", "")
        return phone[:max_len]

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
        
        # --- DATE-WISE FOLDER STRUCTURE FOR RESUMES ---
        dynamic_date_folder = datetime.now().strftime("%Y-%m-%d")
        print(f"[Resume Upload] Date folder: {dynamic_date_folder}")
        
        # Full file path for saving
        file_path = os.path.join(UPLOADS_DIR, dynamic_date_folder, filename)
        print(f"[Resume Upload] Full file path: {file_path}")
        
        # Database path (relative path for DB storage)
        db_resumepath = os.getenv('DB_RESUMEPATH', 'data/uploads/')
        db_file_path = f"{db_resumepath}{dynamic_date_folder}/{filename}"
        print(f"[Resume Upload] DB file path: {db_file_path}")

        # Save file (async read, sync write in thread pool)
        content = await file.read()

        # Write file in thread pool to avoid blocking
        def write_file():
            # Create date folder if it doesn't exist
            os.makedirs(os.path.join(UPLOADS_DIR, dynamic_date_folder), exist_ok=True)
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
                    skills = %s, experience_years = %s, education = %s, work_history = %s, languages = %s, certifications = %s, achievements = %s
                WHERE id = %s
            ''', (
                candidate_name,
                normalize_phone(parsed_data.get('phone', '')),
                db_file_path,  # Use db_file_path for database storage
                parsed_data.get('resume_text', ''),
                json.dumps(parsed_data.get('skills', [])),
                parsed_data.get('experience_years', 0),
                json.dumps(parsed_data.get('education', [])),
                json.dumps(parsed_data.get('work_history', [])),
                json.dumps(parsed_data.get('languages', [])),
                json.dumps(parsed_data.get('certifications', [])),
                json.dumps(parsed_data.get('achievements', [])),
                candidate_id
            ))
        else:
            # Create new candidate - track who uploaded it (if logged in, otherwise NULL)
            uploaded_by = current_user["empid"] if current_user else None
            region = current_user["region"] if current_user else None

            cursor.execute('''
                INSERT INTO candidates
                (name, email, phone, resume_path, resume_text, skills, experience_years, education, work_history, uploaded_by_empid, region,languages, certifications, achievements)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ''', (
                candidate_name,
                candidate_email,
                normalize_phone(parsed_data.get('phone', '')),
                db_file_path,  # Use db_file_path for database storage
                parsed_data.get('resume_text', ''),
                json.dumps(parsed_data.get('skills', [])),
                parsed_data.get('experience_years', 0),
                json.dumps(parsed_data.get('education', [])),
                json.dumps(parsed_data.get('work_history', [])),
                uploaded_by,
                region,
                json.dumps(parsed_data.get('languages', [])),
                json.dumps(parsed_data.get('certifications', [])),
                json.dumps(parsed_data.get('achievements', []))
            ))
            candidate_id = cursor.lastrowid

        conn.commit()

        # Calculate ATS match score in thread pool to avoid blocking
        def calculate_ats_score():
            ats = ATSService()
            return ats.calculate_match_score(parsed_data, job['description'], custom_prompt)

        match_result = await asyncio.to_thread(calculate_ats_score)

        # Determine status based on score
        resume_threshold = int(os.getenv('RESUME_THRESHOLD', 50))
        print(resume_threshold)
        #status = 'qualified' if match_result['score'] >= 50 else 'rejected'
        status = 'qualified' if match_result['score'] >= resume_threshold else 'rejected'
        # Create application - track manager (if logged in, otherwise NULL)
        manager_id = current_user["empid"] if current_user else None

        # Extract extraction_details and score_breakdown from match_result
        extraction_details = match_result.get('extraction_details', {})
        score_breakdown = extraction_details.get('score_breakdown', {}) if extraction_details else {}

        cursor.execute('''
            INSERT INTO applications (candidate_id, job_id, match_score, match_explanation, status, manager_id, strengths, areas_of_improvement, extraction_details, score_breakdown)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ''', (
            candidate_id,
            job_id,
            match_result['score'],
            match_result['explanation'],
            status,
            manager_id,  # NULL if public application
            json.dumps(match_result.get('strengths', [])),
            json.dumps(match_result.get('gaps', [])),
            json.dumps(extraction_details),
            json.dumps(score_breakdown)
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


# Bulk upload storage (in-memory, use Redis in production)
bulk_upload_status = {}


@app.post("/api/applications/bulk/check-duplicates")
async def check_duplicate_candidates(
    files: List[UploadFile] = File(...),
    access_token: str = Cookie(None)
):
    """Check if any candidates already exist in database before bulk upload"""
    current_user = get_current_user(access_token)
    from resume_parser import ResumeParserService
    
    duplicates = []
    new_candidates = []
    
    for idx, file in enumerate(files):
        try:
            # Save file temporarily
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            random_str = secrets.token_hex(4)
            file_extension = os.path.splitext(file.filename)[1].lower()
            filename = f"temp_{random_str}_{timestamp}_{idx}{file_extension}"
            temp_path = os.path.join(UPLOADS_DIR, filename)
            
            content = await file.read()
            with open(temp_path, "wb") as f:
                f.write(content)
            
            # Parse resume to extract email
            def parse_for_email():
                parser = ResumeParserService()
                return parser.parse_resume_file(temp_path)
            
            parsed_data = await asyncio.to_thread(parse_for_email)
            candidate_email = parsed_data.get('email')
            candidate_name = parsed_data.get('name')
            
            # Clean up temp file
            await asyncio.to_thread(os.remove, temp_path)
            
            if candidate_email:
                # Check if candidate exists
                conn = get_db_connection()
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    'SELECT id, name, email, created_at FROM candidates WHERE email = %s',
                    (candidate_email,)
                )
                existing = cursor.fetchone()
                conn.close()
                
                if existing:
                    duplicates.append({
                        'index': idx,
                        'fileName': file.filename,
                        'email': candidate_email,
                        'name': candidate_name,
                        'existingName': existing['name'],
                        'existingId': existing['id'],
                        'existingSince': existing['created_at'].isoformat() if existing['created_at'] else None
                    })
                else:
                    new_candidates.append({
                        'index': idx,
                        'fileName': file.filename,
                        'email': candidate_email,
                        'name': candidate_name
                    })
            else:
                new_candidates.append({
                    'index': idx,
                    'fileName': file.filename,
                    'email': None,
                    'name': candidate_name,
                    'warning': 'Could not extract email'
                })
                
        except Exception as e:
            new_candidates.append({
                'index': idx,
                'fileName': file.filename,
                'error': str(e)
            })
    
    return {
        'duplicates': duplicates,
        'new_candidates': new_candidates,
        'total': len(files),
        'duplicate_count': len(duplicates),
        'new_count': len(new_candidates)
    }


@app.post("/api/applications/bulk")
async def submit_bulk_applications(
    background_tasks: BackgroundTasks,
    job_id: int = Form(...),
    files: List[UploadFile] = File(...),
    custom_prompt: Optional[str] = Form(None),
    duplicate_action: Optional[str] = Form('skip'),  # skip, overwrite, or keep_both
    access_token: str = Cookie(None)
):
    """Submit multiple job applications with resume uploads - processes in background"""
    current_user = get_current_user(access_token)
    
    # Validate file count
    if len(files) > 10:
        raise HTTPException(status_code=400, detail="Maximum 10 files allowed")
    
    # Validate file formats
    allowed_extensions = ['.pdf', '.docx', '.doc']
    for file in files:
        file_extension = os.path.splitext(file.filename)[1].lower()
        if file_extension not in allowed_extensions:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid file format: {file.filename}. Only PDF and DOCX files are accepted"
            )
    
    # Check if job exists
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute('SELECT * FROM jobs WHERE id = %s AND is_active = 1', (job_id,))
    job = cursor.fetchone()
    conn.close()
    
    if not job:
        raise HTTPException(status_code=404, detail="Job not found or inactive")
    
    # Generate batch ID
    batch_id = f"batch_{secrets.token_hex(8)}_{int(datetime.now().timestamp())}"
    
    # Initialize batch status
    bulk_upload_status[batch_id] = {
        'total': len(files),
        'completed': 0,
        'failed': 0,
        'processing': 0,
        'items': []
    }
    
    # Save files and prepare for background processing
    saved_files = []
    
    # --- DATE-WISE FOLDER STRUCTURE FOR BULK RESUMES ---
    dynamic_date_folder = datetime.now().strftime("%Y-%m-%d")
    os.makedirs(os.path.join(UPLOADS_DIR, dynamic_date_folder), exist_ok=True)
    print(f"[Bulk Resume Upload] Date folder: {dynamic_date_folder}")
    
    db_resumepath = os.getenv('DB_RESUMEPATH', 'data/uploads/')
    
    for idx, file in enumerate(files):
        try:
            # Generate unique filename
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            random_str = secrets.token_hex(4)
            file_extension = os.path.splitext(file.filename)[1].lower()
            filename = f"{random_str}_{timestamp}_{idx}{file_extension}"
            
            # Full file path for saving (with date folder)
            file_path = os.path.join(UPLOADS_DIR, dynamic_date_folder, filename)
            
            # Database path (relative path for DB storage)
            db_file_path = f"{db_resumepath}{dynamic_date_folder}/{filename}"
            print(f"[Bulk Resume Upload] File {idx}: {file_path} -> DB: {db_file_path}")
            
            # Save file
            content = await file.read()
            with open(file_path, "wb") as f:
                f.write(content)
            
            saved_files.append({
                'original_name': file.filename,
                'file_path': file_path,
                'db_file_path': db_file_path,  # Add db_file_path for database storage
                'index': idx
            })
            
            # Initialize item status
            bulk_upload_status[batch_id]['items'].append({
                'index': idx,
                'fileName': file.filename,
                'status': 'queued',
                'result': None,
                'error': None
            })
            
        except Exception as e:
            bulk_upload_status[batch_id]['items'].append({
                'index': idx,
                'fileName': file.filename,
                'status': 'failed',
                'result': None,
                'error': f"Failed to save file: {str(e)}"
            })
            bulk_upload_status[batch_id]['failed'] += 1
    
    # Add background task to process all files
    background_tasks.add_task(
        process_bulk_resumes,
        batch_id,
        saved_files,
        job_id,
        job,
        custom_prompt,
        current_user,
        duplicate_action
    )
    
    return {
        "batch_id": batch_id,
        "total_files": len(files),
        "message": "Bulk upload started. Processing in background."
    }


async def process_bulk_resumes(batch_id, saved_files, job_id, job, custom_prompt, current_user, duplicate_action='skip'):
    """Background task to process multiple resumes"""
    from resume_parser import ResumeParserService
    from ats_service import ATSService
    
    for file_info in saved_files:
        idx = file_info['index']
        file_path = file_info['file_path']
        db_file_path = file_info.get('db_file_path', file_path)  # Use db_file_path for database storage
        original_name = file_info['original_name']
        
        # Update status to processing
        bulk_upload_status[batch_id]['items'][idx]['status'] = 'processing'
        bulk_upload_status[batch_id]['processing'] = 1
        
        try:
            # Parse resume in thread pool
            def parse_resume():
                parser = ResumeParserService()
                return parser.parse_resume_file(file_path)
            
            parsed_data = await asyncio.to_thread(parse_resume)
            
            candidate_name = parsed_data.get('name')
            candidate_email = parsed_data.get('email')
            
            if not candidate_name or not candidate_email:
                raise Exception("Could not extract name and email from resume")
            
            # Check if candidate exists first
            def check_existing():
                conn = get_db_connection()
                cursor = conn.cursor(dictionary=True)
                cursor.execute('SELECT * FROM candidates WHERE email = %s', (candidate_email,))
                existing = cursor.fetchone()
                conn.close()
                return existing
            
            existing_candidate = await asyncio.to_thread(check_existing)
            
            # Handle duplicate based on action
            if existing_candidate and duplicate_action == 'skip':
                # Skip this candidate
                bulk_upload_status[batch_id]['items'][idx]['status'] = 'skipped'
                bulk_upload_status[batch_id]['items'][idx]['error'] = f'Candidate already exists: {candidate_email}'
                bulk_upload_status[batch_id]['failed'] += 1
                continue
            
            # Database operations in thread pool
            def db_operations():
                conn = get_db_connection()
                cursor = conn.cursor(dictionary=True)
                
                if existing_candidate:
                    candidate_id = existing_candidate['id']
                    
                    if duplicate_action == 'overwrite':
                        # Update existing candidate
                        cursor.execute('''
                            UPDATE candidates
                            SET name = %s, phone = %s, resume_path = %s, resume_text = %s,
                                skills = %s, experience_years = %s, education = %s, work_history = %s,
                                languages = %s, certifications = %s, achievements = %s
                            WHERE id = %s
                        ''', (
                            candidate_name,
                            parsed_data.get('phone', ''),
                            db_file_path,  # Use db_file_path for database storage
                            parsed_data.get('resume_text', ''),
                            json.dumps(parsed_data.get('skills', [])),
                            parsed_data.get('experience_years', 0),
                            json.dumps(parsed_data.get('education', [])),
                            json.dumps(parsed_data.get('work_history', [])),
                            json.dumps(parsed_data.get('languages', [])),
                            json.dumps(parsed_data.get('certifications', [])),
                            json.dumps(parsed_data.get('achievements', [])),
                            candidate_id
                        ))
                    # If 'keep_both', we'll create a new candidate below
                else:
                    candidate_id = None
                
                # Create new candidate if doesn't exist or keep_both action
                if not existing_candidate or duplicate_action == 'keep_both':
                    # Create new candidate
                    cursor.execute('''
                        INSERT INTO candidates
                        (name, email, phone, resume_path, resume_text, skills, experience_years, 
                         education, work_history, uploaded_by_empid, region, languages, certifications, achievements)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ''', (
                        candidate_name,
                        candidate_email,
                        parsed_data.get('phone', ''),
                        db_file_path,  # Use db_file_path for database storage
                        parsed_data.get('resume_text', ''),
                        json.dumps(parsed_data.get('skills', [])),
                        parsed_data.get('experience_years', 0),
                        json.dumps(parsed_data.get('education', [])),
                        json.dumps(parsed_data.get('work_history', [])),
                        current_user["empid"],
                        current_user["region"],
                        json.dumps(parsed_data.get('languages', [])),
                        json.dumps(parsed_data.get('certifications', [])),
                        json.dumps(parsed_data.get('achievements', []))
                    ))
                    candidate_id = cursor.lastrowid
                
                conn.commit()
                conn.close()
                return candidate_id
            
            candidate_id = await asyncio.to_thread(db_operations)
            
            # Calculate ATS score in thread pool
            def calculate_ats():
                ats = ATSService()
                return ats.calculate_match_score(parsed_data, job['description'], custom_prompt)
            
            match_result = await asyncio.to_thread(calculate_ats)
            
            # Determine status
            resume_threshold = int(os.getenv('RESUME_THRESHOLD', 50))
            status = 'qualified' if match_result['score'] >= resume_threshold else 'rejected'
            
            # Create application in thread pool
            def create_application():
                conn = get_db_connection()
                cursor = conn.cursor(dictionary=True)
                
                # Extract strengths, gaps, and extraction details from match_result
                strengths = match_result.get('strengths', [])
                gaps = match_result.get('gaps', [])
                extraction_details = match_result.get('extraction_details', {})
                score_breakdown = extraction_details.get('score_breakdown', {}) if extraction_details else {}
                
                cursor.execute('''
                    INSERT INTO applications (candidate_id, job_id, match_score, match_explanation, status, manager_id, strengths, areas_of_improvement, extraction_details, score_breakdown)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ''', (
                    candidate_id,
                    job_id,
                    match_result['score'],
                    match_result['explanation'],
                    status,
                    current_user["empid"],
                    json.dumps(strengths),
                    json.dumps(gaps),
                    json.dumps(extraction_details),
                    json.dumps(score_breakdown)
                ))
                application_id = cursor.lastrowid
                conn.commit()
                conn.close()
                return application_id
            
            application_id = await asyncio.to_thread(create_application)
            
            # Update status to completed
            bulk_upload_status[batch_id]['items'][idx]['status'] = 'completed'
            bulk_upload_status[batch_id]['items'][idx]['result'] = {
                'application_id': application_id,
                'candidate_id': candidate_id,
                'match_score': match_result['score'],
                'status': status
            }
            bulk_upload_status[batch_id]['completed'] += 1
            
        except Exception as e:
            # Update status to failed
            bulk_upload_status[batch_id]['items'][idx]['status'] = 'failed'
            bulk_upload_status[batch_id]['items'][idx]['error'] = str(e)
            bulk_upload_status[batch_id]['failed'] += 1
            
            # Clean up file on error in thread pool
            async def cleanup_file():
                try:
                    if os.path.exists(file_path):
                        await asyncio.to_thread(os.remove, file_path)
                except:
                    pass
            
            await cleanup_file()
        
        finally:
            bulk_upload_status[batch_id]['processing'] = 0


@app.get("/api/applications/bulk/{batch_id}/status")
async def get_bulk_upload_status(batch_id: str, access_token: str = Cookie(None)):
    """Get status of bulk upload batch"""
    current_user = get_current_user(access_token)
    
    if batch_id not in bulk_upload_status:
        raise HTTPException(status_code=404, detail="Batch not found")
    
    return bulk_upload_status[batch_id]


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
    access_token: str = Cookie(None)):
    """Get dashboard KPI metrics filtered by user hierarchy"""
    current_user = get_current_user(access_token)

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
    access_token: str = Cookie(None)):
    """Get paginated candidates list with application data filtered by user hierarchy"""
    current_user = get_current_user(access_token)
    print("printing currentUser from backend",current_user)
    if access_token:
        print("printing access_token", access_token[:20] + "...")  # Only print first 20 chars for security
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
            hr.name as uploaded_by_name,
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
             ORDER BY a2.applied_at DESC LIMIT 1) as interview_id,
            (SELECT cil.status FROM candidate_invite_log cil
             WHERE cil.candidate_id = c.id
             ORDER BY cil.invited_at DESC LIMIT 1) as invite_status,
            (SELECT cil.source FROM candidate_invite_log cil
             WHERE cil.candidate_id = c.id
             ORDER BY cil.invited_at DESC LIMIT 1) as invite_source
        FROM candidates c
        LEFT JOIN hr_login hr ON c.uploaded_by_empid = hr.empid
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
            "status": current_status,
            "applicationId": c['application_id'],
            "interviewId": c['interview_id'],
            "uploadedBy": c['uploaded_by_name'] or 'Unknown',
            "uploadedByEmpid": c['uploaded_by_empid'],
            "inviteStatus": c['invite_status'] or None,
            "inviteSource": c['invite_source'] or None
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
    search: str = "",
    hr_filter: str = "all",
    sort_by: str = "date",
    access_token: str = Cookie(None)):
    """Get paginated assessments list filtered by user hierarchy with search and sorting"""
    current_user = get_current_user(access_token)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    offset = (page - 1) * limit

    # Get accessible employee IDs based on hierarchy
    accessible_empids = get_accessible_empids(
        current_user["empid"], current_user["role"])

    # Build WHERE clause for filtering
    where_conditions = []
    
    if current_user["role"] != 0:  # Non-admin users see only their hierarchy
        empid_list = ','.join(map(str, accessible_empids))
        where_conditions.append(f"i.manager_id IN ({empid_list})")
    
    # HR filter
    if hr_filter != "all":
        where_conditions.append(f"c.uploaded_by_empid = {int(hr_filter)}")
    
    # Search filter
    if search.strip():
        search_term = search.strip()
        where_conditions.append(f"(c.name LIKE '%{search_term}%' OR c.email LIKE '%{search_term}%')")
    
    # Status filter
    if status != "all":
        if status == "completed":
            where_conditions.append("i.status = 'completed'")
        elif status == "in_progress":
            where_conditions.append("i.status IN ('in_progress', 'started')")
        elif status == "rejected":
            where_conditions.append("a.match_score < 50")
        elif status == "accepted":
            where_conditions.append("a.match_score >= 50")
    
    where_clause = "WHERE " + " AND ".join(where_conditions) if where_conditions else ""
    
    # Sorting
    order_by = "ORDER BY i.started_at DESC"  # Default
    if sort_by == "name":
        order_by = "ORDER BY c.name ASC"
    elif sort_by == "score":
        order_by = "ORDER BY calculated_score DESC"
    elif sort_by == "date":
        order_by = "ORDER BY i.started_at DESC"

    # Get interviews with candidate name and uploaded HR info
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
            c.uploaded_by_empid,
            hr.name as uploaded_by_name,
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
        LEFT JOIN hr_login hr ON c.uploaded_by_empid = hr.empid
        {where_clause}
        {order_by}
        LIMIT %s OFFSET %s
    """

    cursor.execute(query, (limit, offset))
    interviews = cursor.fetchall()
    
    # Count query
    count_query = f"""
        SELECT COUNT(*) as cnt 
        FROM interview i
        LEFT JOIN applications a ON i.application_id = a.id
        LEFT JOIN candidates c ON a.candidate_id = c.id
        LEFT JOIN jobs j ON a.job_id = j.id
        {where_clause}
    """
    cursor.execute(count_query)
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
            "jobDepartment": i['job_type'] or i['job_region'] or 'Not Specified',
            "jobRegion": i['job_region'] or 'Not Specified',
            "matchScore": i['match_score'] or 0.0,
            "score": actual_score,
            "maxScore": max_score,
            "status": status,
            "createdAt": i['createdAt'],
            "hasRecordings": bool(i['hasRecordings']),
            "uploadedBy": i['uploaded_by_name'] or 'Unknown',
            "uploadedByEmpid": i['uploaded_by_empid']
        })

    return {
        "items": items,
        "page": page,
        "limit": limit,
        "total": total
    }

@app.post("/api/assessments/batch")
async def get_assessments_batch(request: Request):
    """Get multiple assessments in a single request for export"""
    body = await request.json()
    assessment_ids = body.get('ids', [])

    if not assessment_ids:
        return {"assessments": []}

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Create placeholders for IN clause
    placeholders = ','.join(['%s'] * len(assessment_ids))

    # Get all interviews with application and job data
    cursor.execute(f"""
        SELECT
            i.*,
            a.match_score,
            a.match_explanation,
            j.title as job_title,
            c.name as candidate_name,
            c.email as candidate_email,
            c.phone as candidate_phone,
            c.region as candidate_region
        FROM interview i
        LEFT JOIN applications a ON i.application_id = a.id
        LEFT JOIN jobs j ON a.job_id = j.id
        LEFT JOIN candidates c ON a.candidate_id = c.id
        WHERE i.id IN ({placeholders})
    """, tuple(assessment_ids))
    interviews = cursor.fetchall()

    result_assessments = []

    for interview in interviews:
        assessment_id = interview['id']

        # Get questions with answers
        cursor.execute("""
            SELECT
                q.id as question_id,
                q.seq,
                q.text as question_text,
                a.id as answer_id,
                a.score as answer_score,
                a.verdict
            FROM question q
            LEFT JOIN answer a ON q.id = a.question_id
            WHERE q.interview_id = %s
            ORDER BY q.seq
        """, (assessment_id,))
        questions = cursor.fetchall()

        # Calculate metrics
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
            total_score += score

            score_percent = (score / max_q_score * 100) if max_q_score > 0 else 0

            if score_percent >= 80:
                good_count += 1
            elif score_percent >= 40:
                average_count += 1
            else:
                below_count += 1

            # Get transcript segments
            transcript_segments = []
            if q['answer_id']:
                cursor.execute("""
                    SELECT timestamp, text, is_final
                    FROM transcript_chunk
                    WHERE answer_id = %s
                    ORDER BY timestamp
                """, (q['answer_id'],))
                transcripts = cursor.fetchall()
                transcript_segments = [
                    {
                        'timestamp': t['timestamp'].isoformat() if t['timestamp'] else None,
                        'text': t['text'],
                        'is_final': bool(t['is_final'])
                    }
                    for t in transcripts
                ]

            answers_list.append({
                'id': q['answer_id'],
                'question': q['question_text'],
                'score': score,
                'scorePercent': score_percent,
                'verdict': q['verdict'],
                'transcriptSegments': transcript_segments
            })

        # Count warnings
        cursor.execute("""
            SELECT COUNT(*) as warning_count
            FROM proctor_event
            WHERE interview_id = %s AND event_type IN ('warning', 'critical')
        """, (assessment_id,))
        warning_result = cursor.fetchone()
        warning_count = warning_result['warning_count'] if warning_result else 0

        # Get feedback
        feedback_data = {}
        if interview.get('feedback'):
            try:
                feedback_data = json.loads(interview['feedback'])
            except:
                feedback_data = {'aiOverall': interview.get('feedback', '')}

        # Build assessment object
        overall_score_percent = (total_score / max_score * 100) if max_score > 0 else 0

        result_assessments.append({
            'id': assessment_id,
            'candidate': {
                'name': interview['candidate_name'],
                'email': interview['candidate_email'],
                'phone': interview['candidate_phone'],
                'position': interview.get('job_title'),
                'region': interview.get('candidate_region')
            },
            'jobTitle': interview['job_title'],
            'overallScore': total_score,
            'maxScore': max_score,
            'overallScorePercent': overall_score_percent,
            'status': interview.get('status', 'completed'),
            'matchScore': float(interview['match_score']) if interview.get('match_score') else None,
            'metrics': {
                'good': good_count,
                'average': average_count,
                'below': below_count,
                'warnings': warning_count
            },
            'feedback': feedback_data,
            'answers': answers_list,
            'topicBreakdown': [],  # Can be added if needed
            'createdAt': interview['created_at'].isoformat() if interview.get('created_at') else None
        })

    conn.close()


    return {"assessments": result_assessments}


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
            "position": interview['job_title'] or "N/A",
            "photo_path": interview.get('candidate_photo_path') or None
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


class CandidatePhotoCapture(BaseModel):
    photo_base64: str  # Base64 encoded image data


@app.post("/api/interviews/{interview_id}/capture-photo")
async def capture_candidate_photo(interview_id: int, photo_data: CandidatePhotoCapture):
    """Capture and save candidate photo during assessment"""
    import base64
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Verify interview exists
    cursor.execute("SELECT id FROM interview WHERE id = %s", (interview_id,))
    interview = cursor.fetchone()
    if not interview:
        conn.close()
        raise HTTPException(status_code=404, detail="Interview not found")
    
    try:
        # Create date-wise folder structure
        today = datetime.now().strftime('%Y-%m-%d')
        date_folder = Path(FRAMES_DIR) / today
        date_folder.mkdir(parents=True, exist_ok=True)
        
        # Generate unique filename
        timestamp = datetime.now().strftime('%H%M%S')
        filename = f"candidate_{interview_id}_{timestamp}.jpg"
        
        # Physical path for saving
        physical_path = date_folder / filename
        
        # DB path (relative path for storage)
        db_path = f"{DB_FRAMESPATH}{today}/{filename}"
        
        # Decode and save the image
        # Remove data URL prefix if present
        photo_base64 = photo_data.photo_base64
        if ',' in photo_base64:
            photo_base64 = photo_base64.split(',')[1]
        
        image_data = base64.b64decode(photo_base64)
        
        with open(physical_path, 'wb') as f:
            f.write(image_data)
        
        # Update interview record with photo path
        cursor.execute(
            "UPDATE interview SET candidate_photo_path = %s WHERE id = %s",
            (db_path, interview_id)
        )
        conn.commit()
        
        print(f"📸 Candidate photo saved: {db_path} for interview {interview_id}")
        
        conn.close()
        return {
            "success": True,
            "message": "Photo captured successfully",
            "photo_path": db_path
        }
        
    except Exception as e:
        conn.close()
        print(f"❌ Error capturing photo: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to capture photo: {str(e)}")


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

    # Update candidate_invite_log status to 'interviewed'
    cursor.execute("""
        SELECT application_id FROM interview WHERE id = %s
    """, (interview_id,))
    interview_data = cursor.fetchone()
    
    if interview_data and interview_data['application_id']:
        cursor.execute("""
            UPDATE candidate_invite_log
            SET status = 'interviewed', 
                interview_completed_at = %s,
                updated_at = NOW()
            WHERE application_id = %s
        """, (datetime.now(), interview_data['application_id']))
        logger.info(f"✅ Updated candidate invite status to 'interviewed' for application {interview_data['application_id']}")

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
    import asyncio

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
    
    # Run greeting generation in thread pool to avoid blocking
    greeting_text = await asyncio.to_thread(
        gemini.generate_greeting,
        candidate_name, job_title, language
    )

    # Generate TTS audio for greeting in thread pool
    audio_base64 = await asyncio.to_thread(
        gemini.text_to_speech,
        greeting_text, language=language
    )

    return {
        "greeting": greeting_text,
        "audio": audio_base64,
        "candidate_name": candidate_name,
        "job_title": job_title
    }


@app.post("/api/interviews/{interview_id}/questions/generate")
async def generate_question(interview_id: int, params: QuestionGenerate):
    from gemini_service import GeminiService
    import asyncio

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
    SELECT j.title as job_title, j.question_generation_type
    FROM interview i
    LEFT JOIN applications a ON i.application_id = a.id
    LEFT JOIN jobs j ON a.job_id = j.id
    WHERE i.id = %s""", (interview_id,))
    interview_data = cursor.fetchone()
    question_generation_type = interview_data.get("question_generation_type", "dynamic") if interview_data else "dynamic"
    job_title = interview_data['job_title'] if interview_data and interview_data['job_title'] else "Telesales"

    # Determine question type based on current count
    if question_number <= resume_count:
        question_type = "resume"
    elif question_number <= resume_count + technical_count:
        question_type = "technical"
    else:
        question_type = "hr"
    
    # Generate question using Gemini in thread pool to avoid blocking
    question_text = await asyncio.to_thread(
        gemini.generate_question,
        difficulty=params.difficulty,
        language=params.language,
        job_role=job_title,
        question_number=question_number,
        total_questions=total_questions,
        question_type=question_type,
        question_generation_type=question_generation_type
    )

    # Generate TTS audio with the selected language in thread pool
    audio_base64 = await asyncio.to_thread(
        gemini.text_to_speech,
        question_text, language=params.language
    )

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
    dynamic_date_folder = datetime.now().strftime("%Y-%m-%d")
    print("dynamic_date_folderrrrrrr",dynamic_date_folder)
    #file_location = os.path.join(MEDIA_DIR, dynamic_date_folder,filename)
    file_location = os.path.join(MEDIA_DIR,dynamic_date_folder,filename)
    print("file_locationssssss", file_location)
    db_videopath = os.getenv('DB_VIDEOPATH', 'data/media/')
    print("db_videopathhhh",db_videopath)
    database_file_location = file_location.split('/')[-1]
    print("database_file_locationnnnnnnnn",database_file_location)
    db_insert_path = str(db_videopath + dynamic_date_folder + '/' + database_file_location)
    print("DB INsert PATHHHHHH",db_insert_path)
    print("file locationnnnnn",file_location)
    cropped_filename = f"cropped_{filename}"
    #cropped_location = f"data/media/cropped_{filename}"
    cropped_location = os.path.join(MEDIA_DIR,dynamic_date_folder, cropped_filename)
    print(cropped_location)

    # Write uploaded recording without blocking the event loop
    def _write_recording():
        os.makedirs(os.path.join(MEDIA_DIR, dynamic_date_folder), exist_ok=True)
        print("_write_recording_checkkkkkk",os.path.join(MEDIA_DIR, dynamic_date_folder))
        with open(file_location, "wb+") as file_object:
            file_object.write(file_content)


    file_content = await file.read()
    await asyncio.to_thread(_write_recording)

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

    def _evaluate_answer_task():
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

    async def evaluate_answer_task():
        await asyncio.to_thread(_evaluate_answer_task)

    # Run evaluation off the main event loop so other users are not blocked
    asyncio.create_task(evaluate_answer_task())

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
        # Run YOLO analysis in a thread to avoid blocking the event loop
        violations = await asyncio.to_thread(
            get_yolo_proctor().analyze_frame,
            event.frame_base64
        )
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


@app.websocket("/ws/stt/{interview_id}")
async def stt_websocket(websocket: WebSocket, interview_id: int, language: str = "english"):
    """WebSocket endpoint for Google Cloud Speech-to-Text streaming"""
    from speech_service import GoogleCloudSTTService
    import queue
    import threading
    
    await websocket.accept()
    print(f"🎙️ STT WebSocket connected for interview {interview_id}, language: {language}")
    print(f"🌐 Using Google Cloud Speech-to-Text API")
    
    try:
        # Initialize STT service
        stt_service = GoogleCloudSTTService()
        
        # Audio buffer queue (thread-safe)
        audio_queue = queue.Queue()
        stop_flag = threading.Event()
        
        # Generator for audio chunks
        def audio_generator():
            while not stop_flag.is_set():
                try:
                    audio_chunk = audio_queue.get(timeout=0.1)
                    if audio_chunk is None:
                        break
                    yield audio_chunk
                except queue.Empty:
                    continue
        
        # Run STT in a separate thread
        transcripts_queue = asyncio.Queue()
        loop = asyncio.get_event_loop()  # Get event loop from main thread
        
        def run_stt():
            try:
                for result in stt_service.streaming_recognize_sync(audio_generator(), language):
                    # Put result in async queue using the main thread's event loop
                    asyncio.run_coroutine_threadsafe(
                        transcripts_queue.put(result),
                        loop
                    )
                    
                    # Save final transcripts to database
                    if result['is_final']:
                        conn = get_db_connection()
                        cursor = conn.cursor(dictionary=True)
                        
                        cursor.execute(
                            "SELECT id FROM question WHERE interview_id = %s ORDER BY seq DESC LIMIT 1",
                            (interview_id,)
                        )
                        current_question = cursor.fetchone()
                        
                        if current_question:
                            question_id = current_question['id']
                            
                            cursor.execute(
                                "SELECT id FROM answer WHERE question_id = %s AND interview_id = %s",
                                (question_id, interview_id)
                            )
                            answer = cursor.fetchone()
                            
                            if not answer:
                                cursor.execute(
                                    '''INSERT INTO answer (question_id, interview_id, start_time)
                                       VALUES (%s, %s, %s)''',
                                    (question_id, interview_id, datetime.now())
                                )
                                answer_id = cursor.lastrowid
                            else:
                                answer_id = answer['id']
                            
                            cursor.execute(
                                '''INSERT INTO transcript_chunk (answer_id, timestamp, text, is_final)
                                   VALUES (%s, %s, %s, %s)''',
                                (answer_id, datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 
                                 result['text'], result['is_final'])
                            )
                            
                            conn.commit()
                           # close_db_connection(conn)
                            conn.close()
                            print(f"✓ Saved transcript: {result['text'][:50]}...")
            except Exception as e:
                print(f"❌ STT thread error: {e}")
                import traceback
                traceback.print_exc()
        
        # Start STT thread
        stt_thread = threading.Thread(target=run_stt, daemon=True)
        stt_thread.start()
        
        # Handle incoming messages and send transcripts
        async def handle_websocket():
            while True:
                try:
                    message = await websocket.receive()
                    
                    if 'bytes' in message:
                        # Audio data - put in queue
                        audio_data = message['bytes']
                        audio_queue.put(audio_data)
                        
                    elif 'text' in message:
                        msg = json.loads(message['text'])
                        
                        if msg.get('type') == 'start':
                            print(f"🎙️ Google Cloud STT started for interview {interview_id}")
                            await websocket.send_json({
                                'type': 'started',
                                'message': 'Google Cloud Speech-to-Text active'
                            })
                            
                        elif msg.get('type') == 'stop':
                            print(f"🛑 STT stopped for interview {interview_id}")
                            audio_queue.put(None)
                            stop_flag.set()
                            break
                            
                except WebSocketDisconnect:
                    audio_queue.put(None)
                    stop_flag.set()
                    break
                except Exception as e:
                    print(f"❌ WebSocket receive error: {e}")
                    break
        
        # Send transcripts to client
        async def send_transcripts():
            while not stop_flag.is_set():
                try:
                    result = await asyncio.wait_for(transcripts_queue.get(), timeout=0.1)
                    await websocket.send_json({
                        'type': 'transcript_update',
                        'text': result['text'],
                        'is_final': result['is_final'],
                        'confidence': result['confidence'],
                        'language': result['language']
                    })
                except asyncio.TimeoutError:
                    continue
                except Exception as e:
                    print(f"❌ Send transcript error: {e}")
                    break
        
        # Run both tasks concurrently
        await asyncio.gather(
            handle_websocket(),
            send_transcripts()
        )
        
    except Exception as e:
        print(f"❌ STT WebSocket error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        stop_flag.set()
        print(f"🔌 STT WebSocket disconnected for interview {interview_id}")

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

    db_resume_path = candidate['resume_path']
    print(f"[Resume View] DB resume path: {db_resume_path}")
    
    # Construct full file path using DIRRESUMEPATH
    # DB stores: data/uploads/2026-01-20/filename.pdf
    # Full path: /home/dssllmai/hra/data/uploads/2026-01-20/filename.pdf
    dir_resume_path = os.getenv('DIRRESUMEPATH', '/home/dssllmai/hra')
    full_resume_path = os.path.join(dir_resume_path, db_resume_path)
    print(f"[Resume View] Full resume path: {full_resume_path}")
    
    if not os.path.exists(full_resume_path):
        # Fallback: try the db_resume_path directly (for old records)
        if os.path.exists(db_resume_path):
            full_resume_path = db_resume_path
        else:
            raise HTTPException(status_code=404, detail="Resume file not found")

    # Return the URL path that can be accessed via the /data mount
    # URL format: BASE_URL/data/uploads/2026-01-20/filename.pdf
    base_url = os.getenv('BASE_URL', 'http://localhost:8000')
    file_url = f"{base_url}/{db_resume_path}"
    print(f"[Resume View] File URL: {file_url}")

    return {
        "candidate_name": candidate['name'],
        "resume_url": file_url,
        "resume_path": full_resume_path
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

    db_resume_path = candidate['resume_path']
    print(f"[Resume Download] DB resume path: {db_resume_path}")
    
    # Construct full file path using DIRRESUMEPATH
    dir_resume_path = os.getenv('DIRRESUMEPATH', '/home/dssllmai/hra')
    full_resume_path = os.path.join(dir_resume_path, db_resume_path)
    print(f"[Resume Download] Full resume path: {full_resume_path}")

    if not os.path.exists(full_resume_path):
        # Fallback: try the db_resume_path directly (for old records)
        if os.path.exists(db_resume_path):
            full_resume_path = db_resume_path
        else:
            raise HTTPException(status_code=404, detail="Resume file not found")

    # Get file extension
    file_ext = os.path.splitext(full_resume_path)[1]
    filename = f"{candidate['name']}_resume{file_ext}"

    return FileResponse(
        path=full_resume_path,
        filename=filename,
        media_type='application/octet-stream'
    )




# ==================== CANDIDATE INVITE MANAGEMENT ====================

@app.post("/api/candidates/{candidate_id}/generate-invite")
async def generate_invite_link(
    candidate_id: int,
    access_token: str = Cookie(None)
):
    """Generate unique invite link for candidate assessment"""
    current_user = get_current_user(access_token)
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get candidate details
    cursor.execute('SELECT * FROM candidates WHERE id = %s', (candidate_id,))
    candidate = cursor.fetchone()
    
    if not candidate:
        conn.close()
        raise HTTPException(status_code=404, detail="Candidate not found")
    
    # Get latest application for this candidate
    cursor.execute('''
        SELECT id, job_id FROM applications 
        WHERE candidate_id = %s 
        ORDER BY applied_at DESC LIMIT 1
    ''', (candidate_id,))
    application = cursor.fetchone()
    
    if not application:
        conn.close()
        raise HTTPException(status_code=404, detail="No application found for this candidate")
    
    # Generate unique token
    import hashlib
    timestamp = datetime.now().isoformat()
    token_string = f"{candidate_id}_{application['id']}_{application['job_id']}_{current_user['empid']}_{timestamp}"
    invite_token = hashlib.sha256(token_string.encode()).hexdigest()  # Full 64-char token
    
    # Check if invite already exists for this candidate and application
    cursor.execute('''
        SELECT id, invite_token, status FROM candidate_invite_log 
        WHERE candidate_id = %s AND application_id = %s
        ORDER BY invited_at DESC LIMIT 1
    ''', (candidate_id, application['id']))
    existing_invite = cursor.fetchone()
    
    if existing_invite:
        # Update existing invite
        cursor.execute('''
            UPDATE candidate_invite_log 
            SET source = 'generated_link', status = 'invited', invited_at = NOW(), updated_at = NOW()
            WHERE id = %s
        ''', (existing_invite['id'],))
        invite_token = existing_invite['invite_token']
    else:
        # Create new invite log
        cursor.execute('''
            INSERT INTO candidate_invite_log 
            (candidate_id, application_id, job_id, uploaded_by_empid, invite_token, source, status)
            VALUES (%s, %s, %s, %s, %s, 'generated_link', 'invited')
        ''', (candidate_id, application['id'], application['job_id'], current_user['empid'], invite_token))
    
    conn.commit()
    conn.close()
    
    # Generate the full invite URL - redirect to language selection page
    invite_base_url = os.getenv('INVITE_LINK', 'http://localhost:5173')
    invite_url = f"{invite_base_url}/interview?token={invite_token}"
    
    return {
        "success": True,
        "invite_url": invite_url,
        "token": invite_token,
        "candidate_name": candidate['name'],
        "message": "Invite link generated successfully"
    }


@app.get("/api/candidates/validate-invite/{token}")
async def validate_invite_token(token: str):
    """Validate invite token and return candidate/job details"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get invite log with candidate and job details
    cursor.execute('''
        SELECT 
            cil.*,
            c.name as candidate_name,
            c.email as candidate_email,
            c.phone as candidate_phone,
            j.title as job_title,
            j.id as job_id,
            a.id as application_id
        FROM candidate_invite_log cil
        JOIN candidates c ON cil.candidate_id = c.id
        JOIN jobs j ON cil.job_id = j.id
        JOIN applications a ON cil.application_id = a.id
        WHERE cil.invite_token = %s
    ''', (token,))
    
    invite = cursor.fetchone()
    
    if not invite:
        conn.close()
        raise HTTPException(status_code=404, detail="Invalid or expired invite link")
    
    # Check if already interviewed
    cursor.execute('''
        SELECT id, status FROM interview 
        WHERE application_id = %s
        ORDER BY started_at DESC LIMIT 1
    ''', (invite['application_id'],))
    existing_interview = cursor.fetchone()
    
    conn.close()
    
    # Determine if candidate can take assessment
    can_take_assessment = True
    message = "You can proceed with the assessment"
    
    if existing_interview:
        if existing_interview['status'] == 'completed':
            can_take_assessment = False
            message = "You have already completed this assessment"
        elif existing_interview['status'] in ['in_progress', 'started']:
            can_take_assessment = True
            message = "You can continue your assessment"
    
    return {
        "valid": True,
        "candidate_name": invite['candidate_name'],
        "candidate_email": invite['candidate_email'],
        "candidate_phone": invite['candidate_phone'],
        "job_title": invite['job_title'],
        "application_id": invite['application_id'],
        "candidate_id": invite['candidate_id'],
        "job_id": invite['job_id'],
        "can_take_assessment": can_take_assessment,
        "message": message,
        "invite_status": invite['status']
    }


@app.post("/api/candidates/{candidate_id}/send-whatsapp-invite")
async def send_whatsapp_invite(
    candidate_id: int,
    background_tasks: BackgroundTasks,
    access_token: str = Cookie(None)
):
    """Send WhatsApp invite to candidate"""
    current_user = get_current_user(access_token)
    
    # Check if WhatsApp is enabled
    whatsapp_enabled = os.getenv('WHATSAPP_ENABLED', 'false').lower() == 'true'
    if not whatsapp_enabled:
        raise HTTPException(status_code=503, detail="WhatsApp service is not configured")
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get candidate details
    cursor.execute('SELECT * FROM candidates WHERE id = %s', (candidate_id,))
    candidate = cursor.fetchone()
    
    if not candidate:
        conn.close()
        raise HTTPException(status_code=404, detail="Candidate not found")
    
    if not candidate['phone']:
        conn.close()
        raise HTTPException(status_code=400, detail="Candidate phone number not available")
    
    # Get latest application
    cursor.execute('''
        SELECT id, job_id FROM applications 
        WHERE candidate_id = %s 
        ORDER BY applied_at DESC LIMIT 1
    ''', (candidate_id,))
    application = cursor.fetchone()
    
    if not application:
        conn.close()
        raise HTTPException(status_code=404, detail="No application found for this candidate")
    
    # Generate or get existing token
    import hashlib
    timestamp = datetime.now().isoformat()
    token_string = f"{candidate_id}_{application['id']}_{application['job_id']}_{current_user['empid']}_{timestamp}"
    invite_token = hashlib.sha256(token_string.encode()).hexdigest()  # Full 64-char token
    
    # Check for existing invite
    cursor.execute('''
        SELECT id, invite_token FROM candidate_invite_log 
        WHERE candidate_id = %s AND application_id = %s
        ORDER BY invited_at DESC LIMIT 1
    ''', (candidate_id, application['id']))
    existing_invite = cursor.fetchone()
    
    if existing_invite:
        cursor.execute('''
            UPDATE candidate_invite_log 
            SET source = 'whatsapp', status = 'invited', invited_at = NOW(), updated_at = NOW()
            WHERE id = %s
        ''', (existing_invite['id'],))
        invite_token = existing_invite['invite_token']
    else:
        cursor.execute('''
            INSERT INTO candidate_invite_log 
            (candidate_id, application_id, job_id, uploaded_by_empid, invite_token, source, status)
            VALUES (%s, %s, %s, %s, %s, 'whatsapp', 'invited')
        ''', (candidate_id, application['id'], application['job_id'], current_user['empid'], invite_token))
    
    conn.commit()
    conn.close()
    
    # Generate invite URL - redirect to interview page
    invite_base_url = os.getenv('INVITE_LINK', 'http://localhost:5173')
    invite_url = f"{invite_base_url}/interview?token={invite_token}"
    
    # Send WhatsApp message in background
    def send_whatsapp_message():
        try:
            import requests
            
            whatsapp_api_url = os.getenv('WHATSAPP_API_URL')
            whatsapp_api_key = os.getenv('WHATSAPP_API_KEY')
            
            # Format phone number (remove spaces, add country code if needed)
            phone = candidate['phone'].replace(' ', '').replace('-', '')
            if not phone.startswith('+'):
                phone = '+91' + phone  # Default to India
            
            message = f"""Hello {candidate['name']},

You have been invited to complete an interview assessment.

Please click the link below to start:
{invite_url}

Best regards,
Matrimony HR Team"""
            
            # This is a placeholder - actual implementation depends on your WhatsApp API provider
            # Example for WhatsApp Business API:
            payload = {
                "phone": phone,
                "message": message
            }
            
            headers = {
                "Authorization": f"Bearer {whatsapp_api_key}",
                "Content-Type": "application/json"
            }
            
            response = requests.post(whatsapp_api_url, json=payload, headers=headers, timeout=10)
            return response.status_code == 200
            
        except Exception as e:
            print(f"Error sending WhatsApp: {e}")
            return False
    
    # Send in background
    success = await asyncio.to_thread(send_whatsapp_message)
    
    return {
        "success": success,
        "message": "WhatsApp invite sent successfully" if success else "Failed to send WhatsApp invite",
        "candidate_name": candidate['name'],
        "phone": candidate['phone']
    }


@app.post("/api/candidates/{candidate_id}/send-email-invite")
async def send_email_invite(
    candidate_id: int,
    background_tasks: BackgroundTasks,
    access_token: str = Cookie(None)
):
    """Send email invite to candidate"""
    current_user = get_current_user(access_token)
    
    # Check if SMTP is enabled
    smtp_enabled = os.getenv('SMTP_ENABLED', 'false').lower() == 'true'
    if not smtp_enabled:
        raise HTTPException(status_code=503, detail="Email service is not configured")
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get candidate details
    cursor.execute('SELECT * FROM candidates WHERE id = %s', (candidate_id,))
    candidate = cursor.fetchone()
    
    if not candidate:
        conn.close()
        raise HTTPException(status_code=404, detail="Candidate not found")
    
    # Get latest application with job details
    cursor.execute('''
        SELECT a.id, a.job_id, j.title as job_title
        FROM applications a
        JOIN jobs j ON a.job_id = j.id
        WHERE a.candidate_id = %s 
        ORDER BY a.applied_at DESC LIMIT 1
    ''', (candidate_id,))
    application = cursor.fetchone()
    
    if not application:
        conn.close()
        raise HTTPException(status_code=404, detail="No application found for this candidate")
    
    # Generate or get existing token
    import hashlib
    timestamp = datetime.now().isoformat()
    token_string = f"{candidate_id}_{application['id']}_{application['job_id']}_{current_user['empid']}_{timestamp}"
    invite_token = hashlib.sha256(token_string.encode()).hexdigest()  # Full 64-char token
    
    # Check for existing invite
    cursor.execute('''
        SELECT id, invite_token FROM candidate_invite_log 
        WHERE candidate_id = %s AND application_id = %s
        ORDER BY invited_at DESC LIMIT 1
    ''', (candidate_id, application['id']))
    existing_invite = cursor.fetchone()
    
    if existing_invite:
        cursor.execute('''
            UPDATE candidate_invite_log 
            SET source = 'email', status = 'invited', invited_at = NOW(), updated_at = NOW()
            WHERE id = %s
        ''', (existing_invite['id'],))
        invite_token = existing_invite['invite_token']
    else:
        cursor.execute('''
            INSERT INTO candidate_invite_log 
            (candidate_id, application_id, job_id, uploaded_by_empid, invite_token, source, status)
            VALUES (%s, %s, %s, %s, %s, 'email', 'invited')
        ''', (candidate_id, application['id'], application['job_id'], current_user['empid'], invite_token))
    
    conn.commit()
    conn.close()
    
    # Generate invite URL - redirect to interview page
    invite_base_url = os.getenv('INVITE_LINK', 'http://localhost:5173')
    invite_url = f"{invite_base_url}/interview?token={invite_token}"
    
    # Send email in background
    def send_email_message():
        try:
            import smtplib
            from email.mime.text import MIMEText
            from email.mime.multipart import MIMEMultipart
            
            smtp_host = os.getenv('SMTP_HOST')
            smtp_port = int(os.getenv('SMTP_PORT', 587))
            smtp_username = os.getenv('SMTP_USERNAME')
            smtp_password = os.getenv('SMTP_PASSWORD')
            from_email = os.getenv('SMTP_FROM_EMAIL')
            from_name = os.getenv('SMTP_FROM_NAME', 'HR Team')
            
            # Create message
            msg = MIMEMultipart('alternative')
            msg['Subject'] = f"Interview Assessment Invitation - {application['job_title']}"
            msg['From'] = f"{from_name} <{from_email}>"
            msg['To'] = candidate['email']
            
            # HTML email body
            html_body = f"""
            <html>
                <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                    <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                        <h2 style="color: #5B6FED;">Interview Assessment Invitation</h2>
                        <p>Dear {candidate['name']},</p>
                        <p>You have been invited to complete an interview assessment for the position of <strong>{application['job_title']}</strong>.</p>
                        <p>Please click the button below to start your assessment:</p>
                        <div style="text-align: center; margin: 30px 0;">
                            <a href="{invite_url}" style="background-color: #5B6FED; color: white; padding: 12px 30px; text-decoration: none; border-radius: 5px; display: inline-block;">Start Assessment</a>
                        </div>
                        <p>Or copy and paste this link in your browser:</p>
                        <p style="background-color: #f5f5f5; padding: 10px; border-radius: 5px; word-break: break-all;">{invite_url}</p>
                        <p>Best regards,<br>{from_name}</p>
                    </div>
                </body>
            </html>
            """
            
            # Plain text version
            text_body = f"""
Dear {candidate['name']},

You have been invited to complete an interview assessment for the position of {application['job_title']}.

Please click the link below to start your assessment:
{invite_url}

Best regards,
{from_name}
            """
            
            part1 = MIMEText(text_body, 'plain')
            part2 = MIMEText(html_body, 'html')
            msg.attach(part1)
            msg.attach(part2)
            
            # Send email
            with smtplib.SMTP(smtp_host, smtp_port) as server:
                server.starttls()
                server.login(smtp_username, smtp_password)
                server.send_message(msg)
            
            return True
            
        except Exception as e:
            print(f"Error sending email: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    # Send in background
    success = await asyncio.to_thread(send_email_message)
    
    return {
        "success": success,
        "message": "Email invite sent successfully" if success else "Failed to send email invite",
        "candidate_name": candidate['name'],
        "email": candidate['email']
    }


@app.post("/api/candidates/{candidate_id}/update-status-joined")
async def update_candidate_status_joined(
    candidate_id: int,
    access_token: str = Cookie(None)
):
    """Update candidate status to 'joined' - HR manual action"""
    current_user = get_current_user(access_token)
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get candidate details
    cursor.execute('SELECT * FROM candidates WHERE id = %s', (candidate_id,))
    candidate = cursor.fetchone()
    
    if not candidate:
        conn.close()
        raise HTTPException(status_code=404, detail="Candidate not found")
    
    # Get latest application
    cursor.execute('''
        SELECT id FROM applications 
        WHERE candidate_id = %s 
        ORDER BY applied_at DESC LIMIT 1
    ''', (candidate_id,))
    application = cursor.fetchone()
    
    if not application:
        conn.close()
        raise HTTPException(status_code=404, detail="No application found for this candidate")
    
    # Update invite log status to 'joined'
    cursor.execute('''
        UPDATE candidate_invite_log
        SET status = 'joined', 
            joined_at = %s,
            updated_at = NOW()
        WHERE application_id = %s
    ''', (datetime.now(), application['id']))
    
    if cursor.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="No invite record found for this candidate")
    
    conn.commit()
    conn.close()
    
    return {
        "success": True,
        "message": f"Candidate {candidate['name']} marked as joined",
        "candidate_name": candidate['name'],
        "status": "joined"
    }


@app.post("/api/candidates/submit-readiness-assessment")
async def submit_readiness_assessment(request: Request):
    """Submit readiness assessment using invite token"""
    try:
        data = await request.json()
        token = data.get('token')
        responses = data.get('responses', {})
        submitted_at = data.get('submitted_at')
        
        if not token:
            raise HTTPException(status_code=400, detail="Token is required")
        
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        
        # Get invite details
        cursor.execute('''
            SELECT cil.*, a.id as application_id, c.name as candidate_name
            FROM candidate_invite_log cil
            JOIN applications a ON cil.application_id = a.id
            JOIN candidates c ON cil.candidate_id = c.id
            WHERE cil.invite_token = %s
        ''', (token,))
        
        invite = cursor.fetchone()
        
        if not invite:
            conn.close()
            raise HTTPException(status_code=404, detail="Invalid invite token")
        
        # Check if already completed
        if invite['status'] == 'interviewed':
            conn.close()
            raise HTTPException(status_code=400, detail="Assessment already completed")
        
        # Prepare readiness assessment data
        readiness_data = {
            'travel_willingness': responses.get('travelWillingness'),
            'onsite_willingness': responses.get('onsiteWillingness'),
            'adaptability': responses.get('adaptability'),
            'upskilling_willingness': responses.get('upskillingWillingness'),
            'work_life_balance': responses.get('workLifeBalance'),
            'submitted_at': submitted_at
        }
        
        # Check if interview exists for this application
        cursor.execute('''
            SELECT id FROM interview 
            WHERE application_id = %s 
            ORDER BY started_at DESC LIMIT 1
        ''', (invite['application_id'],))
        
        interview = cursor.fetchone()
        
        if interview:
            # Update existing interview with readiness assessment
            cursor.execute('''
                UPDATE interview
                SET readiness_assessment = %s
                WHERE id = %s
            ''', (json.dumps(readiness_data), interview['id']))
        else:
            # Create new interview record with readiness assessment
            cursor.execute('''
                INSERT INTO interview 
                (candidate_name, candidate_email, application_id, status, readiness_assessment, started_at)
                VALUES (%s, %s, %s, 'pending', %s, %s)
            ''', (
                invite['candidate_name'],
                '',  # Email will be filled from candidate table if needed
                invite['application_id'],
                json.dumps(readiness_data),
                datetime.now()
            ))
        
        # Update invite log status to 'interviewed'
        cursor.execute('''
            UPDATE candidate_invite_log
            SET status = 'interviewed',
                interview_completed_at = %s,
                updated_at = NOW()
            WHERE id = %s
        ''', (datetime.now(), invite['id']))
        
        conn.commit()
        conn.close()
        
        return {
            "success": True,
            "message": "Readiness assessment submitted successfully",
            "candidate_name": invite['candidate_name']
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error submitting readiness assessment: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Failed to submit assessment: {str(e)}")


@app.get("/api/candidates/{candidate_id}/info")
async def get_candidate_info(candidate_id: int):
    """Get detailed candidate information including ATS scores and evaluation"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    try:
        # Get candidate basic info with latest application details
        cursor.execute("""
            SELECT 
                c.*,
                a.id as application_id,
                a.match_score as ats_score,
                a.match_explanation as evaluation_summary,
                a.status as application_status,
                a.applied_at,
                a.strengths,
                a.areas_of_improvement,
                a.extraction_details,
                a.score_breakdown,
                j.title as job_title
            FROM candidates c
            LEFT JOIN applications a ON c.id = a.candidate_id
            LEFT JOIN jobs j ON a.job_id = j.id
            WHERE c.id = %s
            ORDER BY a.applied_at DESC
            LIMIT 1
        """, (candidate_id,))
        candidate = cursor.fetchone()
        
        if not candidate:
            conn.close()
            raise HTTPException(status_code=404, detail="Candidate not found")
        
        # Parse JSON fields safely from applications table
        try:
            strengths = json.loads(candidate.get('strengths', '[]')) if candidate.get('strengths') else []
        except:
            strengths = []
        
        try:
            areas_of_improvement = json.loads(candidate.get('areas_of_improvement', '[]')) if candidate.get('areas_of_improvement') else []
        except:
            areas_of_improvement = []
        
        # Parse extraction_details and score_breakdown
        try:
            extraction_details = json.loads(candidate.get('extraction_details', '{}')) if candidate.get('extraction_details') else {}
        except:
            extraction_details = {}
        
        try:
            score_breakdown = json.loads(candidate.get('score_breakdown', '{}')) if candidate.get('score_breakdown') else {}
        except:
            score_breakdown = {}
        
        # Get invite status if exists
        cursor.execute("""
            SELECT status, source, invited_at, interview_completed_at, joined_at
            FROM candidate_invite_log 
            WHERE candidate_id = %s 
            ORDER BY invited_at DESC 
            LIMIT 1
        """, (candidate_id,))
        invite_info = cursor.fetchone()
        
        # Get readiness assessment from interview table
        readiness_assessment = None
        application_id = candidate.get('application_id')
        if application_id:
            cursor.execute("""
                SELECT readiness_assessment, status as interview_status
                FROM interview 
                WHERE application_id = %s 
                ORDER BY started_at DESC 
                LIMIT 1
            """, (application_id,))
            interview_data = cursor.fetchone()
            if interview_data and interview_data.get('readiness_assessment'):
                try:
                    readiness_assessment = json.loads(interview_data['readiness_assessment'])
                except:
                    readiness_assessment = None
        
        conn.close()
        
        # Get ATS score
        ats_score = float(candidate.get('ats_score', 0) or 0)
        
        return {
            "id": candidate['id'],
            "name": candidate['name'],
            "email": candidate['email'],
            "phone": candidate.get('phone'),
            "location": candidate.get('location'),
            "status": candidate.get('application_status', 'applied'),
            "created_at": candidate['created_at'],
            "applied_at": candidate.get('applied_at'),
            "job_title": candidate.get('job_title'),
            "ats_score": ats_score,
            "evaluation_summary": candidate.get('evaluation_summary'),
            "strengths": strengths,
            "areas_of_improvement": areas_of_improvement,
            "extraction_details": extraction_details,
            "score_breakdown": score_breakdown,
            "readiness_assessment": readiness_assessment,
            "invite_status": invite_info['status'] if invite_info else None,
            "invite_source": invite_info['source'] if invite_info else None,
            "invited_at": invite_info['invited_at'] if invite_info else None,
            "interview_completed_at": invite_info['interview_completed_at'] if invite_info else None,
            "joined_at": invite_info['joined_at'] if invite_info else None
        }
    
    except HTTPException:
        raise
    except Exception as e:
        conn.close()
        print(f"Error fetching candidate info: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Failed to fetch candidate information")


@app.put("/api/candidates/{candidate_id}/status")
async def update_candidate_status(candidate_id: int, request: Request):
    """Update candidate application status"""
    try:
        data = await request.json()
        new_status = data.get('status')
        
        if not new_status:
            raise HTTPException(status_code=400, detail="Status is required")
        
        valid_statuses = ['applied', 'screening', 'interviewed', 'selected', 'rejected', 'on_hold', 'qualified']
        if new_status not in valid_statuses:
            raise HTTPException(status_code=400, detail="Invalid status")
        
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        
        # Check if candidate exists and get their latest application
        cursor.execute("""
            SELECT a.id as application_id
            FROM candidates c
            LEFT JOIN applications a ON c.id = a.candidate_id
            WHERE c.id = %s
            ORDER BY a.applied_at DESC
            LIMIT 1
        """, (candidate_id,))
        result = cursor.fetchone()
        
        if not result:
            conn.close()
            raise HTTPException(status_code=404, detail="Candidate not found")
        
        # Update application status if exists
        if result.get('application_id'):
            cursor.execute("""
                UPDATE applications 
                SET status = %s
                WHERE id = %s
            """, (new_status, result['application_id']))
        
        conn.commit()
        conn.close()
        
        return {"success": True, "message": "Candidate status updated successfully"}
    
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error updating candidate status: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Failed to update candidate status")


@app.delete("/api/candidates/{candidate_id}")
async def delete_candidate_full(candidate_id: int):
    """Delete a candidate and all associated data"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)

    try:
        # Check if candidate exists
        cursor.execute(
            'SELECT id, resume_path FROM candidates WHERE id = %s',
            (candidate_id,)
        )
        candidate = cursor.fetchone()

        if not candidate:
            conn.close()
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
                cursor.fetchall()  # Consume results

                # Delete answers
                cursor.execute("DELETE FROM answer WHERE interview_id = %s", (interview_id,))
                cursor.fetchall()  # Consume results

                # Delete questions
                cursor.execute("DELETE FROM question WHERE interview_id = %s", (interview_id,))
                cursor.fetchall()  # Consume results

                # Delete proctoring events
                cursor.execute("DELETE FROM proctor_event WHERE interview_id = %s", (interview_id,))
                cursor.fetchall()  # Consume results

                # Delete interview
                cursor.execute("DELETE FROM interview WHERE id = %s", (interview_id,))
                cursor.fetchall()  # Consume results

        # Delete candidate invite logs
        cursor.execute('DELETE FROM candidate_invite_log WHERE candidate_id = %s', (candidate_id,))
        cursor.fetchall()  # Consume results

        # Delete all applications
        cursor.execute('DELETE FROM applications WHERE candidate_id = %s', (candidate_id,))
        cursor.fetchall()  # Consume results

        # Delete the resume file if it exists
        db_resume_path = candidate['resume_path']
        if db_resume_path:
            # Construct full file path using DIRRESUMEPATH
            dir_resume_path = os.getenv('DIRRESUMEPATH', '/home/dssllmai/hra')
            full_resume_path = os.path.join(dir_resume_path, db_resume_path)
            
            # Try full path first, then fallback to db_resume_path
            if os.path.exists(full_resume_path):
                try:
                    os.remove(full_resume_path)
                    print(f"[Delete Candidate] Deleted resume: {full_resume_path}")
                except Exception as e:
                    print(f"Warning: Could not delete resume file: {e}")
            elif os.path.exists(db_resume_path):
                try:
                    os.remove(db_resume_path)
                    print(f"[Delete Candidate] Deleted resume (fallback): {db_resume_path}")
                except Exception as e:
                    print(f"Warning: Could not delete resume file: {e}")

        # Finally, delete the candidate
        cursor.execute('DELETE FROM candidates WHERE id = %s', (candidate_id,))
        cursor.fetchall()  # Consume results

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


# ============================================================================
# FUNNEL REPORTS - Recruitment Analytics
# ============================================================================

@app.get("/api/reports/funnel/test")
async def test_funnel_endpoint():
    """Test endpoint to verify funnel reports are loaded"""
    return {"status": "ok", "message": "Funnel reports endpoints are loaded"}

@app.get("/api/reports/funnel/overall/detailed")
async def get_overall_detailed_funnel_report(
    format: str = "json",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    access_token: str = Cookie(None)
):
    """
    1.a) Overall Detailed Candidate Funnel Report
    Shows individual candidate journey through recruitment funnel
    Format: json or csv (PDF generated on frontend using jsPDF)
    Date filtering: start_date and end_date in YYYY-MM-DD format
    """
    if not access_token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    try:
        payload = verify_token(access_token)
        empid = payload.get("empid")  # verify_token returns {"empid": ..., "role": ..., "region": ...}
    except Exception as e:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Build date filter - make end_date inclusive of entire day
    date_filter = ""
    params = []
    if start_date and end_date:
        # Use >= start_date AND < end_date+1 to include entire end_date
        date_filter = "WHERE cil.invited_at >= %s AND cil.invited_at < DATE_ADD(%s, INTERVAL 1 DAY)"
        params = [start_date, end_date]
    elif start_date:
        date_filter = "WHERE cil.invited_at >= %s"
        params = [start_date]
    elif end_date:
        # Include entire end_date
        date_filter = "WHERE cil.invited_at < DATE_ADD(%s, INTERVAL 1 DAY)"
        params = [end_date]
    
    # Query to get all candidates with their funnel status
    query = f"""
        SELECT 
            c.id as candidate_id,
            c.name as candidate_name,
            c.email,
            c.phone,
            cil.status,
            cil.invited_at,
            cil.interview_started_at,
            cil.interview_completed_at,
            cil.joined_at,
            j.title as job_title,
            hr.name as recruiter_name,
            hr.empid as recruiter_empid,
            CASE WHEN cil.status IS NOT NULL THEN 1 ELSE 0 END as invited,
            CASE WHEN cil.status IN ('accepted', 'shortlisted', 'interviewed', 'joined') THEN 1 ELSE 0 END as accepted,
            CASE WHEN cil.status = 'rejected' THEN 1 ELSE 0 END as rejected,
            CASE WHEN cil.status IN ('shortlisted', 'interviewed', 'joined') THEN 1 ELSE 0 END as shortlisted,
            CASE WHEN cil.status IN ('interviewed', 'joined') THEN 1 ELSE 0 END as interviewed,
            CASE WHEN cil.status = 'joined' THEN 1 ELSE 0 END as joined
        FROM candidates c
        LEFT JOIN candidate_invite_log cil ON c.id = cil.candidate_id
        LEFT JOIN jobs j ON cil.job_id = j.id
        LEFT JOIN hr_login hr ON cil.uploaded_by_empid = hr.empid
        {date_filter}
        ORDER BY cil.invited_at DESC
    """
    
    cursor.execute(query, params)
    candidates = cursor.fetchall()
    cursor.close()
    conn.close()
    
    if format == "csv":
        # Generate CSV
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=[
            'candidate_id', 'candidate_name', 'email', 'phone', 'job_title',
            'recruiter_name', 'recruiter_empid', 'status', 'invited', 'accepted',
            'rejected', 'shortlisted', 'interviewed', 'joined', 'invited_at',
            'interview_started_at', 'interview_completed_at', 'joined_at'
        ])
        writer.writeheader()
        writer.writerows(candidates)
        
        output.seek(0)
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=funnel_detailed_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"}
        )
    
    return {"candidates": candidates, "total": len(candidates), "date_range": {"start": start_date, "end": end_date}}


@app.get("/api/reports/funnel/overall/summary")
async def get_overall_summary_funnel_report(
    format: str = "json",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    access_token: str = Cookie(None)
):
    """
    1.b) Overall Summary Funnel Report
    Shows aggregated stats across all candidates
    Format: json or csv (PDF generated on frontend using jsPDF)
    Date filtering: start_date and end_date in YYYY-MM-DD format
    """
    if not access_token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    try:
        payload = verify_token(access_token)
        empid = payload.get("empid")  # verify_token returns {"empid": ..., "role": ..., "region": ...}
    except Exception as e:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Build date filter - make end_date inclusive of entire day
    date_filter = ""
    params = []
    if start_date and end_date:
        # Use >= start_date AND < end_date+1 to include entire end_date
        date_filter = "WHERE cil.invited_at >= %s AND cil.invited_at < DATE_ADD(%s, INTERVAL 1 DAY)"
        params = [start_date, end_date]
    elif start_date:
        date_filter = "WHERE cil.invited_at >= %s"
        params = [start_date]
    elif end_date:
        # Include entire end_date
        date_filter = "WHERE cil.invited_at < DATE_ADD(%s, INTERVAL 1 DAY)"
        params = [end_date]
    
    # Query to get summary stats
    query = f"""
        SELECT 
            COUNT(DISTINCT c.id) as total_candidates,
            COUNT(DISTINCT CASE WHEN cil.status IS NOT NULL THEN c.id END) as invited,
            COUNT(DISTINCT CASE WHEN cil.status IN ('accepted', 'shortlisted', 'interviewed', 'joined') THEN c.id END) as accepted,
            COUNT(DISTINCT CASE WHEN cil.status = 'rejected' THEN c.id END) as rejected,
            COUNT(DISTINCT CASE WHEN cil.status IN ('shortlisted', 'interviewed', 'joined') THEN c.id END) as shortlisted,
            COUNT(DISTINCT CASE WHEN cil.status IN ('interviewed', 'joined') THEN c.id END) as interviewed,
            COUNT(DISTINCT CASE WHEN cil.status = 'joined' THEN c.id END) as joined
        FROM candidates c
        LEFT JOIN candidate_invite_log cil ON c.id = cil.candidate_id
        {date_filter}
    """
    
    cursor.execute(query, params)
    summary = cursor.fetchone()
    
    # Calculate conversion rates
    if summary['invited'] > 0:
        summary['acceptance_rate'] = round((summary['accepted'] / summary['invited']) * 100, 2)
        summary['shortlist_rate'] = round((summary['shortlisted'] / summary['invited']) * 100, 2)
        summary['interview_rate'] = round((summary['interviewed'] / summary['invited']) * 100, 2)
        summary['join_rate'] = round((summary['joined'] / summary['invited']) * 100, 2)
    else:
        summary['acceptance_rate'] = 0
        summary['shortlist_rate'] = 0
        summary['interview_rate'] = 0
        summary['join_rate'] = 0
    
    summary['date_range'] = {"start": start_date, "end": end_date}
    
    cursor.close()
    conn.close()
    
    if format == "csv":
        # Generate CSV
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=summary.keys())
        writer.writeheader()
        writer.writerow(summary)
        
        output.seek(0)
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=funnel_summary_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"}
        )
    
    return summary


@app.get("/api/reports/funnel/recruiter/detailed")
async def get_recruiter_detailed_funnel_report(
    format: str = "json",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    access_token: str = Cookie(None)
):
    """
    2.a) Recruiter-wise Detailed Candidate Report
    Shows candidates grouped by HR hierarchy (CHRO → Head Manager → Manager → Executive Manager)
    Format: json or csv (PDF generated on frontend using jsPDF)
    Date filtering: start_date and end_date in YYYY-MM-DD format
    """
    print("=" * 80)
    print("[DEBUG] RECRUITER DETAILED REPORT - Endpoint called")
    print(f"[DEBUG] Parameters: format={format}, start_date={start_date}, end_date={end_date}")
    print(f"[DEBUG] Access token present: {access_token is not None}")
    
    if not access_token:
        print("[DEBUG] ERROR: No access token provided")
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    try:
        payload = verify_token(access_token)
        empid = payload.get("empid")  # verify_token returns {"empid": ..., "role": ..., "region": ...}
        print(f"[DEBUG] Token verified successfully for empid: {empid}")
    except Exception as e:
        print(f"[DEBUG] ERROR: Token verification failed - {str(e)}")
        raise HTTPException(status_code=401, detail="Invalid token")
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get user info
    user = get_user_by_empid(empid)
    if not user:
        print(f"[DEBUG] ERROR: User not found for empid: {empid}")
        raise HTTPException(status_code=404, detail="User not found")
    
    print(f"[DEBUG] User found: {user.get('name')} (Role: {user.get('role')})")
    
    # Get all subordinates recursively
    subordinates = get_subordinates_recursive(empid)
    subordinate_empids = [s['empid'] for s in subordinates]  # Extract empid from dict
    subordinate_empids.append(empid)  # Include self
    print(f"[DEBUG] Total subordinates (including self): {len(subordinate_empids)}")
    print(f"[DEBUG] Subordinate empids: {subordinate_empids}")
    
    # Build date filter - make end_date inclusive of entire day
    date_filter = ""
    params = list(subordinate_empids)
    if start_date and end_date:
        # Use >= start_date AND < end_date+1 to include entire end_date
        date_filter = "AND cil.invited_at >= %s AND cil.invited_at < DATE_ADD(%s, INTERVAL 1 DAY)"
        params.extend([start_date, end_date])
    elif start_date:
        date_filter = "AND cil.invited_at >= %s"
        params.append(start_date)
    elif end_date:
        # Include entire end_date
        date_filter = "AND cil.invited_at < DATE_ADD(%s, INTERVAL 1 DAY)"
        params.append(end_date)
    
    print(f"[DEBUG] Date filter: {date_filter}")
    print(f"[DEBUG] Query params count: {len(params)}")
    
    # Query to get candidates grouped by recruiter
    placeholders = ','.join(['%s'] * len(subordinate_empids))
    query = f"""
        SELECT 
            hr.empid as recruiter_empid,
            hr.name as recruiter_name,
            hr.role as recruiter_role,
            c.id as candidate_id,
            c.name as candidate_name,
            c.email,
            c.phone,
            cil.status,
            cil.invited_at,
            cil.interview_started_at,
            cil.interview_completed_at,
            cil.joined_at,
            j.title as job_title,
            CASE WHEN cil.status IS NOT NULL THEN 1 ELSE 0 END as invited,
            CASE WHEN cil.status IN ('accepted', 'shortlisted', 'interviewed', 'joined') THEN 1 ELSE 0 END as accepted,
            CASE WHEN cil.status = 'rejected' THEN 1 ELSE 0 END as rejected,
            CASE WHEN cil.status IN ('shortlisted', 'interviewed', 'joined') THEN 1 ELSE 0 END as shortlisted,
            CASE WHEN cil.status IN ('interviewed', 'joined') THEN 1 ELSE 0 END as interviewed,
            CASE WHEN cil.status = 'joined' THEN 1 ELSE 0 END as joined
        FROM candidates c
        LEFT JOIN candidate_invite_log cil ON c.id = cil.candidate_id
        LEFT JOIN jobs j ON cil.job_id = j.id
        LEFT JOIN hr_login hr ON cil.uploaded_by_empid = hr.empid
        WHERE hr.empid IN ({placeholders}) {date_filter}
        ORDER BY hr.role, hr.empid, cil.invited_at DESC
    """
    
    print(f"[DEBUG] Executing query...")
    print(f"[DEBUG] Query preview: {query[:200]}...")
    cursor.execute(query, params)
    candidates = cursor.fetchall()
    print(f"[DEBUG] Query returned {len(candidates)} rows")
    
    # Debug: Show unique recruiters found
    unique_recruiters = set()
    for candidate in candidates:
        if candidate['recruiter_empid']:
            unique_recruiters.add(f"{candidate['recruiter_name']} ({candidate['recruiter_empid']})")
    print(f"[DEBUG] Unique recruiters in results: {unique_recruiters}")
    
    cursor.close()
    conn.close()
    
    # Group by recruiter
    grouped_data = {}
    for candidate in candidates:
        recruiter_key = f"{candidate['recruiter_name']} ({candidate['recruiter_empid']})"
        if recruiter_key not in grouped_data:
            grouped_data[recruiter_key] = {
                'recruiter_empid': candidate['recruiter_empid'],
                'recruiter_name': candidate['recruiter_name'],
                'recruiter_role': get_role_name(candidate['recruiter_role']),
                'candidates': []
            }
        grouped_data[recruiter_key]['candidates'].append(candidate)
    
    print(f"[DEBUG] Grouped into {len(grouped_data)} recruiters")
    for key, data in grouped_data.items():
        print(f"[DEBUG]   - {key}: {len(data['candidates'])} candidates")
    
    if format == "csv":
        print("[DEBUG] Generating CSV format")
        # Generate CSV
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=[
            'recruiter_empid', 'recruiter_name', 'recruiter_role',
            'candidate_id', 'candidate_name', 'email', 'phone', 'job_title',
            'status', 'invited', 'accepted', 'rejected', 'shortlisted',
            'interviewed', 'joined', 'invited_at', 'interview_started_at',
            'interview_completed_at', 'joined_at'
        ])
        writer.writeheader()
        
        for recruiter_data in grouped_data.values():
            for candidate in recruiter_data['candidates']:
                row = {
                    'recruiter_empid': recruiter_data['recruiter_empid'],
                    'recruiter_name': recruiter_data['recruiter_name'],
                    'recruiter_role': recruiter_data['recruiter_role'],
                    **candidate
                }
                writer.writerow(row)
        
        output.seek(0)
        print("[DEBUG] CSV generated successfully")
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=funnel_recruiter_detailed_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"}
        )
    
    print("[DEBUG] Returning JSON response")
    print("=" * 80)
    return {
        "recruiters": list(grouped_data.values()),
        "total_recruiters": len(grouped_data),
        "date_range": {"start": start_date, "end": end_date}
    }


@app.get("/api/reports/funnel/recruiter/summary")
async def get_recruiter_summary_funnel_report(
    format: str = "json",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    access_token: str = Cookie(None)
):
    """
    2.b) Recruiter-wise Summary Stats Report
    Shows aggregated stats per HR (grouped by hierarchy level)
    Format: json or csv (PDF generated on frontend using jsPDF)
    Date filtering: start_date and end_date in YYYY-MM-DD format
    """
    print("=" * 80)
    print("[DEBUG] RECRUITER SUMMARY REPORT - Endpoint called")
    print(f"[DEBUG] Parameters: format={format}, start_date={start_date}, end_date={end_date}")
    print(f"[DEBUG] Access token present: {access_token is not None}")
    
    if not access_token:
        print("[DEBUG] ERROR: No access token provided")
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    try:
        payload = verify_token(access_token)
        empid = payload.get("empid")  # verify_token returns {"empid": ..., "role": ..., "region": ...}
        print(f"[DEBUG] Token verified successfully for empid: {empid}")
    except Exception as e:
        print(f"[DEBUG] ERROR: Token verification failed - {str(e)}")
        raise HTTPException(status_code=401, detail="Invalid token")
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get user info
    user = get_user_by_empid(empid)
    if not user:
        print(f"[DEBUG] ERROR: User not found for empid: {empid}")
        raise HTTPException(status_code=404, detail="User not found")
    
    print(f"[DEBUG] User found: {user.get('name')} (Role: {user.get('role')})")
    
    # Get all subordinates recursively
    subordinates = get_subordinates_recursive(empid)
    subordinate_empids = [s['empid'] for s in subordinates]  # Extract empid from dict
    subordinate_empids.append(empid)  # Include self
    print(f"[DEBUG] Total subordinates (including self): {len(subordinate_empids)}")
    print(f"[DEBUG] Subordinate empids: {subordinate_empids}")
    
    # Build date filter - make end_date inclusive of entire day
    date_filter = ""
    params = list(subordinate_empids)
    if start_date and end_date:
        # Use >= start_date AND < end_date+1 to include entire end_date
        date_filter = "AND cil.invited_at >= %s AND cil.invited_at < DATE_ADD(%s, INTERVAL 1 DAY)"
        params.extend([start_date, end_date])
    elif start_date:
        date_filter = "AND cil.invited_at >= %s"
        params.append(start_date)
    elif end_date:
        # Include entire end_date
        date_filter = "AND cil.invited_at < DATE_ADD(%s, INTERVAL 1 DAY)"
        params.append(end_date)
    
    print(f"[DEBUG] Date filter: {date_filter}")
    print(f"[DEBUG] Query params count: {len(params)}")
    
    placeholders = ','.join(['%s'] * len(subordinate_empids))
    
    print(f"[DEBUG] Placeholders count: {len(subordinate_empids)}")
    
    # Query to get summary stats per recruiter
    # Date filter goes in WHERE clause, not in JOIN
    query = f"""
        SELECT 
            hr.empid as recruiter_empid,
            hr.name as recruiter_name,
            hr.role as recruiter_role,
            COUNT(DISTINCT c.id) as total_candidates,
            COUNT(DISTINCT CASE WHEN cil.status IS NOT NULL THEN c.id END) as invited,
            COUNT(DISTINCT CASE WHEN cil.status IN ('accepted', 'shortlisted', 'interviewed', 'joined') THEN c.id END) as accepted,
            COUNT(DISTINCT CASE WHEN cil.status = 'rejected' THEN c.id END) as rejected,
            COUNT(DISTINCT CASE WHEN cil.status IN ('shortlisted', 'interviewed', 'joined') THEN c.id END) as shortlisted,
            COUNT(DISTINCT CASE WHEN cil.status IN ('interviewed', 'joined') THEN c.id END) as interviewed,
            COUNT(DISTINCT CASE WHEN cil.status = 'joined' THEN c.id END) as joined
        FROM hr_login hr
        LEFT JOIN candidate_invite_log cil ON hr.empid = cil.uploaded_by_empid
        LEFT JOIN candidates c ON cil.candidate_id = c.id
        WHERE hr.empid IN ({placeholders}) {date_filter}
        GROUP BY hr.empid, hr.name, hr.role
        ORDER BY hr.role, hr.empid
    """
    
    print(f"[DEBUG] Executing query...")
    cursor.execute(query, params)
    recruiters = cursor.fetchall()
    print(f"[DEBUG] Query returned {len(recruiters)} recruiters")
    
    # Add role names and conversion rates
    for recruiter in recruiters:
        recruiter['recruiter_role_name'] = get_role_name(recruiter['recruiter_role'])
        if recruiter['invited'] > 0:
            recruiter['acceptance_rate'] = round((recruiter['accepted'] / recruiter['invited']) * 100, 2)
            recruiter['shortlist_rate'] = round((recruiter['shortlisted'] / recruiter['invited']) * 100, 2)
            recruiter['interview_rate'] = round((recruiter['interviewed'] / recruiter['invited']) * 100, 2)
            recruiter['join_rate'] = round((recruiter['joined'] / recruiter['invited']) * 100, 2)
        else:
            recruiter['acceptance_rate'] = 0
            recruiter['shortlist_rate'] = 0
            recruiter['interview_rate'] = 0
            recruiter['join_rate'] = 0
    
    cursor.close()
    conn.close()
    
    # Group by role
    grouped_by_role = {}
    for recruiter in recruiters:
        role_name = recruiter['recruiter_role_name']
        if role_name not in grouped_by_role:
            grouped_by_role[role_name] = []
        grouped_by_role[role_name].append(recruiter)
    
    print(f"[DEBUG] Grouped into {len(grouped_by_role)} role categories")
    
    if format == "csv":
        print("[DEBUG] Generating CSV format")
        # Generate CSV
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=[
            'recruiter_empid', 'recruiter_name', 'recruiter_role', 'recruiter_role_name',
            'total_candidates', 'invited', 'accepted', 'rejected',
            'shortlisted', 'interviewed', 'joined', 'acceptance_rate',
            'shortlist_rate', 'interview_rate', 'join_rate'
        ])
        writer.writeheader()
        writer.writerows(recruiters)
        
        output.seek(0)
        print("[DEBUG] CSV generated successfully")
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=funnel_recruiter_summary_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"}
        )
    
    print("[DEBUG] Returning JSON response")
    print("=" * 80)
    return {
        "recruiters": recruiters,
        "grouped_by_role": grouped_by_role,
        "total_recruiters": len(recruiters),
        "date_range": {"start": start_date, "end": end_date}
    }


# ============================================================================
# ADMIN LOGS ENDPOINTS - App Logs and User Logins (Admin Only)
# ============================================================================

@app.get("/api/admin/logs/app")
async def get_app_logs(
    start_date: str = None,
    end_date: str = None,
    lines: int = 500,
    log_level: str = None,
    access_token: str = Cookie(None)
):
    """
    Get application logs from database (Admin only)
    Returns all terminal output including HTTP requests, resume parsing, ATS scoring, etc.
    """
    current_user = get_current_user(access_token)
    
    if current_user["role"] != 0:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Build query with filters
    date_filter = ""
    params = []
    
    if start_date:
        date_filter += " AND log_date >= %s"
        params.append(start_date)
    if end_date:
        date_filter += " AND log_date <= %s"
        params.append(end_date)
    if log_level:
        date_filter += " AND log_level = %s"
        params.append(log_level)
    
    params.append(lines)
    
    query = f"""
        SELECT 
            log_date as date,
            log_time as time,
            log_level as level,
            log_message as message,
            hr_user
        FROM app_logs
        WHERE 1=1 {date_filter}
        ORDER BY id DESC
        LIMIT %s
    """
    
    cursor.execute(query, params)
    logs = cursor.fetchall()
    
    # Format dates and times
    for log in logs:
        if log['date']:
            log['date'] = str(log['date'])
        if log['time']:
            log['time'] = str(log['time'])
    
    cursor.close()
    conn.close()
    
    return {
        "logs": logs,
        "total": len(logs),
        "date_range": {"start": start_date, "end": end_date}
    }


@app.get("/api/admin/logs/app/export")
async def export_app_logs(
    start_date: str = None,
    end_date: str = None,
    log_level: str = None,
    access_token: str = Cookie(None)
):
    """
    Export application logs as CSV (Admin only)
    """
    current_user = get_current_user(access_token)
    
    if current_user["role"] != 0:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    date_filter = ""
    params = []
    
    if start_date:
        date_filter += " AND log_date >= %s"
        params.append(start_date)
    if end_date:
        date_filter += " AND log_date <= %s"
        params.append(end_date)
    if log_level:
        date_filter += " AND log_level = %s"
        params.append(log_level)
    
    query = f"""
        SELECT 
            log_date as Date,
            log_time as Time,
            log_level as Level,
            hr_user as HR_User,
            log_message as Log
        FROM app_logs
        WHERE 1=1 {date_filter}
        ORDER BY id DESC
    """
    
    cursor.execute(query, params)
    logs = cursor.fetchall()
    
    # Format dates and times
    for log in logs:
        if log['Date']:
            log['Date'] = str(log['Date'])
        if log['Time']:
            log['Time'] = str(log['Time'])
    
    cursor.close()
    conn.close()
    
    # Generate CSV
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=['Date', 'Time', 'Level', 'HR_User', 'Log'])
    writer.writeheader()
    writer.writerows(logs)
    
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=app_logs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"}
    )


@app.get("/api/admin/logs/users")
async def get_user_logins(
    start_date: str = None,
    end_date: str = None,
    access_token: str = Cookie(None)
):
    """
    Get user login sessions with candidate/interview stats (Admin only)
    """
    current_user = get_current_user(access_token)
    
    if current_user["role"] != 0:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Build date filter
    date_filter = ""
    params = []
    if start_date:
        date_filter += " AND DATE(hs.login_time) >= %s"
        params.append(start_date)
    if end_date:
        date_filter += " AND DATE(hs.login_time) <= %s"
        params.append(end_date)
    
    # Query user sessions
    query = f"""
        SELECT 
            DATE(hs.login_time) as login_date,
            TIME(hs.login_time) as login_time,
            TIME(hs.logout_time) as logout_time,
            hs.session_duration_minutes,
            hr.empid,
            hr.name as hr_user,
            hr.emailid as hr_email
        FROM hr_sessions hs
        JOIN hr_login hr ON hs.empid = hr.empid
        WHERE 1=1 {date_filter}
        ORDER BY hs.login_time DESC
        LIMIT 500
    """
    
    cursor.execute(query, params)
    sessions = cursor.fetchall()
    
    # Format the results
    for session in sessions:
        if session['login_date']:
            session['login_date'] = str(session['login_date'])
        if session['login_time']:
            session['login_time'] = str(session['login_time'])
        if session['logout_time']:
            session['logout_time'] = str(session['logout_time'])
        else:
            session['logout_time'] = 'Active'
    
    cursor.close()
    conn.close()
    
    return {
        "sessions": sessions,
        "total": len(sessions),
        "date_range": {"start": start_date, "end": end_date}
    }


@app.get("/api/admin/logs/users/export")
async def export_user_logins(
    start_date: str = None,
    end_date: str = None,
    access_token: str = Cookie(None)
):
    """
    Export user login sessions as CSV (Admin only)
    """
    current_user = get_current_user(access_token)
    
    if current_user["role"] != 0:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    date_filter = ""
    params = []
    if start_date:
        date_filter += " AND DATE(hs.login_time) >= %s"
        params.append(start_date)
    if end_date:
        date_filter += " AND DATE(hs.login_time) <= %s"
        params.append(end_date)
    
    query = f"""
        SELECT 
            DATE(hs.login_time) as Date,
            TIME(hs.login_time) as Login_Time,
            TIME(hs.logout_time) as Logout_Time,
            hs.session_duration_minutes as Session_Duration_Minutes,
            hr.name as HR_User,
            hr.emailid as HR_Email
        FROM hr_sessions hs
        JOIN hr_login hr ON hs.empid = hr.empid
        WHERE 1=1 {date_filter}
        ORDER BY hs.login_time DESC
    """
    
    cursor.execute(query, params)
    sessions = cursor.fetchall()
    
    # Calculate daily login counts and format dates
    daily_counts = {}
    for session in sessions:
        date_str = str(session['Date']) if session['Date'] else ''
        if date_str:
            daily_counts[date_str] = daily_counts.get(date_str, 0) + 1
        session['Date'] = date_str
        session['Login_Time'] = str(session['Login_Time']) if session['Login_Time'] else ''
        session['Logout_Time'] = str(session['Logout_Time']) if session['Logout_Time'] else 'Active'
    
    cursor.close()
    conn.close()
    
    # Generate CSV with summary section
    output = io.StringIO()
    
    # Write daily summary section first
    output.write("=== DAILY LOGIN SUMMARY ===\n")
    output.write("Date,Login_Count\n")
    for date, count in sorted(daily_counts.items(), reverse=True):
        output.write(f"{date},{count}\n")
    output.write("\n=== DETAILED LOGIN SESSIONS ===\n")
    
    # Write detailed sessions
    writer = csv.DictWriter(output, fieldnames=[
        'Date', 'Login_Time', 'Logout_Time', 'Session_Duration_Minutes',
        'HR_User', 'HR_Email'
    ])
    writer.writeheader()
    writer.writerows(sessions)
    
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=user_logins_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"}
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)


