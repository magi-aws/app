"""Identity is an optional application capability, independent of engine/storage."""

import os
from .supabase import SupabaseAuth


def configured_auth():
    provider = os.getenv("IAC_AUTH_PROVIDER", "disabled")
    if provider == "disabled":
        return None
    if provider == "cognito":
        from .cognito import CognitoAuth
        return CognitoAuth(os.getenv("IAC_COGNITO_POOL_ID", ""), os.getenv("IAC_COGNITO_CLIENT_ID", ""),
                           os.getenv("IAC_COGNITO_DOMAIN_PREFIX", ""))
    if provider != "supabase":
        raise ValueError("IAC_AUTH_PROVIDER must be disabled, cognito or supabase.")
    return SupabaseAuth(
        os.getenv("IAC_SUPABASE_URL", ""),
        os.getenv("IAC_SUPABASE_PUBLISHABLE_KEY", ""),
        verification=os.getenv("IAC_SUPABASE_VERIFICATION", "remote"),
    )
