import os
import logging
from typing import Dict
from ldap3 import Server, Connection, SUBTREE, ALL
from ldap3.core.exceptions import LDAPException, LDAPBindError

# ==========================================================
# LOGGING CONFIGURATION
# ==========================================================
LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, "ldap_logs.log")

logger = logging.getLogger("ldap_logger")
logger.setLevel(logging.DEBUG)

# File handler (for persistent logs)
file_handler = logging.FileHandler(LOG_FILE)
file_handler.setLevel(logging.DEBUG)

# Console handler (to show in Flask run output)
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)

formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
file_handler.setFormatter(formatter)
console_handler.setFormatter(formatter)

if not logger.handlers:
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

logger.info("[OK] LDAP logging initialized successfully")


# ==========================================================
# UTILITY FUNCTIONS
# ==========================================================
def _mask_value(value: str, keep: int = 2) -> str:
    """Return a masked representation of sensitive values."""
    if not value:
        return ""
    return value[:keep] + "***" if len(value) > keep else "***"


# ==========================================================
# MAIN LDAP AUTHENTICATION FUNCTIONS
# ==========================================================
def authenticate_ldap_policy(username, password, domainname, flag_ldap=True):
    # Try multiple LDAP servers
    LDAP_SERVERS = [
        "ab.matrimonycorp.com",
        "ab.matrimony.com"
    ]
    errret: Dict[str, str] = {}

    uidframe = f"uid={username},ou={domainname},dc=consimgroup"
    base_dn = f"ou={domainname},dc=consimgroup"

    logger.info(f"[AUTH] Starting LDAP Policy Authentication for user={(username)} domain={domainname}")
    logger.debug(f"User DN: {uidframe}")
    logger.debug(f"Base DN: {base_dn}")

    last_error = None
    for LDAP_SERVER in LDAP_SERVERS:
        logger.debug(f"Trying LDAP server: {LDAP_SERVER}")
        try:
            server = Server(LDAP_SERVER, get_info=ALL, connect_timeout=5)
            logger.debug(f"Connecting to LDAP server={LDAP_SERVER}")

            # Try binding with user DN and password
            logger.info(f"Attempting LDAP bind for user={(username)} on {LDAP_SERVER}")
            user_conn = Connection(server, user=uidframe, password=password, auto_bind=True, receive_timeout=10)
            logger.info(f"[SUCCESS] LDAP bind success for user={(username)} on {LDAP_SERVER}")

            # If flag_ldap is disabled, treat as direct success
            if not flag_ldap:
                errret["1"] = "1"
                errret["0"] = ""
                logger.info("LDAP flag_ldap=False, returning success without policy checks")
                return errret

            errret["0"] = ""
            errret["1"] = "1"
            logger.info("[SUCCESS] LDAP authentication successful with policy check")
            return errret

        except LDAPBindError as bind_error:
            logger.warning(f"[FAILED] LDAP bind failed for user={(username)} on {LDAP_SERVER}: {str(bind_error)}")
            logger.debug(f"Bind error details: {bind_error}")
            last_error = bind_error
            continue  # Try next server

        except LDAPException as e:
            logger.warning(f"[WARNING] Error contacting LDAP server {LDAP_SERVER}: {str(e)}")
            last_error = e
            continue  # Try next server

    # All servers failed, now handle the failure
    if isinstance(last_error, LDAPBindError):
        # Bind failed, try anonymous bind for policy check
        if not flag_ldap:
            errret["1"] = "0"
            errret["0"] = "Incorrect Email or password."
            logger.info("flag_ldap=False, returning incorrect credentials without further checks")
            return errret

        for LDAP_SERVER in LDAP_SERVERS:
            try:
                logger.info(f"Attempting anonymous bind for policy verification on {LDAP_SERVER}...")
                server = Server(LDAP_SERVER, get_info=ALL, connect_timeout=5)
                anon_conn = Connection(server, auto_bind=True, receive_timeout=10)
                logger.debug(f"Anonymous bind successful on {LDAP_SERVER}, searching for user in base_dn={base_dn}")

                search_result = anon_conn.search(
                    search_base=base_dn,
                    search_filter=f"(uid={username})",
                    search_scope=SUBTREE,
                    attributes=["pwdFailureTime", "userPassword", "tokenGroups"]
                )
                logger.debug(f"Search result: {search_result}, entries found: {len(anon_conn.entries)}")

                if len(anon_conn.entries) != 1:
                    logger.warning(f"User entry count unexpected: {len(anon_conn.entries)} for user={(username)}")
                    if len(anon_conn.entries) == 0:
                        logger.warning(f"User {username} not found in LDAP directory at base_dn={base_dn}")
                    else:
                        logger.warning(f"Multiple entries found for user={username}")
                    errret["0"] = "Error processing username -- please try to login again."
                    errret["1"] = "0"
                    return errret

                entry = anon_conn.entries[0]
                logger.debug(f"User entry found: {entry.entry_dn}")
                pwd_failure_time = entry.pwdFailureTime.values if "pwdFailureTime" in entry else []
                logger.debug(f"pwdFailureTime_count={len(pwd_failure_time)}")

                if len(pwd_failure_time) >= 5:
                    errret["1"] = "0"
                    errret["0"] = "Account has been locked. Please try later."
                    logger.warning(f"[LOCKED] Account locked for user={(username)}, failures={len(pwd_failure_time)}")
                    return errret
                else:
                    errret["1"] = "0"
                    errret["0"] = "Incorrect Email or password."
                    logger.warning(f"[FAILED] Incorrect credentials after policy check for user={(username)}, failures={len(pwd_failure_time)}")
                    return errret

            except LDAPException as e:
                logger.warning(f"[WARNING] LDAP exception during anonymous policy check on {LDAP_SERVER}: {str(e)}")
                continue  # Try next server

        # All anonymous binds failed
        errret["0"] = "Error processing username -- please try to login again."
        errret["1"] = "0"
        return errret
    
    # All servers failed with connection errors
    logger.exception(f"[WARNING] Error contacting all LDAP servers: {str(last_error)}")
    errret["0"] = "Error in contacting the LDAP server."
    errret["1"] = "0"
    return errret


def authenticate_ldap(username, password, domainname):
    LDAP_SERVERS = [
        "ab.matrimonycorp.com",
        "ab.matrimony.com"
    ]
    uidframe = f"uid={username},ou={domainname},dc=consimgroup"

    logger.info(f"[AUTH] Starting simple LDAP auth for user={(username)} domain={domainname}")
    logger.debug(f"User DN: {uidframe}")

    for LDAP_SERVER in LDAP_SERVERS:
        try:
            logger.debug(f"Trying LDAP server: {LDAP_SERVER}")
            server = Server(LDAP_SERVER, get_info=ALL, connect_timeout=5)
            conn = Connection(server, user=uidframe, password=password, auto_bind=True, receive_timeout=10)
            conn.unbind()
            logger.info(f"[SUCCESS] Simple LDAP authentication success for user={(username)} on {LDAP_SERVER}")
            return 1
        except LDAPException as e:
            logger.warning(f"[FAILED] Simple LDAP bind failed for user={(username)} on {LDAP_SERVER}: {str(e)}")
            continue
    
    logger.warning(f"[FAILED] All LDAP servers failed for user={(username)}")
    return 0


# ==========================================================
# STANDALONE TEST
# ==========================================================
if __name__ == "__main__":
    username = "xxxxxx"
    password = "xxxxxx"
    domainname = "matrimony.com"

    result = authenticate_ldap_policy(username, password, domainname, flag_ldap=True)
    print("Message:", result.get("0"))
    print("Status:", result.get("1"))

    simple_auth = authenticate_ldap(username, password, domainname)
    print("Simple Auth Success" if simple_auth == 1 else "Simple Auth Failed")
