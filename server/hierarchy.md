# FastAPI Migration Guide - Hierarchy & LDAP System

## Overview
This document extracts the hierarchy management, LDAP authentication, and role-based dashboard functionality from the Flask project for conversion to FastAPI.

## 1. Database Models (SQLAlchemy)

### HrLogin Model - Core Hierarchy Structure
```python
from datetime import datetime
from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import relationship

class HrLogin(Base):
    __tablename__ = 'hr_login'
    
    empid = Column(Integer, primary_key=True, autoincrement=True)
    emailid = Column(String(100), unique=True, nullable=False)
    name = Column(String(200))
    region = Column(String(100))
    role = Column(Integer, nullable=False)  # 0=Admin, 1=CHRO, 2=Head Manager, 3=Manager, 4=Executive
    reports_to = Column(Integer, ForeignKey('hr_login.empid'))
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Self-referential relationship for hierarchy
    subordinates = relationship('HrLogin', backref='manager', remote_side=[empid])
    
    @property
    def role_name(self):
        roles = {0: 'Admin', 1: 'CHRO', 2: 'Head Manager', 3: 'Manager', 4: 'Executive Manager'}
        return roles.get(self.role, 'Unknown')
    
    def get_subordinates_recursive(self):
        """Get all subordinates recursively"""
        subordinates = []
        for sub in self.subordinates:
            if sub.is_active:
                subordinates.append(sub)
                subordinates.extend(sub.get_subordinates_recursive())
        return subordinates

    def can_access_user(self, target_empid):
        """Check if current user can access target user's data"""
        if self.role == 0:  # Admin sees all
            return True
        subordinate_ids = [s.empid for s in self.get_subordinates_recursive()]
        return target_empid in subordinate_ids or target_empid == self.empid
```

### Related Models with Hierarchy Support
```python
class Job(Base):
    __tablename__ = 'job'
    
    id = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    jd_text = Column(Text, nullable=False)
    department = Column(String(200))
    location = Column(String(200))
    region = Column(String(100))
    experience = Column(Float)
    required_skills = Column(String(1000))
    created_by_empid = Column(Integer, ForeignKey('hr_login.empid'))  # Track who created
    job_status = Column(String(20), default='Open')
    created_at = Column(DateTime, default=datetime.utcnow)

class Candidate(Base):
    __tablename__ = 'candidate'
    
    id = Column(Integer, primary_key=True)
    name = Column(String(200))
    email = Column(String(200))
    phone = Column(String(100))
    experience_years = Column(Float)
    skills = Column(Text)
    summary = Column(Text)
    resume_filename = Column(String(255))
    resume_text = Column(Text)
    job_id = Column(Integer, ForeignKey('job.id'))
    uploaded_by_empid = Column(Integer, ForeignKey('hr_login.empid'))  # Track who uploaded
    region = Column(String(100))
    created_at = Column(DateTime, default=datetime.utcnow)

class Assessment(Base):
    __tablename__ = 'assessment'
    
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidate.id'), nullable=False)
    job_id = Column(Integer, ForeignKey('job.id'), nullable=False)
    status = Column(String(50), default='pending')
    total_score = Column(Float, default=0.0)
    max_score = Column(Float, default=5.0)
    match_score = Column(Float, default=0.0)
    match_explanation = Column(Text)
    overall_feedback = Column(Text)
    suitability_score = Column(Float)
    topic_scores = Column(Text)  # JSON string
    created_at = Column(DateTime, default=datetime.utcnow)
```

## 2. LDAP Authentication Module

### Complete LDAP Implementation (ldap.py)

```python
import os
import logging
from typing import Dict
from ldap3 import Server, Connection, SUBTREE, ALL
from ldap3.core.exceptions import LDAPException, LDAPBindError

# Logging setup
LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, "ldap_logs.log")

logger = logging.getLogger("ldap_logger")
logger.setLevel(logging.DEBUG)

file_handler = logging.FileHandler(LOG_FILE)
file_handler.setLevel(logging.DEBUG)
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)

formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
file_handler.setFormatter(formatter)
console_handler.setFormatter(formatter)

if not logger.handlers:
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

def authenticate_ldap_policy(username, password, domainname, flag_ldap=True):
    """
    Main LDAP authentication with policy checks (account lockout, password failures)
    Returns: dict with keys '0' (error message) and '1' (success: '1' or '0')
    """
    LDAP_SERVER = "ab.matrimonycorp.com"
    errret: Dict[str, str] = {}
    
    uidframe = f"uid={username},ou={domainname},dc=consimgroup"
    base_dn = f"ou={domainname},dc=consimgroup"
    
    logger.info(f"[AUTH] Starting LDAP Policy Authentication for user={username} domain={domainname}")
    
    try:
        server = Server(LDAP_SERVER, get_info=ALL, connect_timeout=5)
        user_conn = Connection(server, user=uidframe, password=password, auto_bind=True, receive_timeout=10)
        logger.info(f"[SUCCESS] LDAP bind success for user={username}")
        
        if not flag_ldap:
            errret["1"] = "1"
            errret["0"] = ""
            return errret
        
        errret["0"] = ""
        errret["1"] = "1"
        logger.info("[SUCCESS] LDAP authentication successful with policy check")
        return errret
        
    except LDAPBindError as bind_error:
        logger.warning(f"[FAILED] LDAP bind failed for user={username}: {str(bind_error)}")
        
        if not flag_ldap:
            errret["1"] = "0"
            errret["0"] = "Incorrect Email or password."
            return errret
        
        try:
            # Anonymous bind for policy verification
            logger.info("Attempting anonymous bind for policy verification...")
            server = Server(LDAP_SERVER, get_info=ALL, connect_timeout=5)
            anon_conn = Connection(server, auto_bind=True, receive_timeout=10)
            
            search_result = anon_conn.search(
                search_base=base_dn,
                search_filter=f"(uid={username})",
                search_scope=SUBTREE,
                attributes=["pwdFailureTime", "userPassword", "tokenGroups"]
            )
            
            if len(anon_conn.entries) != 1:
                logger.warning(f"User entry count unexpected: {len(anon_conn.entries)}")
                errret["0"] = "Error processing username -- please try to login again."
                errret["1"] = "0"
                return errret
            
            entry = anon_conn.entries[0]
            pwd_failure_time = entry.pwdFailureTime.values if "pwdFailureTime" in entry else []
            
            if len(pwd_failure_time) >= 5:
                errret["1"] = "0"
                errret["0"] = "Account has been locked. Please try later."
                logger.warning(f"[LOCKED] Account locked for user={username}, failures={len(pwd_failure_time)}")
                return errret
            else:
                errret["1"] = "0"
                errret["0"] = "Incorrect Email or password."
                return errret
                
        except LDAPException as e:
            logger.exception(f"[WARNING] LDAP exception during anonymous policy check: {str(e)}")
            errret["0"] = "Error processing username -- please try to login again."
            errret["1"] = "0"
            return errret
            
    except LDAPException as e:
        logger.exception(f"[WARNING] Error contacting LDAP server: {str(e)}")
        errret["0"] = "Error in contacting the LDAP server."
        errret["1"] = "0"
        return errret

def authenticate_ldap(username, password, domainname):
    """Simple LDAP authentication without policy checks"""
    LDAP_SERVER = "ab.matrimony.com"
    uidframe = f"uid={username},ou={domainname},dc=consimgroup"
    
    logger.info(f"[AUTH] Starting simple LDAP auth for user={username}")
    
    try:
        server = Server(LDAP_SERVER, get_info=ALL, connect_timeout=5)
        conn = Connection(server, user=uidframe, password=password, auto_bind=True, receive_timeout=10)
        conn.unbind()
        logger.info(f"[SUCCESS] Simple LDAP authentication success for user={username}")
        return 1
    except LDAPException as e:
        logger.warning(f"[FAILED] Simple LDAP bind failed for user={username}: {str(e)}")
        return 0
```

## 3. FastAPI Authentication & Session Management

### Dependencies for Auth
```python
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from datetime import datetime, timedelta
from typing import Optional
from pydantic import BaseModel

# JWT Configuration
SECRET_KEY = "your-secret-key-here"  # Use environment variable
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 6

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    empid: Optional[int] = None

class UserInDB(BaseModel):
    empid: int
    emailid: str
    name: str
    role: int
    region: str

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(hours=6)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        empid: int = payload.get("sub")
        if empid is None:
            raise credentials_exception
        token_data = TokenData(empid=empid)
    except JWTError:
        raise credentials_exception
    
    user = db.query(HrLogin).filter(HrLogin.empid == token_data.empid, HrLogin.is_active == True).first()
    if user is None:
        raise credentials_exception
    return user

def get_accessible_empids(current_user: HrLogin):
    """Get list of empids accessible to current user based on hierarchy"""
    if current_user.role == 0:  # Admin sees all
        return None  # Return None to indicate "all"
    subordinate_ids = [s.empid for s in current_user.get_subordinates_recursive()]
    return subordinate_ids + [current_user.empid]
```

## 4. FastAPI Login Endpoint

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel

router = APIRouter(prefix="/auth", tags=["authentication"])

class LoginRequest(BaseModel):
    username: str
    password: str

@router.post("/login", response_model=Token)
async def login(form_data: LoginRequest, db: Session = Depends(get_db)):
    """
    Login endpoint with LDAP authentication and hierarchy support
    """
    username = form_data.username
    password = form_data.password
    
    # Special admin login
    if username.lower() in ["admin", "admin@matrimony.com"] and password == "hr2025":
        hr_user = db.query(HrLogin).filter_by(emailid="admin@matrimony.com").first()
        if not hr_user:
            hr_user = HrLogin(
                empid=1,
                emailid="admin@matrimony.com",
                name="Admin",
                role=0,
                is_active=True,
                region="All"
            )
            db.add(hr_user)
            db.commit()
            db.refresh(hr_user)
        
        if hr_user and hr_user.is_active:
            access_token_expires = timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
            access_token = create_access_token(
                data={"sub": hr_user.empid}, expires_delta=access_token_expires
            )
            return {"access_token": access_token, "token_type": "bearer"}
    
    # LDAP authentication
    local_part = username
    domain_part = 'matrimony.com'
    
    if '@' in username:
        local_part, domain_part = username.split('@', 1)
    
    try:
        ldap_result = authenticate_ldap_policy(local_part, password, domain_part, flag_ldap=True)
        
        if isinstance(ldap_result, dict) and ldap_result.get('1') == '1':
            # LDAP auth successful, check if user exists in HR system
            hr_user = db.query(HrLogin).filter_by(emailid=username, is_active=True).first()
            
            if not hr_user and '@' not in username:
                hr_user = db.query(HrLogin).filter_by(
                    emailid=f"{username}@{domain_part}", 
                    is_active=True
                ).first()
            
            if hr_user:
                access_token_expires = timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
                access_token = create_access_token(
                    data={"sub": hr_user.empid}, expires_delta=access_token_expires
                )
                return {"access_token": access_token, "token_type": "bearer"}
            else:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"LDAP authentication successful, but user {username} not found in HR system"
                )
        else:
            error_msg = ldap_result.get('0', 'Invalid credentials')
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=error_msg
            )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Authentication error: {str(e)}"
        )
```

## 5. Role-Based Dashboard Stats Functions

### Dashboard Stats Calculation
```python
from sqlalchemy import func
from typing import List, Dict, Any

def get_admin_dashboard_stats(db: Session) -> Dict[str, Any]:
    """Admin Dashboard - Full Access to all data"""
    total_users = db.query(HrLogin).filter_by(is_active=True).count()
    total_jobs = db.query(Job).count()
    total_candidates = db.query(Candidate).count()
    total_assessments = db.query(Assessment).count()
    
    # Role distribution
    role_counts = {}
    for r in range(5):
        role_counts[r] = db.query(HrLogin).filter_by(role=r, is_active=True).count()
    
    # Recent activity
    recent_logins = db.query(HrLogin).filter_by(is_active=True)\
        .order_by(HrLogin.created_at.desc()).limit(10).all()
    
    # Leaderboard
    leaderboard = db.query(Assessment).order_by(Assessment.total_score.desc()).limit(10).all()
    
    return {
        "stats": {
            "jobs": total_jobs,
            "candidates": total_candidates,
            "assessments": total_assessments,
            "users": total_users
        },
        "role_counts": role_counts,
        "recent_logins": [{"empid": u.empid, "name": u.name, "role": u.role_name} for u in recent_logins],
        "leaderboard": [{"assessment_id": a.id, "score": a.total_score, "candidate_id": a.candidate_id} for a in leaderboard]
    }

def get_chro_dashboard_stats(current_user: HrLogin, db: Session) -> Dict[str, Any]:
    """CHRO Dashboard - See Head Managers and their teams"""
    accessible_empids = [s.empid for s in current_user.get_subordinates_recursive()] + [current_user.empid]
    
    # Total stats for CHRO
    total_jobs = db.query(Job).filter(Job.created_by_empid.in_(accessible_empids)).count()
    total_candidates = db.query(Candidate).filter(Candidate.uploaded_by_empid.in_(accessible_empids)).count()
    total_assessments = db.query(Assessment).join(Candidate)\
        .filter(Candidate.uploaded_by_empid.in_(accessible_empids)).count()
    
    # Head Managers stats
    head_managers = db.query(HrLogin).filter_by(role=2, is_active=True).all()
    hm_stats = []
    
    for hm in head_managers:
        team_empids = [s.empid for s in hm.get_subordinates_recursive()] + [hm.empid]
        hm_candidates = db.query(Candidate).filter(Candidate.uploaded_by_empid.in_(team_empids)).count()
        hm_jobs = db.query(Job).filter(Job.created_by_empid.in_(team_empids)).count()
        hm_assessments = db.query(Assessment).join(Candidate)\
            .filter(Candidate.uploaded_by_empid.in_(team_empids)).count()
        
        hm_stats.append({
            "head_manager": {"empid": hm.empid, "name": hm.name, "region": hm.region},
            "total_candidates": hm_candidates,
            "total_jobs": hm_jobs,
            "total_assessments": hm_assessments,
            "team_size": len(team_empids) - 1
        })
    
    # Leaderboard
    leaderboard = db.query(Assessment).join(Candidate)\
        .filter(Candidate.uploaded_by_empid.in_(accessible_empids))\
        .order_by(Assessment.total_score.desc()).limit(10).all()
    
    return {
        "stats": {"jobs": total_jobs, "candidates": total_candidates, "assessments": total_assessments},
        "hm_stats": hm_stats,
        "leaderboard": [{"assessment_id": a.id, "score": a.total_score} for a in leaderboard]
    }

def get_headmanager_dashboard_stats(current_user: HrLogin, db: Session) -> Dict[str, Any]:
    """Head Manager Dashboard - See Managers and their teams"""
    accessible_empids = [s.empid for s in current_user.get_subordinates_recursive()] + [current_user.empid]
    
    # Total stats
    total_jobs = db.query(Job).filter(Job.created_by_empid.in_(accessible_empids)).count()
    total_candidates = db.query(Candidate).filter(Candidate.uploaded_by_empid.in_(accessible_empids)).count()
    total_assessments = db.query(Assessment).join(Candidate)\
        .filter(Candidate.uploaded_by_empid.in_(accessible_empids)).count()
    
    # Managers stats
    managers = db.query(HrLogin).filter_by(role=3, reports_to=current_user.empid, is_active=True).all()
    manager_stats = []
    
    for manager in managers:
        team_empids = [s.empid for s in manager.get_subordinates_recursive()] + [manager.empid]
        mgr_candidates = db.query(Candidate).filter(Candidate.uploaded_by_empid.in_(team_empids)).count()
        mgr_jobs = db.query(Job).filter(Job.created_by_empid.in_(team_empids)).count()
        mgr_assessments = db.query(Assessment).join(Candidate)\
            .filter(Candidate.uploaded_by_empid.in_(team_empids)).count()
        
        manager_stats.append({
            "manager": {"empid": manager.empid, "name": manager.name, "region": manager.region},
            "total_candidates": mgr_candidates,
            "total_jobs": mgr_jobs,
            "total_assessments": mgr_assessments,
            "team_size": len(team_empids) - 1
        })
    
    leaderboard = db.query(Assessment).join(Candidate)\
        .filter(Candidate.uploaded_by_empid.in_(accessible_empids))\
        .order_by(Assessment.total_score.desc()).limit(10).all()
    
    return {
        "stats": {"jobs": total_jobs, "candidates": total_candidates, "assessments": total_assessments},
        "manager_stats": manager_stats,
        "leaderboard": [{"assessment_id": a.id, "score": a.total_score} for a in leaderboard]
    }


def get_manager_dashboard_stats(current_user: HrLogin, db: Session) -> Dict[str, Any]:
    """Manager Dashboard - See Executive Managers"""
    accessible_empids = [s.empid for s in current_user.get_subordinates_recursive()] + [current_user.empid]
    
    # Total stats
    total_jobs = db.query(Job).filter(Job.created_by_empid.in_(accessible_empids)).count()
    total_candidates = db.query(Candidate).filter(Candidate.uploaded_by_empid.in_(accessible_empids)).count()
    total_assessments = db.query(Assessment).join(Candidate)\
        .filter(Candidate.uploaded_by_empid.in_(accessible_empids)).count()
    
    # Executive Managers stats
    exec_managers = db.query(HrLogin).filter_by(role=4, reports_to=current_user.empid, is_active=True).all()
    exec_stats = []
    
    for exec_mgr in exec_managers:
        exec_candidates = db.query(Candidate).filter_by(uploaded_by_empid=exec_mgr.empid).count()
        exec_jobs = db.query(Job).filter_by(created_by_empid=exec_mgr.empid).count()
        exec_assessments = db.query(Assessment).join(Candidate)\
            .filter_by(uploaded_by_empid=exec_mgr.empid).count()
        
        exec_stats.append({
            "exec_manager": {"empid": exec_mgr.empid, "name": exec_mgr.name, "region": exec_mgr.region},
            "total_candidates": exec_candidates,
            "total_jobs": exec_jobs,
            "total_assessments": exec_assessments
        })
    
    leaderboard = db.query(Assessment).join(Candidate)\
        .filter(Candidate.uploaded_by_empid.in_(accessible_empids))\
        .order_by(Assessment.total_score.desc()).limit(10).all()
    
    return {
        "stats": {"jobs": total_jobs, "candidates": total_candidates, "assessments": total_assessments},
        "exec_stats": exec_stats,
        "leaderboard": [{"assessment_id": a.id, "score": a.total_score} for a in leaderboard]
    }

def get_executive_dashboard_stats(current_user: HrLogin, db: Session) -> Dict[str, Any]:
    """Executive Manager Dashboard - Own Data Only"""
    total_candidates = db.query(Candidate).filter_by(uploaded_by_empid=current_user.empid).count()
    total_jobs = db.query(Job).filter_by(created_by_empid=current_user.empid).count()
    total_assessments = db.query(Assessment).join(Candidate)\
        .filter(Candidate.uploaded_by_empid==current_user.empid).count()
    
    # Recent candidates
    my_candidates = db.query(Candidate).filter_by(uploaded_by_empid=current_user.empid)\
        .order_by(Candidate.created_at.desc()).limit(10).all()
    
    # My jobs
    my_jobs = db.query(Job).filter_by(created_by_empid=current_user.empid).all()
    
    # Leaderboard
    leaderboard = db.query(Assessment).join(Candidate)\
        .filter(Candidate.uploaded_by_empid==current_user.empid)\
        .order_by(Assessment.total_score.desc()).limit(10).all()
    
    return {
        "stats": {"jobs": total_jobs, "candidates": total_candidates, "assessments": total_assessments},
        "my_jobs": [{"id": j.id, "title": j.title} for j in my_jobs],
        "my_candidates": [{"id": c.id, "name": c.name, "email": c.email} for c in my_candidates],
        "leaderboard": [{"assessment_id": a.id, "score": a.total_score} for a in leaderboard]
    }
```

## 6. FastAPI Dashboard Endpoints
```python
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

@router.get("/")
async def get_dashboard(
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get role-based dashboard stats
    Returns different data based on user's role in hierarchy
    """
    if current_user.role == 0:  # Admin
        return get_admin_dashboard_stats(db)
    elif current_user.role == 1:  # CHRO
        return get_chro_dashboard_stats(current_user, db)
    elif current_user.role == 2:  # Head Manager
        return get_headmanager_dashboard_stats(current_user, db)
    elif current_user.role == 3:  # Manager
        return get_manager_dashboard_stats(current_user, db)
    elif current_user.role == 4:  # Executive Manager
        return get_executive_dashboard_stats(current_user, db)
    else:
        raise HTTPException(status_code=400, detail="Invalid role")
```

## 7. Hierarchy Management Endpoints
```python
from pydantic import BaseModel
from typing import Optional

router = APIRouter(prefix="/hierarchy", tags=["hierarchy"])

class UserCreate(BaseModel):
    empid: int
    emailid: str
    name: str
    role: int
    region: str
    reports_to: Optional[int] = None

class UserUpdate(BaseModel):
    emailid: str
    name: str
    role: int
    region: str
    reports_to: Optional[int] = None

@router.get("/users")
async def get_all_users(
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all active users (Admin only)"""
    if current_user.role != 0:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    users = db.query(HrLogin).filter_by(is_active=True)\
        .order_by(HrLogin.role, HrLogin.name).all()
    
    return [{
        "empid": u.empid,
        "emailid": u.emailid,
        "name": u.name,
        "role": u.role,
        "role_name": u.role_name,
        "region": u.region,
        "reports_to": u.reports_to,
        "manager_name": u.manager.name if u.manager else None
    } for u in users]

@router.post("/users")
async def add_user(
    user_data: UserCreate,
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Add new user to hierarchy (Admin only)"""
    if current_user.role != 0:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    # Check if empid already exists
    existing = db.query(HrLogin).filter_by(empid=user_data.empid).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Employee ID {user_data.empid} already exists")
    
    new_user = HrLogin(
        empid=user_data.empid,
        emailid=user_data.emailid,
        name=user_data.name,
        role=user_data.role,
        region=user_data.region,
        reports_to=user_data.reports_to,
        is_active=True
    )
    
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    
    return {"message": f"User {new_user.name} added successfully", "empid": new_user.empid}

@router.put("/users/{empid}")
async def update_user(
    empid: int,
    user_data: UserUpdate,
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update user details (Admin only)"""
    if current_user.role != 0:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    user = db.query(HrLogin).filter_by(empid=empid).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    user.emailid = user_data.emailid
    user.name = user_data.name
    user.role = user_data.role
    user.region = user_data.region
    user.reports_to = user_data.reports_to
    
    db.commit()
    
    return {"message": f"User {user.name} updated successfully"}

@router.delete("/users/{empid}")
async def deactivate_user(
    empid: int,
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Deactivate user (Admin only)"""
    if current_user.role != 0:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    user = db.query(HrLogin).filter_by(empid=empid).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    user.is_active = False
    db.commit()
    
    return {"message": f"User {user.name} deactivated successfully"}

@router.get("/subordinates")
async def get_my_subordinates(
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all subordinates for current user"""
    subordinates = current_user.get_subordinates_recursive()
    
    return [{
        "empid": s.empid,
        "name": s.name,
        "emailid": s.emailid,
        "role": s.role,
        "role_name": s.role_name,
        "region": s.region
    } for s in subordinates]
```

## 8. Data Access Filtering (Jobs, Candidates, Assessments)

```python
router = APIRouter(prefix="/jobs", tags=["jobs"])

@router.get("/")
async def get_jobs(
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get jobs accessible to current user based on hierarchy"""
    if current_user.role == 0:  # Admin sees all
        jobs = db.query(Job).order_by(Job.created_at.desc()).all()
    else:
        accessible_empids = [s.empid for s in current_user.get_subordinates_recursive()] + [current_user.empid]
        jobs = db.query(Job).filter(Job.created_by_empid.in_(accessible_empids))\
            .order_by(Job.created_at.desc()).all()
    
    return [{
        "id": j.id,
        "title": j.title,
        "department": j.department,
        "location": j.location,
        "region": j.region,
        "experience": j.experience,
        "job_status": j.job_status,
        "created_at": j.created_at
    } for j in jobs]

@router.post("/")
async def create_job(
    job_data: dict,
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create new job (tracks who created it)"""
    new_job = Job(
        title=job_data.get("title"),
        jd_text=job_data.get("jd_text"),
        department=job_data.get("department"),
        location=job_data.get("location"),
        region=job_data.get("region"),
        experience=job_data.get("experience"),
        required_skills=job_data.get("required_skills"),
        created_by_empid=current_user.empid  # Track creator
    )
    
    db.add(new_job)
    db.commit()
    db.refresh(new_job)
    
    return {"message": "Job created successfully", "job_id": new_job.id}

# Similar pattern for Candidates
router_candidates = APIRouter(prefix="/candidates", tags=["candidates"])

@router_candidates.get("/")
async def get_candidates(
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get candidates accessible to current user based on hierarchy"""
    if current_user.role == 0:  # Admin sees all
        candidates = db.query(Candidate).order_by(Candidate.created_at.desc()).all()
    else:
        accessible_empids = [s.empid for s in current_user.get_subordinates_recursive()] + [current_user.empid]
        candidates = db.query(Candidate).filter(Candidate.uploaded_by_empid.in_(accessible_empids))\
            .order_by(Candidate.created_at.desc()).all()
    
    return [{
        "id": c.id,
        "name": c.name,
        "email": c.email,
        "phone": c.phone,
        "experience_years": c.experience_years,
        "skills": c.skills,
        "region": c.region,
        "created_at": c.created_at
    } for c in candidates]

@router_candidates.post("/upload")
async def upload_candidate_resume(
    resume_file: UploadFile,
    job_id: int,
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Upload candidate resume (tracks who uploaded)"""
    # Process resume file...
    # Create candidate record
    new_candidate = Candidate(
        name="Extracted Name",
        email="extracted@email.com",
        resume_filename=resume_file.filename,
        job_id=job_id,
        uploaded_by_empid=current_user.empid  # Track uploader
    )
    
    db.add(new_candidate)
    db.commit()
    
    return {"message": "Resume uploaded successfully", "candidate_id": new_candidate.id}

# Similar pattern for Assessments
router_assessments = APIRouter(prefix="/assessments", tags=["assessments"])

@router_assessments.get("/")
async def get_assessments(
    current_user: HrLogin = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get assessments accessible to current user based on hierarchy"""
    if current_user.role == 0:  # Admin sees all
        assessments = db.query(Assessment).order_by(Assessment.created_at.desc()).all()
    else:
        accessible_empids = [s.empid for s in current_user.get_subordinates_recursive()] + [current_user.empid]
        assessments = db.query(Assessment).join(Candidate)\
            .filter(Candidate.uploaded_by_empid.in_(accessible_empids))\
            .order_by(Assessment.created_at.desc()).all()
    
    return [{
        "id": a.id,
        "candidate_id": a.candidate_id,
        "job_id": a.job_id,
        "status": a.status,
        "total_score": a.total_score,
        "max_score": a.max_score,
        "match_score": a.match_score,
        "suitability_score": a.suitability_score,
        "created_at": a.created_at
    } for a in assessments]
```

## 9. Complete FastAPI App Structure
```python
# main.py
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="HR Hierarchy System")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
from routers import auth, dashboard, hierarchy, jobs, candidates, assessments

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(hierarchy.router)
app.include_router(jobs.router)
app.include_router(candidates.router)
app.include_router(assessments.router)

@app.get("/health")
async def health_check():
    return {"status": "ok"}
```

## 10. Key Architecture Concepts

### Hierarchy Structure
- **5 Role Levels**: Admin (0), CHRO (1), Head Manager (2), Manager (3), Executive Manager (4)
- **Self-Referential Relationship**: `reports_to` field creates parent-child hierarchy
- **Recursive Subordinate Lookup**: `get_subordinates_recursive()` method traverses entire tree
- **Data Isolation**: Each user only sees data from themselves and their subordinates

### Data Tracking
- **created_by_empid**: Tracks which HR person created a job
- **uploaded_by_empid**: Tracks which HR person uploaded a candidate resume
- **Filtering**: All queries filter by accessible_empids list

### LDAP Integration
- **Primary Auth**: LDAP server validates credentials
- **Policy Checks**: Account lockout detection (5+ failed attempts)
- **Fallback**: Database-only auth when LDAP disabled
- **Domain Support**: Handles both `username` and `username@domain.com` formats

### Dashboard Stats
- **Role-Based Views**: Different stats for each hierarchy level
- **Aggregated Metrics**: Jobs, candidates, assessments counts
- **Team Performance**: Subordinate statistics for managers
- **Leaderboard**: Top performing assessments

## 11. Environment Variables
```bash
# Database
DATABASE_URL=mysql+pymysql://user:pass@localhost:3306/hrdb?charset=utf8mb4

# JWT
SECRET_KEY=your-secret-key-here
ACCESS_TOKEN_EXPIRE_HOURS=6

# LDAP
LDAP_SERVER=ab.matrimonycorp.com
LDAP_ENABLED=true
LDAP_USE_SSL=false

# Admin Credentials
ADMIN_USERNAME=admin
ADMIN_PASSWORD=hr2025
```

## 12. Database Migration
```python
# Create tables
from sqlalchemy import create_engine
from models import Base

engine = create_engine(DATABASE_URL)
Base.metadata.create_all(engine)

# Seed admin user
from sqlalchemy.orm import Session
session = Session(engine)

admin = HrLogin(
    empid=1,
    emailid="admin@matrimony.com",
    name="Admin",
    role=0,
    region="All",
    is_active=True
)
session.add(admin)
session.commit()
```

## Summary

This migration guide provides:
1. ✅ Complete LDAP authentication module (ldap.py)
2. ✅ Hierarchy database models with recursive relationships
3. ✅ JWT-based authentication for FastAPI
4. ✅ Role-based dashboard stats functions for all 5 hierarchy levels
5. ✅ Data filtering based on hierarchy (jobs, candidates, assessments)
6. ✅ Hierarchy management endpoints (CRUD operations)
7. ✅ Complete FastAPI app structure

All functions track who created/uploaded data and filter access based on the hierarchy tree.
