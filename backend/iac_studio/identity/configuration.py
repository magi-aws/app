"""Identity is an optional application capability, independent of engine/storage."""

import os
from .supabase import SupabaseAuth


def configured_auth():
    provider = os.getenv("IAC_AUTH_PROVIDER", "disabled")
    if provider == "disabled":
        return None
    if provider != "supabase":
        raise ValueError("IAC_AUTH_PROVIDER must be disabled or supabase.")
    return SupabaseAuth(
        os.getenv("IAC_SUPABASE_URL", ""),
        os.getenv("IAC_SUPABASE_PUBLISHABLE_KEY", ""),
        verification=os.getenv("IAC_SUPABASE_VERIFICATION", "remote"),
    )
