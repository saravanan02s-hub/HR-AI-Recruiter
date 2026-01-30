# Pre-Deployment Checklist - JWT Migration

## Overview

Use this checklist before deploying the JWT-migrated application to production. Complete each item and check the box.

---

## 1. Code Verification

### Files Modified
- [ ] `server/auth.py` - JWT functions updated
- [ ] `server/main.py` - All endpoints migrated
- [ ] No syntax errors (`python -m py_compile main.py auth.py`)
- [ ] No import errors when starting server

### Session Removal
- [ ] `sessions = {}` removed from main.py
- [ ] No references to `sessions[session_id]` in code
- [ ] All `session_id` parameters changed to `access_token`
- [ ] All `get_current_user(session_id)` changed to `get_current_user(access_token)`

### JWT Implementation
- [ ] `create_access_token()` generates valid JWT
- [ ] `verify_token()` validates JWT correctly
- [ ] JWT expiration set to 7 days
- [ ] JWT includes empid, role, region claims
- [ ] HttpOnly cookie configuration correct

---

## 2. Environment Configuration

### SECRET_KEY
- [ ] SECRET_KEY changed from default value
- [ ] SECRET_KEY is at least 32 characters
- [ ] SECRET_KEY is random and secure
- [ ] **SAME SECRET_KEY on ALL servers** ⚠️ CRITICAL
- [ ] SECRET_KEY stored securely (not in git)

### Database
- [ ] MYSQL_HOST accessible from all servers
- [ ] MYSQL_USER has correct permissions
- [ ] MYSQL_PASSWORD is secure
- [ ] Database connection tested from each server
- [ ] Connection pooling configured

### Other Settings
- [ ] DATA_ROOT path exists on all servers
- [ ] UPLOADS_DIR writable by application
- [ ] MEDIA_DIR writable by application
- [ ] LDAP settings configured (if applicable)

---

## 3. Testing

### Local Testing
- [ ] `python test_jwt_migration.py` passes
- [ ] Login endpoint works
- [ ] JWT cookie is set correctly
- [ ] Protected endpoints require JWT
- [ ] Public endpoints work without JWT
- [ ] Logout clears cookie
- [ ] Expired token returns 401

### Multi-Server Testing
- [ ] Code deployed to all servers
- [ ] Same .env on all servers
- [ ] Login on Server A, request works on Server B
- [ ] Login on Server B, request works on Server A
- [ ] Round-robin load balancing works
- [ ] No sticky sessions required

### Security Testing
- [ ] JavaScript cannot access access_token cookie
- [ ] Invalid JWT returns 401
- [ ] Modified JWT returns 401
- [ ] Deactivated user immediately blocked
- [ ] HTTPS enforced in production

---

## 4. Load Balancer Configuration

### Basic Setup
- [ ] Load balancer configured
- [ ] Multiple backend servers added
- [ ] Health check endpoint configured (`/health`)
- [ ] Round-robin algorithm selected
- [ ] **NO sticky sessions enabled** ⚠️ IMPORTANT

### Cookie Forwarding
- [ ] `Set-Cookie` header forwarded
- [ ] Cookie path preserved
- [ ] HttpOnly attribute preserved
- [ ] SameSite attribute preserved

### SSL/TLS
- [ ] HTTPS enabled
- [ ] Valid SSL certificate installed
- [ ] HTTP redirects to HTTPS
- [ ] TLS 1.2+ enforced

### WebSocket Support (if needed)
- [ ] WebSocket upgrade headers configured
- [ ] Connection upgrade enabled
- [ ] Timeouts configured appropriately

---

## 5. Monitoring & Logging

### Application Logs
- [ ] Log rotation configured
- [ ] JWT errors logged
- [ ] Authentication failures logged
- [ ] Log level appropriate for production
- [ ] Logs accessible for debugging

### Monitoring
- [ ] Health check endpoint monitored
- [ ] Server CPU/memory monitored
- [ ] Database connections monitored
- [ ] JWT expiration patterns tracked
- [ ] Authentication success/failure rates tracked

### Alerts
- [ ] Server down alerts configured
- [ ] High error rate alerts configured
- [ ] Database connection alerts configured
- [ ] Disk space alerts configured

---

## 6. Backup & Recovery

### Backups
- [ ] Database backup configured
- [ ] Backup tested and verified
- [ ] Backup retention policy defined
- [ ] Application code backed up

### Rollback Plan
- [ ] Previous version tagged in git
- [ ] Rollback procedure documented
- [ ] Rollback tested in staging
- [ ] Team knows rollback procedure

---

## 7. Documentation

### Internal Documentation
- [ ] JWT_MIGRATION_COMPLETE.md reviewed
- [ ] DEPLOYMENT_GUIDE.md reviewed
- [ ] JWT_QUICK_REFERENCE.md available
- [ ] Team trained on new authentication

### Operational Documentation
- [ ] Deployment procedure documented
- [ ] Troubleshooting guide available
- [ ] Contact information updated
- [ ] Runbook created

---

## 8. Performance

### Server Configuration
- [ ] Uvicorn workers configured (--workers 4)
- [ ] Worker count appropriate for CPU cores
- [ ] Memory limits configured
- [ ] File descriptor limits increased

### Database
- [ ] Connection pool size configured
- [ ] Query performance optimized
- [ ] Indexes verified
- [ ] Slow query log enabled

### Caching
- [ ] Static assets cached
- [ ] CDN configured (if applicable)
- [ ] Browser caching headers set

---

## 9. Security Hardening

### Application Security
- [ ] SECRET_KEY is strong and unique
- [ ] Admin password changed from default
- [ ] LDAP authentication working
- [ ] SQL injection prevention verified
- [ ] XSS prevention verified (HttpOnly cookies)

### Network Security
- [ ] Firewall rules configured
- [ ] Only necessary ports open
- [ ] Database not publicly accessible
- [ ] Load balancer → servers only
- [ ] SSH key-based authentication

### Access Control
- [ ] Role-based access working
- [ ] Hierarchy permissions working
- [ ] Admin access restricted
- [ ] Audit logging enabled

---

## 10. Final Verification

### Pre-Deployment
- [ ] All checklist items completed
- [ ] Staging environment tested
- [ ] Load testing performed
- [ ] Security scan completed
- [ ] Team approval obtained

### Deployment Day
- [ ] Maintenance window scheduled
- [ ] Team on standby
- [ ] Rollback plan ready
- [ ] Communication sent to users
- [ ] Monitoring dashboard open

### Post-Deployment
- [ ] All servers responding
- [ ] Login working
- [ ] Protected endpoints working
- [ ] Public endpoints working
- [ ] No errors in logs
- [ ] Performance acceptable
- [ ] Users can access system

---

## 11. Troubleshooting Quick Reference

### Issue: "Not authenticated - invalid or expired token"
**Check:**
- [ ] SECRET_KEY same on all servers
- [ ] Token not expired (7 days)
- [ ] Cookie being sent by browser

### Issue: Login works but subsequent requests fail
**Check:**
- [ ] Load balancer forwarding cookies
- [ ] Cookie path correct
- [ ] CORS configuration correct

### Issue: WebSocket connections fail
**Check:**
- [ ] Load balancer WebSocket config
- [ ] Upgrade headers forwarded
- [ ] Timeouts configured

### Issue: Database connection errors
**Check:**
- [ ] Database accessible from all servers
- [ ] Connection credentials correct
- [ ] Connection pool not exhausted

---

## 12. Sign-Off

### Technical Lead
- [ ] Code review completed
- [ ] Architecture approved
- [ ] Security review passed

**Name:** ________________  **Date:** ________  **Signature:** ________________

### DevOps Lead
- [ ] Infrastructure ready
- [ ] Monitoring configured
- [ ] Backups verified

**Name:** ________________  **Date:** ________  **Signature:** ________________

### Project Manager
- [ ] Timeline approved
- [ ] Stakeholders informed
- [ ] Go-live authorized

**Name:** ________________  **Date:** ________  **Signature:** ________________

---

## Deployment Status

**Status:** [ ] Ready for Deployment  [ ] Not Ready

**Deployment Date:** ________________

**Deployed By:** ________________

**Verification Completed:** [ ] Yes  [ ] No

---

## Post-Deployment Notes

```
[Space for notes after deployment]




```

---

**Document Version:** 1.0
**Last Updated:** January 12, 2026
**Next Review:** After deployment
