"""Run only when actual Streamlit + Plotly are installed; no external cloud secrets."""
import unittest
import importlib.util
from pathlib import Path
HAS_UI=all(importlib.util.find_spec(x) is not None for x in ('streamlit','plotly','pandas'))
@unittest.skipUnless(HAS_UI,"Streamlit/Plotly not installed in offline environment")
class StreamlitSmoke(unittest.TestCase):
    def test_demo_four_pages(self):
        from streamlit.testing.v1 import AppTest
        # Explicitly disable cloud configuration in this isolated test.
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=20)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        self.assertFalse(at.exception)
        for page in ("編輯財務資料","投資日誌","匯入與備份","家庭財富總覽"):
            at.radio[0].set_value(page).run()
            self.assertFalse(at.exception,page)
