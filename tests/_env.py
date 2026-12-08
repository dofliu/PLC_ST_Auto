"""測試環境隔離(U5)。使用者的電腦可能已設 LLM / embedding 金鑰環境變數、已安裝 pypdf;
「缺金鑰要報錯」之類的測試要先移除這些變數,且只在 with 區塊內生效(不可直接 os.environ.pop,會影響後續測試)。
用法(測試檔可能以 discover -s tests 或 tests.test_x 兩種方式載入):
    sys.path.insert(0, os.path.dirname(__file__)); from _env import no_api_keys"""
import contextlib
import os
from unittest import mock

KEY_VARS = ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY")


@contextlib.contextmanager
def no_api_keys():
    """在 with 區塊內移除所有 LLM / embedding 金鑰環境變數(移除而非設為空字串),離開時還原。"""
    with mock.patch.dict(os.environ):
        for k in KEY_VARS:
            os.environ.pop(k, None)
        yield
