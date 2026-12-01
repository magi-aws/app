"""Public identity boundary used by HTTP policy and scoped repositories."""

from .configuration import configured_auth
from .context import Actor, current_actor
from .supabase import SupabaseAuth

__all__ = ["Actor", "current_actor", "SupabaseAuth", "configured_auth"]
