__version__ = "1.0.0rc1"  # D4 發布時改為 1.0.0(pyproject.toml 由此讀取版本);放在 import 之前,子模組可安全引用

from .interpreter import VirtualPLC, STError  # noqa: E402

__all__ = ["VirtualPLC", "STError", "__version__"]
