# .env Configuration - JWT Migration

## ✅ Your .env is Already Configured!

Good news! Your `.env` file already has everything needed for JWT authentication.

---

## What Was Updated

### Changed
```bash
# OLD (had duplicate JWT_SECRET=)
JWT_SECRET=JWT_SECRET=Z3f9Qe7M2WcKpA6yH8R0bL4XnVJdTUsi5mN_oEFrqYwS1hG

# NEW (correct variable name)
SECRET_KEY=Z3f9Qe7M2WcKpA6yH8R0bL4XnVJdTUsi5mN_oEFrqYwS1hG
```

### Why This Matters
- The JWT code in `auth.py` looks for `SECRET_KEY` (not `JWT_SECRET`)
- Your existing key is secure (47 characters)
- This key is used to sign and verify JWT tokens

---

## ✅ Test Results

```
✅ Custom SECRET_KEY configured
✅ Key Length: 47 characters
✅ JWT creation working
✅ JWT verification working
✅ Expired token handling working
✅ Invalid token handling working
```

**Status: Ready for Production!**

---

## For Multi-Server Deployment

### ⚠️ CRITICAL: Copy This EXACT .env to ALL Servers

When deploying to multiple servers, you MUST copy the **SAME** `.env` file (especially the `SECRET_KEY`) to all servers.

**Why?**
- JWT tokens are signed with `SECRET_KEY`
- Server A signs token with its `SECRET_KEY`
- Server B must verify with the **SAME** `SECRET_KEY`
- Different keys = "Invalid token" errors

### Deployment Steps

1. **Server 1** (Current server - already configured)
   ```bash
   # Already has correct .env
   cd /home/dssllmai/hra/server
   cat .env | grep SECRET_KEY
   # Should show: SECRET_KEY=Z3f9Qe7M2WcKpA6yH8R0bL4XnVJdTUsi5mN_oEFrqYwS1hG
   ```

2. **Server 2** (New server)
   ```bash
   # Copy .env from Server 1
   scp user@server1:/home/dssllmai/hra/server/.env /home/dssllmai/hra/server/.env
   
   # OR manually create with SAME SECRET_KEY
   nano /home/dssllmai/hra/server/.env
   # Paste the SAME SECRET_KEY value
   ```

3. **Server 3, 4, 5...** (Additional servers)
   ```bash
   # Repeat step 2 for each server
   # ALWAYS use the SAME SECRET_KEY
   ```

---

## Verification

### On Each Server

```bash
# 1. Check SECRET_KEY is set
cd /home/dssllmai/hra/server
grep SECRET_KEY .env

# 2. Run JWT test
python test_jwt_migration.py

# 3. Should see all ✅ marks
```

### Verify Keys Match Across Servers

```bash
# Run on your local machine
ssh user@server1 "grep SECRET_KEY /home/dssllmai/hra/server/.env"
ssh user@server2 "grep SECRET_KEY /home/dssllmai/hra/server/.env"
ssh user@server3 "grep SECRET_KEY /home/dssllmai/hra/server/.env"

# All outputs should be IDENTICAL
```

---

## Current .env Key Settings

Your current configuration:

```bash
# JWT Authentication
SECRET_KEY=Z3f9Qe7M2WcKpA6yH8R0bL4XnVJdTUsi5mN_oEFrqYwS1hG

# Database (accessible from all servers)
MYSQL_HOST=172.16.0.122
MYSQL_PORT=3307
MYSQL_USER=infapoc
MYSQL_PASSWORD=infapoc
MYSQL_DATABASE=live_hr

# Application Paths
DATA_ROOT=/home/dssllmai/hra/data
UPLOADS_DIR=/home/dssllmai/hra/data/uploads
MEDIA_DIR=/home/dssllmai/hra/data/media

# Base URL
BASE_URL=http://localhost:5173
INVITE_LINK=http://localhost:5173

# CORS
ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000
```

---

## Production Recommendations

### 1. Update BASE_URL for Production

```bash
# Development
BASE_URL=http://localhost:5173

# Production (update this)
BASE_URL=https://hr.matrimonycorp.com
INVITE_LINK=https://hr.matrimonycorp.com
```

### 2. Update ALLOWED_ORIGINS

```bash
# Development
ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000

# Production (update this)
ALLOWED_ORIGINS=https://hr.matrimonycorp.com,https://devtag.matrimonycorp.com
```

### 3. Enable Email/WhatsApp (Optional)

```bash
# Currently disabled
SMTP_ENABLED=true
WHATSAPP_ENABLED=false

# Update SMTP settings if enabling email invites
SMTP_USERNAME=your_email@gmail.com
SMTP_PASSWORD=your_app_password_here
```

---

## Security Notes

### ✅ Good Practices (Already Following)

- SECRET_KEY is 47 characters (secure length)
- SECRET_KEY is random and unique
- Database credentials are configured
- HTTPS should be used in production

### ⚠️ Important Reminders

1. **Never commit .env to git** (should be in .gitignore)
2. **Use HTTPS in production** (update BASE_URL)
3. **Restrict database access** (firewall rules)
4. **Use strong MySQL password** (consider changing from "infapoc")
5. **Backup .env file** (store securely)

---

## What You DON'T Need to Change

✅ No changes needed for single-server deployment
✅ No changes needed if SECRET_KEY is already set
✅ No changes needed to database settings (if working)
✅ No changes needed to paths (if correct)

---

## Summary

**Current Status:** ✅ Ready to Use

**What Changed:** Fixed `JWT_SECRET` → `SECRET_KEY`

**What You Need to Do:**
- **Single Server:** Nothing! Already configured.
- **Multiple Servers:** Copy this .env to all servers with SAME SECRET_KEY

**Test Command:**
```bash
cd /home/dssllmai/hra/server
python test_jwt_migration.py
```

**Expected Result:** All ✅ marks

---

## Need Help?

- JWT not working? Check `SECRET_KEY` matches on all servers
- Database errors? Verify `MYSQL_*` settings
- CORS errors? Update `ALLOWED_ORIGINS`
- Path errors? Check `DATA_ROOT`, `UPLOADS_DIR`, `MEDIA_DIR`

**Your .env is configured correctly for JWT authentication!** 🎉
