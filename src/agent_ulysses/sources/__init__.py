"""Source adapter registry.

All source adapters register themselves here. The pipeline looks up
adapters by name from this registry.
"""

from typing import Type

from .base import BaseSourceAdapter

# Registry: adapter_name -> adapter_class
SOURCE_REGISTRY: dict[str, Type[BaseSourceAdapter]] = {}


def register_source(name: str):
    """Decorator to register a source adapter.

    Args:
        name: Adapter name matching sources.yaml adapter field.
    """
    def decorator(cls: Type[BaseSourceAdapter]) -> Type[BaseSourceAdapter]:
        SOURCE_REGISTRY[name] = cls
        return cls
    return decorator


def get_adapter(name: str) -> Type[BaseSourceAdapter]:
    """Look up a registered source adapter by name.

    Args:
        name: Adapter name.

    Returns:
        Adapter class.

    Raises:
        KeyError: If adapter is not registered.
    """
    if name not in SOURCE_REGISTRY:
        available = ", ".join(sorted(SOURCE_REGISTRY.keys()))
        raise KeyError(
            f"Unknown source adapter '{name}'. Available: {available}"
        )
    return SOURCE_REGISTRY[name]


# Import adapters to trigger registration
from . import grants_gov  # noqa: E402, F401
from . import sam_gov  # noqa: E402, F401
from . import nsf  # noqa: E402, F401
from . import challenge_gov  # noqa: E402, F401
from . import generic_web  # noqa: E402, F401
from . import manual_seed  # noqa: E402, F401

__all__ = [
    "SOURCE_REGISTRY",
    "register_source",
    "get_adapter",
    "BaseSourceAdapter",
]
