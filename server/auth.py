"""
Authentication module with JWT and LDAP support
"""
import os
from datetime import datetime, timedelta
from typing import Optional
from jose import JWTError, jwt
from passlib.context import CryptContext
from database import get_db_connection
from ldap import authenticate_ldap_policy
# ============================================================================
# JWT CONFIGURATION - Stateless authentication for multi-server deployment
# ============================================================================
SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-change-in-production-2025")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 1  # 7 days for production multi-server setup
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    """
    Create JWT access token for stateless authentication
    
    Args:
        data: Payload dict containing user claims (empid, role, region)
        expires_delta: Optional custom expiration time
        
    Returns:
        Encoded JWT string
    """
    to_encode = data.copy()
    
    # Convert empid to string for JWT standard compliance
    if "sub" in to_encode:
        to_encode["sub"] = str(to_encode["sub"])
    
    # Set expiration time
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    
    # Add standard JWT claims
    to_encode.update({
        "exp": expire,
        "iat": datetime.utcnow()  # Issued at timestamp
    })
    
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt
def verify_token(token: str) -> Optional[dict]:
    """
    Verify JWT token and extract payload
    
    Args:
        token: JWT token string
        
    Returns:
        Dict with empid, role, region if valid, None if invalid/expired
        
    Raises:
        No exceptions - returns None on any error
    """
    try:
        # Decode and verify JWT signature and expiration
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        
        # Extract empid (stored as 'sub' per JWT standard)
        empid = payload.get("sub")
        if empid is None:
            print("JWT verification failed: Missing 'sub' claim")
            return None
        
        # Extract additional claims
        role = payload.get("role")
        region = payload.get("region")
        
        return {
            "empid": int(empid),
            "role": role,
            "region": region
        }
        
    except jwt.ExpiredSignatureError:
        print("JWT verification failed: Token expired")
        return None
    except jwt.JWTClaimsError as e:
        print(f"JWT verification failed: Invalid claims - {e}")
        return None
    except JWTError as e:
        print(f"JWT verification failed: {e}")
        return None
    except Exception as e:
        print(f"JWT verification failed: Unexpected error - {e}")
        return None
def get_user_by_empid(empid: int):
    """Get user from database by empid"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        'SELECT * FROM hr_login WHERE empid = %s AND is_active = 1',
        (empid,)
    )
    user = cursor.fetchone()
    conn.close()
    return user if user else None
def get_user_by_email(email: str):
    """Get user from database by email"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        'SELECT * FROM hr_login WHERE emailid = %s AND is_active = 1',
        (email,)
    )
    user = cursor.fetchone()
    conn.close()
    return user if user else None
def authenticate_user(username: str, password: str):
    """
    Authenticate user with LDAP or admin credentials
    Returns user dict if successful, None otherwise
    """
    # Special admin login
    if username.lower() in ["admin", "admin@matrimony.com"] and password == "hr2025":
        user = get_user_by_email("admin@matrimony.com")
        if user:
            return user
    # LDAP authentication
    local_part = username
    domain_part = 'matrimony.com'
    if '@' in username:
        local_part, domain_part = username.split('@', 1)
    try:
        ldap_result = authenticate_ldap_policy(local_part, password, domain_part, flag_ldap=True)
        if isinstance(ldap_result, dict) and ldap_result.get('1') == '1':
            # LDAP auth successful, check if user exists in HR system
            full_email = username if '@' in username else f"{username}@{domain_part}"
            user = get_user_by_email(full_email)
            if not user and '@' not in username:
                # Try without domain
                user = get_user_by_email(username)
            return user
    except Exception as e:
        print(f"LDAP authentication error: {e}")
        return None
    return None
def get_subordinates_recursive(empid: int):
    """Get all subordinates recursively for a given empid"""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    subordinates = []
    def fetch_subordinates(manager_id):
        cursor.execute(
            'SELECT * FROM hr_login WHERE reports_to = %s AND is_active = 1',
            (manager_id,)
        )
        direct_reports = cursor.fetchall()
        for report in direct_reports:
            subordinates.append(report)
            fetch_subordinates(report['empid'])
    fetch_subordinates(empid)
    conn.close()
    return subordinates
def get_accessible_empids(empid: int, role: int):
    """Get list of empids accessible to user based on hierarchy"""
    if role == 0:  # Admin sees all
        return None  # None indicates "all"
    subordinates = get_subordinates_recursive(empid)
    subordinate_ids = [s['empid'] for s in subordinates]
    return subordinate_ids + [empid]
def can_access_user(current_empid: int, current_role: int, target_empid: int):
    """Check if current user can access target user's data"""
    if current_role == 0:  # Admin sees all
        return True
    accessible_empids = get_accessible_empids(current_empid, current_role)
    return target_empid in accessible_empids
def get_role_name(role: int):
    """Get role name from role number"""
    roles = {
        0: 'Admin',
        1: 'CHRO',
        2: 'Head Manager',
        3: 'Manager',
        4: 'Executive Manager'
    }
    return roles.get(role, 'Unknown')


# ============================================================================
# FASTAPI DEPENDENCY - JWT Authentication
# ============================================================================

def get_current_user_from_jwt(access_token: Optional[str] = None):
    """
    FastAPI dependency to extract and validate current user from JWT cookie
    
    This function replaces the old session-based authentication.
    It reads the JWT from the 'access_token' cookie, verifies it,
    and fetches fresh user data from the database.
    
    Args:
        access_token: JWT token from HttpOnly cookie
        
    Returns:
        User dict from database with all fields
        
    Raises:
        HTTPException 401: If token is missing, invalid, expired, or user not found
    """
    from fastapi import HTTPException, Cookie
    
    # Check if token exists
    if not access_token:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated - missing access token"
        )
    
    # Verify JWT and extract claims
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
