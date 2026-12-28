"""Execute real renderer with recording stubs; not browser/Plotly rendering."""
import unittest,sys,json,io
from copy import deepcopy
from types import ModuleType
from unittest.mock import patch
from test_dwz_render import Recorder,FakeFigure,load,TODAY
from wealth_os.ledger import demo_model
from wealth_os import rotation as r,backtest as b

class Figure(FakeFigure):
    def __init__(self,*args):super().__init__();self.traces.extend(args)
    def add_bar(self,**kwargs):self.add_scatter(**kwargs)
class UI(Recorder):
    def radio(self,label,options,**kwargs):return self.widget(label,self.selection if label=="行情與策略來源" else options[0],**kwargs)
    def button(self,label,**kwargs):
        self.register(kwargs.get("key"))
        return bool(self.overrides.get(label,False)) and not kwargs.get("disabled",False)
    def file_uploader(self,label,**kwargs):self.register(kwargs.get("key"));return self.overrides.get(label)
    def tabs(self,labels):self.tab_labels=labels;return super().tabs(labels)

def render(m,session=None,overrides=None,mode="虛構多空週期＋四檔示範"):
    ui=UI(mode,session,overrides);plotly=ModuleType("plotly");go=ModuleType("plotly.graph_objects");go.Figure=Figure;go.Heatmap=lambda **kw:kw;plotly.graph_objects=go
    with patch.dict(sys.modules,{"streamlit":ui,"plotly":plotly,"plotly.graph_objects":go}):
        sys.modules["wealth_os.cashflow_ui"]=load("cashflow_ui")
        module=load("backtest_ui")
        module.backtest_page(m,TODAY,lambda items:ui.metrics.extend(items))
    return ui
class BacktestRender(unittest.TestCase):
    def test_is_and_reveal(self):
        m=demo_model();original=deepcopy(m);ui=render(m)
        self.assertEqual(len(ui.tab_labels),4)
        self.assertEqual(len(ui.figures),5)
        self.assertEqual(len(ui.downloads),3)
        self.assertIsNone(ui.session_state["bt_lab"]["result"])
        self.assertEqual(dict(ui.metrics)["OOS 驗證"],"尚未揭露")
        report=json.loads(ui.downloads[-1][1]);self.assertIsNone(report["gate"]);self.assertFalse(report["release"])
        revealed=render(m,ui.session_state,{"凍結候選設定並揭露 OOS（研究用）":True})
        self.assertIsNotNone(revealed.session_state["bt_lab"]["result"])
        self.assertNotEqual(dict(revealed.metrics)["OOS 驗證"],"尚未揭露")
        report=json.loads(revealed.downloads[-1][1]);self.assertFalse(report["release"])
        self.assertEqual(m,original)
        stale=render(m,revealed.session_state,{"對稱進出門檻 (σ)":1.2})
        self.assertFalse(stale.figures)
        again=render(m,revealed.session_state,{"對稱進出門檻 (σ)":1.2,"執行樣本內回測與參數熱圖":True,"凍結候選設定並揭露 OOS（研究用）":True})
        self.assertTrue(any("重疊" in x for x in again.warnings))
        self.assertEqual(m,original)
    def test_csv_no_policy(self):
        m=demo_model();ui=render(m,mode="公開行情CSV＋既有研究策略快照")
        self.assertFalse(ui.figures)
    def test_csv_linked_readonly(self):
        m=demo_model();m["rotation_plan"]=dict(policy=r.demo_policy(),drafts=[])
        original=deepcopy(m)
        ui=render(m,mode="公開行情CSV＋既有研究策略快照",overrides={"匯入公開日線行情CSV":io.BytesIO(b.demo_csv(TODAY)),"執行樣本內回測與參數熱圖":True})
        self.assertEqual(len(ui.figures),5);self.assertEqual(m,original)
