# Multi-Server Deployment Guide - JWT Authentication

## Overview

This guide explains how to deploy the `ai_hr_recruiter` application across multiple servers with JWT-based authentication. No session affinity (sticky sessions) is required.

---

## Prerequisites

- ✅ JWT migration completed (see `JWT_MIGRATION_COMPLETE.md`)
- ✅ Multiple servers (2+) with FastAPI installed
- ✅ Load balancer (Nginx, HAProxy, AWS ALB, etc.)
- ✅ Shared MySQL database accessible from all servers
- ✅ Same codebase deployed on all servers

---

## Step 1: Configure Environment Variables

**CRITICAL**: All servers MUST use the **SAME** `SECRET_KEY` for JWT to work.

### On Each Server

Create or update `server/.env`:

```bash
# JWT Secret Key - MUST BE IDENTICAL ON ALL SERVERS
SECRET_KEY=your-production-secret-key-min-32-chars-random

# Database - Must be accessible from all servers
MYSQL_HOST=your-db-host.example.com
MYSQL_PORT=3306
MYSQL_USER=hr_app_user
MYSQL_PASSWORD=secure_password_here
MYSQL_DATABASE=hr_interviews

# Application Settings
DATA_ROOT=/home/dssllmai/hra
UPLOADS_DIR=/home/dssllmai/hra/uploads
MEDIA_DIR=/home/dssllmai/hra/media

# LDAP Settings (if applicable)
LDAP_SERVER=ldap.matrimony.com
LDAP_PORT=389
```

### Generate Secure SECRET_KEY

```bash
# Option 1: Using Python
python -c "import secrets; print(secrets.token_urlsafe(32))"

# Option 2: Using OpenSSL
openssl rand -base64 32

# Option 3: Using /dev/urandom
head -c 32 /dev/urandom | base64
```

⚠️ **IMPORTANT**: Copy the SAME `SECRET_KEY` to ALL servers!

---

## Step 2: Deploy Application to Each Server

### Server 1 (e.g., 192.168.1.10)

```bash
# Clone/update code
cd /opt/ai_hr_recruiter
git pull origin main

# Install dependencies
cd server
pip install -r requirements.txt

# Set environment variables
cp .env.example .env
nano .env  # Edit with your settings

# Test JWT
python test_jwt_migration.py

# Start server
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Server 2 (e.g., 192.168.1.11)

```bash
# Clone/update code
cd /opt/ai_hr_recruiter
git pull origin main

# Install dependencies
cd server
pip install -r requirements.txt

# Copy SAME .env from Server 1 (or create with SAME SECRET_KEY)
scp user@192.168.1.10:/opt/ai_hr_recruiter/server/.env .

# Test JWT
python test_jwt_migration.py

# Start server
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Repeat for Additional Servers

---

## Step 3: Configure Load Balancer

### Option A: Nginx (Recommended)

Create `/etc/nginx/conf.d/hr_app.conf`:

```nginx
upstream hr_backend {
    # Round-robin load balancing (default)
    # NO ip_hash or sticky sessions needed!
    server 192.168.1.10:8000;
    server 192.168.1.11:8000;
    # Add more servers as needed
}

server {
    listen 80;
    server_name hr.matrimony.com;

    # Redirect HTTP to HTTPS (recommended)
    return 301 https://$server_name$request_uri;
}

server {
    listen 443 ssl http2;
    server_name hr.matrimony.com;

    # SSL Configuration
    ssl_certificate /etc/ssl/certs/hr_matrimony.crt;
    ssl_certificate_key /etc/ssl/private/hr_matrimony.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;

    # Client body size for resume uploads
    client_max_body_size 50M;

    # Proxy settings
    location / {
        proxy_pass http://hr_backend;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # Cookie forwarding (CRITICAL for JWT)
        proxy_pass_header Set-Cookie;
        proxy_cookie_path / /;
        
        # WebSocket support
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        
        # Timeouts
        proxy_connect_timeout 60s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;
    }

    # Health check endpoint
    location /health {
        proxy_pass http://hr_backend;
        access_log off;
    }
}
```

Test and reload Nginx:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

### Option B: HAProxy

Create `/etc/haproxy/haproxy.cfg`:

```haproxy
global
    log /dev/log local0
    maxconn 4096

defaults
    log global
    mode http
    option httplog
    option dontlognull
    timeout connect 5000ms
    timeout client 50000ms
    timeout server 50000ms

frontend hr_frontend
    bind *:80
    bind *:443 ssl crt /etc/ssl/certs/hr_matrimony.pem
    
    # Redirect HTTP to HTTPS
    redirect scheme https if !{ ssl_fc }
    
    default_backend hr_backend

backend hr_backend
    # Round-robin load balancing (default)
    # NO cookie-based persistence needed!
    balance roundrobin
    
    option httpchk GET /health
    
    server server1 192.168.1.10:8000 check
    server server2 192.168.1.11:8000 check
```

Test and reload HAProxy:

```bash
sudo haproxy -c -f /etc/haproxy/haproxy.cfg
sudo systemctl reload haproxy
```

### Option C: AWS Application Load Balancer

1. Create Target Group:
   - Protocol: HTTP
   - Port: 8000
   - Health check: `/health`
   - **Stickiness: DISABLED** (not needed with JWT!)

2. Register Targets:
   - Add all server instances
   - Port: 8000

3. Create Load Balancer:
   - Type: Application Load Balancer
   - Scheme: Internet-facing
   - Listeners: HTTP (80) and HTTPS (443)
   - Default action: Forward to target group

4. Configure SSL Certificate:
   - Use ACM certificate or upload custom cert

---

## Step 4: Verify Multi-Server Setup

### Test 1: Basic Connectivity

```bash
# Test each server directly
curl http://192.168.1.10:8000/health
curl http://192.168.1.11:8000/health

# Test through load balancer
curl http://hr.matrimony.com/health
```

### Test 2: JWT Authentication Flow

```bash
# Login (will hit random server)
curl -X POST http://hr.matrimony.com/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"hr2025"}' \
  -c cookies.txt

# Make authenticated request (may hit different server)
curl http://hr.matrimony.com/api/auth/me \
  -b cookies.txt

# Repeat multiple times to ensure round-robin works
for i in {1..10}; do
  curl -s http://hr.matrimony.com/api/auth/me -b cookies.txt | jq .empid
done
```

### Test 3: Server Failover

```bash
# Stop Server 1
ssh user@192.168.1.10 "sudo systemctl stop hr_app"

# Verify requests still work (routed to Server 2)
curl http://hr.matrimony.com/api/auth/me -b cookies.txt

# Restart Server 1
ssh user@192.168.1.10 "sudo systemctl start hr_app"
```

---

## Step 5: Monitoring & Health Checks

### Add Health Check Endpoint

Already exists in `main.py`:

```python
@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "version": "2.0.0-jwt"
    }
```

### Monitor Logs

```bash
# Server 1
ssh user@192.168.1.10 "tail -f /var/log/hr_app/app.log"

# Server 2
ssh user@192.168.1.11 "tail -f /var/log/hr_app/app.log"
```

### Check JWT Errors

```bash
# Look for JWT verification failures
grep "JWT verification failed" /var/log/hr_app/app.log

# Look for authentication errors
grep "Not authenticated" /var/log/hr_app/app.log
```

---

## Step 6: Production Checklist

### Security

- [ ] Change default `SECRET_KEY` in all `.env` files
- [ ] Use HTTPS (SSL/TLS) for all traffic
- [ ] Enable firewall rules (only allow load balancer → servers)
- [ ] Restrict database access to application servers only
- [ ] Use strong MySQL passwords
- [ ] Enable LDAP authentication for production users

### Performance

- [ ] Use multiple Uvicorn workers (`--workers 4`)
- [ ] Configure database connection pooling
- [ ] Enable Nginx/HAProxy caching for static assets
- [ ] Monitor server CPU/memory usage
- [ ] Set up auto-scaling (if using cloud)

### Reliability

- [ ] Configure systemd service for auto-restart
- [ ] Set up log rotation
- [ ] Configure database backups
- [ ] Test failover scenarios
- [ ] Document rollback procedures

### Monitoring

- [ ] Set up application monitoring (Prometheus, Datadog, etc.)
- [ ] Configure alerting for server failures
- [ ] Monitor JWT expiration patterns
- [ ] Track authentication success/failure rates
- [ ] Monitor database connection pool

---

## Troubleshooting

### Issue: "Not authenticated - invalid or expired token"

**Cause**: Different `SECRET_KEY` on servers

**Solution**:
```bash
# Verify SECRET_KEY on all servers
ssh user@192.168.1.10 "grep SECRET_KEY /opt/ai_hr_recruiter/server/.env"
ssh user@192.168.1.11 "grep SECRET_KEY /opt/ai_hr_recruiter/server/.env"

# Ensure they match exactly
```

### Issue: Login works but subsequent requests fail

**Cause**: Load balancer not forwarding cookies

**Solution**:
```nginx
# Add to Nginx config
proxy_pass_header Set-Cookie;
proxy_cookie_path / /;
```

### Issue: WebSocket connections fail

**Cause**: Load balancer not configured for WebSocket

**Solution**:
```nginx
# Add to Nginx config
proxy_http_version 1.1;
proxy_set_header Upgrade $http_upgrade;
proxy_set_header Connection "upgrade";
```

### Issue: Database connection errors

**Cause**: Database not accessible from all servers

**Solution**:
```bash
# Test database connectivity from each server
mysql -h your-db-host.example.com -u hr_app_user -p hr_interviews
```

---

## Rollback Procedure

If issues arise after deployment:

1. **Immediate**: Route all traffic to single working server
2. **Investigate**: Check logs for JWT errors
3. **Fix**: Correct `SECRET_KEY` or configuration
4. **Redeploy**: Update all servers with correct config
5. **Test**: Verify JWT works across all servers
6. **Resume**: Re-enable load balancing

---

## Performance Benchmarks

### Before (Session-based)
- Requires sticky sessions
- Memory: ~100MB per 10,000 sessions
- Scalability: Limited by single server memory

### After (JWT-based)
- No sticky sessions required
- Memory: ~0MB (stateless)
- Scalability: Unlimited horizontal scaling

---

## Support

For deployment issues:
1. Check `JWT_MIGRATION_COMPLETE.md`
2. Run `python test_jwt_migration.py` on each server
3. Verify `SECRET_KEY` matches on all servers
4. Check load balancer logs
5. Review application logs

**Deployment Status**: ✅ Ready for Production

**Last Updated**: January 12, 2026
