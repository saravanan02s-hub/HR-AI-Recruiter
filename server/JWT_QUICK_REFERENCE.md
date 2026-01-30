# JWT Authentication - Quick Reference

## Cookie Name Change

| Before | After |
|--------|-------|
| `session_id` | `access_token` |

## Function Signature Change

```python
# BEFORE
async def my_endpoint(session_id: str = Cookie(None)):
    current_user = get_current_user(session_id)

# AFTER
async def my_endpoint(access_token: str = Cookie(None)):
    current_user = get_current_user(access_token)
```

## Login Flow

```python
# Generate JWT
jwt_payload = {
    "sub": user["empid"],
    "role": user["role"],
    "region": user["region"]
}
access_token = create_access_token(data=jwt_payload)

# Set cookie
response.set_cookie(
    key="access_token",
    value=access_token,
    httponly=True,
    max_age=86400 * 7,  # 7 days
    samesite="lax"
)
```

## Verification Flow

```python
# Verify JWT
token_data = verify_token(access_token)
if not token_data:
    raise HTTPException(401, "Invalid token")

# Fetch user
user = get_user_by_empid(token_data["empid"])
if not user:
    raise HTTPException(401, "User not found")
```

## Environment Variables

```bash
# MUST be same on all servers
SECRET_KEY=your-production-secret-key-here

# Database (accessible from all servers)
MYSQL_HOST=db.example.com
MYSQL_USER=hr_app
MYSQL_PASSWORD=secure_password
MYSQL_DATABASE=hr_interviews
```

## Testing

```bash
# Test JWT functionality
python test_jwt_migration.py

# Test login
curl -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"hr2025"}' \
  -c cookies.txt

# Test authenticated request
curl http://localhost:8000/api/auth/me -b cookies.txt
```

## Key Benefits

✅ Stateless - no server memory needed
✅ Scalable - works across multiple servers
✅ Secure - HttpOnly cookies prevent XSS
✅ 7-day expiration - same as before

## Migration Status

✅ **COMPLETE** - Ready for production deployment

## Files Modified

- `server/auth.py` - JWT functions
- `server/main.py` - All endpoints
- `server/JWT_MIGRATION_COMPLETE.md` - Full documentation
- `server/DEPLOYMENT_GUIDE.md` - Deployment instructions
- `server/test_jwt_migration.py` - Test script

## Common Issues

| Issue | Solution |
|-------|----------|
| "Invalid token" | Check SECRET_KEY matches on all servers |
| "Token expired" | Normal after 7 days - user must re-login |
| Cookies not sent | Check CORS and cookie settings |
| WebSocket fails | Configure load balancer for WebSocket |

## Load Balancer Config

```nginx
# Nginx - NO sticky sessions needed
upstream hr_backend {
    server 192.168.1.10:8000;
    server 192.168.1.11:8000;
}

location / {
    proxy_pass http://hr_backend;
    proxy_pass_header Set-Cookie;
    proxy_cookie_path / /;
}
```

## Monitoring

```bash
# Check JWT errors
grep "JWT verification failed" /var/log/hr_app/app.log

# Check authentication failures
grep "Not authenticated" /var/log/hr_app/app.log
```

---

**Last Updated**: January 12, 2026
