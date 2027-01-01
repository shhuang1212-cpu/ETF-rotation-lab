"""Run only when actual Streamlit + Plotly are installed; no external cloud secrets."""
import unittest
from wealth_os import navigation as nav
import importlib.util
from pathlib import Path
HAS_UI=all(importlib.util.find_spec(x) is not None for x in ('streamlit','plotly','pandas'))
@unittest.skipUnless(HAS_UI,"Streamlit/Plotly not installed in offline environment")
class StreamlitSmoke(unittest.TestCase):
    def _navigate(self,at,page):
        key="nav9a_open_"+nav.ROUTES[page][0]
        next(x for x in at.button if x.key==key).click().run()
        self.assertFalse(at.exception,page)
        self.assertEqual(at.session_state[nav.ROUTE_KEY],page)

    def test_phase9a_home_guide_period_and_back_navigation(self):
        from streamlit.testing.v1 import AppTest
        from copy import deepcopy
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=45)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        self.assertFalse(at.exception)
        original=deepcopy(at.session_state["wo_model"])
        self.assertEqual(at.session_state[nav.ROUTE_KEY],nav.HOME)
        next(x for x in at.radio if x.key=="nav9a_basis_widget").set_value("actual").run()
        self.assertFalse(at.exception)
        period=deepcopy(at.session_state[nav.PERIOD_KEY])
        next(x for x in at.button if x.key=="nav9a_guide_2").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state[nav.ROUTE_KEY],nav.CHECKUP)
        self.assertEqual(at.session_state[nav.PERIOD_KEY],period)
        next(x for x in at.button if x.key=="nav9a_return_home").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state[nav.ROUTE_KEY],nav.HOME)
        self.assertEqual(at.session_state[nav.PERIOD_KEY],period)
        self._navigate(at,"SaaS 顧問服務整合中心")
        next(x for x in at.button if x.key=="nav9a_advisor_to_member").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state[nav.ROUTE_KEY],"多會員與個人化管理")
        self.assertEqual(at.session_state["wo_model"],original)

    def test_demo_ten_pages(self):
        from streamlit.testing.v1 import AppTest
        # Explicitly disable cloud configuration in this isolated test.
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=20)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        self.assertFalse(at.exception)
        for page in ("編輯財務資料","投資日誌","匯入與備份","保險與家庭風險","每月存股與 ETF 輪動","家庭財務健檢報告","槓桿風險雷達與防禦緩衝池","家庭現金流與負債管理","不動產資產與經營管理","個人稅務與節稅","退休現金流與財富自由","Die With Zero 人生管理","策略研究與量化回測實驗室","AI 投資委員會｜CFA Agent","AI 財務顧問與 LINE 整合","LINE 智慧存股管家","家庭治理與 SaaS 商業化","AI 家庭顧問團","家庭財富治理中心","多會員與個人化管理","SaaS 顧問服務整合中心","家庭財富總覽"):
            self._navigate(at,page)
            self.assertFalse(at.exception,page)

    def test_insurance_sample_and_home(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=20)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        self._navigate(at,"保險與家庭風險")
        self.assertFalse(at.exception)
        next(x for x in at.button if x.label=="載入虛構示範案例").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.session_state["wo_model"]["insurance_plan"]["policies"]),1)
        self._navigate(at,"家庭財富總覽")
        self.assertFalse(at.exception)

    def test_preserve_insurance_across_rotation(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=30)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        self._navigate(at,"保險與家庭風險")
        next(x for x in at.button if x.label=="載入虛構示範案例").click().run()
        self.assertFalse(at.exception)
        self.assertEqual([x.label for x in at.tabs],["保障總覽","保單清冊","家庭風險試算"])
        policy=at.session_state["wo_model"]["insurance_plan"]
        self._navigate(at,"每月存股與 ETF 輪動")
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"]["insurance_plan"],policy)
        self._navigate(at,"保險與家庭風險")
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"]["insurance_plan"],policy)

    def test_risk_sandbox_and_linked(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=30)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=at.session_state["wo_model"]
        self._navigate(at,"槓桿風險雷達與防禦緩衝池")
        self.assertFalse(at.exception)
        next(x for x in at.slider if x.label=="模擬市場跌幅（%）").set_value(50).run()
        self.assertFalse(at.exception)
        next(x for x in at.radio if x.label=="檢視資料").set_value("連動帳本（封測）").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)

    def test_cashflow_sandbox_and_linked(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=30)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=at.session_state["wo_model"]
        self._navigate(at,"家庭現金流與負債管理")
        self.assertFalse(at.exception)
        next(x for x in at.radio if x.label=="收支基準").set_value("actual").run()
        self.assertFalse(at.exception)
        next(x for x in at.radio if x.label=="檢視資料").set_value("連動帳本（封測）").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)

    def test_property_sandbox_and_linked(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=30)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=at.session_state["wo_model"]
        self._navigate(at,"不動產資產與經營管理")
        self.assertFalse(at.exception)
        self.assertEqual([x.label for x in at.tabs],["物業營運總覽","租約與收租","翻修與開發專案","持有 vs. 出售情境"])
        next(x for x in at.radio if x.label=="檢視資料").set_value("連動帳本（封測）").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)

    def test_tax_sandbox_and_linked(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=30)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=at.session_state["wo_model"]
        self._navigate(at,"個人稅務與節稅")
        self.assertFalse(at.exception)
        self.assertEqual([x.label for x in at.tabs],["綜所稅與股利精算","海外所得與傳承","節稅行動與不動產","年度資料與稅費水庫"])
        next(x for x in at.radio if x.label=="檢視資料").set_value("連動帳本（封測）").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)

    def test_retirement_sandbox_and_linked(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=30)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=at.session_state["wo_model"]
        self._navigate(at,"退休現金流與財富自由")
        self.assertFalse(at.exception)
        self.assertEqual([x.label for x in at.tabs],["自由進度與分齡現金流","蒙地卡羅與股災壓測","動態護欄與三桶金","勞保／勞退與核對"])
        next(x for x in at.selectbox if "報酬順序風險" in x.label).set_value("退休第2年").run()
        self.assertFalse(at.exception)
        next(x for x in at.radio if x.label=="檢視資料").set_value("連動帳本（封測）").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)

    def test_dwz_sandbox_and_linked(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=30)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=at.session_state["wo_model"]
        self._navigate(at,"Die With Zero 人生管理")
        self.assertFalse(at.exception)
        self.assertEqual([x.label for x in at.tabs],["人生時間桶","財富峰值與退休安全底線","季度體驗專款與記憶股息","生前暖手贈與"])
        next(x for x in at.button if x.label=="儲存並重算人生情境").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)
        next(x for x in at.radio if x.label=="檢視資料").set_value("連動帳本（封測）").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)
        next(x for x in at.button if x.label=="儲存並重算人生情境").click().run()
        self.assertFalse(at.exception)
        self.assertIn("dwz_plan",at.session_state["wo_model"])
        self._navigate(at,"家庭財富總覽")
        self.assertFalse(at.exception)

    def test_backtest_training_and_reveal(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=60)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=at.session_state["wo_model"]
        self._navigate(at,"策略研究與量化回測實驗室")
        self.assertFalse(at.exception)
        next(x for x in at.radio if x.label=="回測研究版本").set_value("Phase 2.8 自訂研究沙盒").run()
        self.assertFalse(at.exception)
        self.assertEqual([x.label for x in at.tabs],["策略對決與回檔","參數敏感度與滾動檢驗","OOS 與研究審查","交易明細與匯出"])
        self.assertIsNone(at.session_state["bt_lab"]["result"])
        next(x for x in at.button if "凍結候選設定" in x.label).click().run()
        self.assertFalse(at.exception)
        self.assertIsNotNone(at.session_state["bt_lab"]["result"])
        self.assertFalse(at.session_state["bt_lab"]["result"]["gate"]["release"])
        self.assertEqual(at.session_state["wo_model"],original)

    def test_committee_demo_linked_and_ips(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=60)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=at.session_state["wo_model"]
        self._navigate(at,"AI 投資委員會｜CFA Agent")
        self.assertFalse(at.exception)
        next(x for x in at.checkbox if x.label=="確認金額是尚未編列的新增用途，僅記錄虛構情境裁決").set_value(True).run()
        next(x for x in at.button if x.label=="召開 AI 投資委員會（記錄情境裁決）").click().run()
        self.assertFalse(at.exception)
        next(x for x in at.radio if x.label=="治理視角").set_value("統一投資政策書 IPS").run()
        self.assertFalse(at.exception)
        next(x for x in at.radio if x.label=="檢視資料").set_value("連動帳本（封測）").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)

    def test_line_hub_sandbox_and_linked(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=60)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=at.session_state["wo_model"]
        self._navigate(at,"AI 財務顧問與 LINE 整合")
        self.assertFalse(at.exception)
        next(x for x in at.checkbox if x.label=="確認僅模擬掃描與送達").set_value(True).run()
        next(x for x in at.button if x.label=="模擬送出壓力事件").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)
        next(x for x in at.radio if x.label=="檢視資料").set_value("連動帳本（封測）").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)


    def test_governance_family_and_saas_sandbox(self):
        from streamlit.testing.v1 import AppTest
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=30)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=at.session_state["wo_model"]
        self._navigate(at,"家庭治理與 SaaS 商業化")
        self.assertFalse(at.exception)
        self.assertEqual([x.label for x in at.tabs],["家庭角色與沙盒隔離","緊急交接快照","身分聲明與 AI 配額"])
        next(x for x in at.radio if x.label=="治理視角").set_value("SaaS 營運與定價（對外）").run()
        self.assertFalse(at.exception)
        self.assertEqual([x.label for x in at.tabs],["訂閱定價與單位經濟","四階段演進與轉化","品牌、合規與營運設定"])
        self.assertEqual(at.session_state["wo_model"],original)

    def test_phase31_original_and_previous_rotation(self):
        from streamlit.testing.v1 import AppTest
        from copy import deepcopy
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=60)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=deepcopy(at.session_state["wo_model"])
        self._navigate(at,"每月存股與 ETF 輪動")
        self.assertFalse(at.exception)
        self.assertEqual([x.label for x in at.tabs],["三市場價量決策","每月存股與輪轉預演","NRS 與來源核對"])
        next(x for x in at.checkbox if x.label=="確認僅使用虛構歷史情境").set_value(True).run()
        self.assertFalse(at.exception)
        next(x for x in at.radio if x.label=="輪動研究版本").set_value("Phase 2.1 自訂策略與帳本（封測）").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["wo_model"],original)

    def test_phase32_data_quality_page_does_not_fetch_by_default(self):
        from streamlit.testing.v1 import AppTest
        from copy import deepcopy
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/"wealth_os_v2.py"),default_timeout=60)
        at.secrets["wealth_os_cloud"]={"enabled":False}
        at.run()
        original=deepcopy(at.session_state["wo_model"])
        self._navigate(at,"每月存股與 ETF 輪動")
        next(x for x in at.radio if x.label=="輪動研究版本").set_value("Phase 3.2 行情更新與資料品質").run()
        self.assertFalse(at.exception)
        self.assertTrue(any(x.label=="擷取並校驗最新完整行情" for x in at.button))
        self.assertEqual(at.session_state["wo_model"],original)

    def test_phase33_shared_readonly_nrs_page(self):
        from streamlit.testing.v1 import AppTest
        from copy import deepcopy
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/'wealth_os_v2.py'),default_timeout=90)
        at.secrets['wealth_os_cloud']={'enabled':False}
        at.run()
        original=deepcopy(at.session_state['wo_model'])
        for page,selector in [('每月存股與 ETF 輪動','輪動研究版本'),
                              ('策略研究與量化回測實驗室','回測研究版本')]:
            self._navigate(at,page)
            next(x for x in at.radio if x.label==selector).set_value('Phase 3.3 NRS 與價量轉折').run()
            self.assertFalse(at.exception)
            self.assertEqual([x.label for x in at.tabs],['四因子趨勢與決策日','原 NRS 狀態與品質','策略准入與行情候選'])
            next(x for x in at.selectbox if x.label=='市場與 NRS 代理').set_value('SOX').run()
            self.assertFalse(at.exception)
            self.assertEqual(at.session_state['wo_model'],original)

    def test_phase34_empty_store_and_readonly_routes(self):
        from streamlit.testing.v1 import AppTest
        from copy import deepcopy
        root=Path(__file__).resolve().parents[1]
        at=AppTest.from_file(str(root/'wealth_os_v2.py'),default_timeout=90)
        at.secrets['wealth_os_cloud']={'enabled':False}
        at.run()
        original=deepcopy(at.session_state['wo_model'])
        for page,selector in [('每月存股與 ETF 輪動','輪動研究版本'),
                              ('策略研究與量化回測實驗室','回測研究版本')]:
            self._navigate(at,page)
            next(x for x in at.radio if x.label==selector).set_value('Phase 3.4 NRS 每日資料版本').run()
            self.assertFalse(at.exception)
            self.assertEqual([x.label for x in at.tabs],['最新版本與三市場品質','首次觀測與版本紀錄','自動更新與研究閘門'])
            self.assertEqual(at.session_state['wo_model'],original)
