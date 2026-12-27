"""Headless DWZ page-function regression, independent of Streamlit/Plotly installation.

Runs the real DWZ renderer, cashflow formatters, ledger and numerical model.
The recording UI stand-ins test Python execution and values, not browser HTML,
Plotly rendering, or Streamlit widget event internals.
"""
from copy import deepcopy
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from types import ModuleType
from unittest.mock import patch
import sys
import unittest
from contextlib import nullcontext
from wealth_os import dwz as d, retirement as r
from wealth_os.ledger import demo_model

TODAY="2026-12-27"
ROOT=Path(__file__).resolve().parents[1]

class FakeFigure:
    def __init__(self):self.traces=[]
    def add_scatter(self,**kwargs):
        assert len(kwargs["x"])==len(kwargs["y"])
        self.traces.append(kwargs)
    def add_hline(self,**kwargs):pass
    def add_vline(self,**kwargs):pass
    def update_xaxes(self,**kwargs):pass
    def update_yaxes(self,**kwargs):pass
    def update_layout(self,**kwargs):pass

class Recorder(ModuleType):
    def __init__(self,selection,session=None,overrides=None):
        super().__init__("streamlit")
        self.selection=selection
        self.session_state=deepcopy(session or {})
        self.overrides=overrides or {}
        self.keys=set();self.captions=[];self.warnings=[];self.tables=[];self.figures=[];self.sections=[];self.downloads=[];self.metrics=[]
    def register(self,key):
        if key:
            assert key not in self.keys, f"Duplicate widget key {key}"
            self.keys.add(key)
    def radio(self,label,options,**kwargs):self.register(kwargs.get("key"));return self.selection
    def columns(self,n):return [nullcontext() for _ in range(n if isinstance(n,int) else len(n))]
    def tabs(self,labels):return [nullcontext() for _ in labels]
    def form(self,key,**kwargs):self.register(key);return nullcontext()
    def expander(self,*args,**kwargs):return nullcontext()
    def container(self,*args,**kwargs):return nullcontext()
    def widget(self,label,value,**kwargs):
        self.register(kwargs.get("key"));return self.overrides.get(label,value)
    def number_input(self,label,min_value,max_value,value,**kwargs):
        v=self.widget(label,value,**kwargs)
        assert min_value<=v<=max_value,(label,v,min_value,max_value)
        return v
    slider=number_input
    def selectbox(self,label,options,index=0,**kwargs):
        v=self.widget(label,options[index],**kwargs)
        assert v in options
        if kwargs.get("format_func"): [kwargs["format_func"](x) for x in options]
        return v
    def date_input(self,label,value,min_value,max_value,**kwargs):
        v=self.widget(label,value,**kwargs)
        assert min_value<=v<=max_value,(label,v)
        return v
    def text_input(self,label,value,**kwargs):return self.widget(label,value,**kwargs)
    text_area=text_input
    def checkbox(self,label,value=False,**kwargs):return self.widget(label,value,**kwargs)
    def form_submit_button(self,label,**kwargs):return False
    def button(self,label,**kwargs):self.register(kwargs.get("key"));return False
    def title(self,*args,**kwargs):pass
    def subheader(self,label):self.sections.append(label)
    def caption(self,label):self.captions.append(label)
    def warning(self,label):self.warnings.append(label)
    def info(self,*args,**kwargs):pass
    def error(self,label):raise AssertionError(label)
    def markdown(self,*args,**kwargs):pass
    def write(self,*args,**kwargs):pass
    def progress(self,value,**kwargs):assert 0<=value<=1
    def dataframe(self,df,**kwargs):self.tables.append(df)
    def plotly_chart(self,fig,**kwargs):self.figures.append(fig)
    def download_button(self,label,data,filename,mime,**kwargs):
        self.register(kwargs.get("key"));self.downloads.append((label,data,filename))
    def rerun(self):raise AssertionError("Unexpected rerun in read-only tests")

def load(name):
    spec=spec_from_file_location("wealth_os."+name,ROOT/"wealth_os"/(name+".py"))
    module=module_from_spec(spec);spec.loader.exec_module(module);return module

def render(model,mode="虛構人生沙盒",session=None,overrides=None):
    ui=Recorder(mode,session,overrides);plotly=ModuleType("plotly");go=ModuleType("plotly.graph_objects");go.Figure=FakeFigure;plotly.graph_objects=go
    with patch.dict(sys.modules,{"streamlit":ui,"plotly":plotly,"plotly.graph_objects":go}):
        # Load the real shared UI money formatter, not an easier fake.
        cashflow=load("cashflow_ui")
        sys.modules["wealth_os.cashflow_ui"]=cashflow
        module=load("dwz_ui")
        module.dwz_page(model,TODAY,"0",lambda *args: (_ for _ in ()).throw(AssertionError("Unexpected write")),lambda items:ui.metrics.extend(items))
    return ui

class DWZRender(unittest.TestCase):
    def assert_sections(self,ui):
        self.assertIn("人生時間桶與黃金窗口",ui.sections)
        self.assertIn("相同市場路徑，比較三種人生資金情境",ui.sections)
        self.assertIn("季度應花盡花專款｜先保安全底線",ui.sections)
        self.assertIn("記憶股息庫",ui.sections)
        self.assertIn("暖手傳承｜以贈與人與年度分開核對",ui.sections)
        self.assertEqual(len(ui.downloads),1)
        self.assertFalse(any(x.startswith("情境待核對：") for x in ui.warnings),ui.warnings)
    def test_default_sandbox_renders_all_four_tabs(self):
        m=demo_model();original=deepcopy(m);ui=render(m)
        self.assert_sections(ui)
        self.assertEqual(len(ui.figures),2)
        self.assertEqual(dict(ui.metrics)["當季體驗預算"],"NT$ 100,000")
        self.assertEqual(dict(ui.metrics)["當季已登記花費"],"NT$ 60,000")
        self.assertEqual(dict(ui.metrics)["滑行情境全期足額＋期末底線"],"87.15%")
        self.assertEqual(m,original)
    def test_planned_and_completed_raw_strings(self):
        ui=render(demo_model())
        self.assertIn("已排程｜NT$ 85,000",ui.captions)
        self.assertIn("已完成｜NT$ 60,000",ui.captions)
        self.assertIn("NT$ 85,000",list(ui.tables[0]["預估花費"]))
        self.assertIn("NT$ 60,000",ui.downloads[0][1])
    def test_completed_editor_and_memory_report(self):
        p=d.demo(TODAY);done=next(x for x in p["experiences"] if x["status"]=="已完成")
        ui=render(demo_model(),session={"dwz_sandbox":p},overrides={"體驗項目":done["id"]})
        self.assert_sections(ui)
        self.assertIn("NT$ 60,000",ui.downloads[0][1])
    def test_linked_empty(self):
        m=demo_model();original=deepcopy(m);ui=render(m,"連動帳本（封測）")
        self.assert_sections(ui);self.assertEqual(dict(ui.metrics)["季度預算"],"待確認")
        self.assertFalse(ui.figures);self.assertEqual(m,original)
    def test_linked_saved_and_reserve(self):
        m=d.save(demo_model(),d.demo(TODAY),TODAY);m=d.sync_reserve(m,"2026-Q4",TODAY,True)
        original=deepcopy(m);ui=render(m,"連動帳本（封測）")
        self.assert_sections(ui)
        self.assertEqual(dict(ui.metrics)["現金流水庫登記保留"],"NT$ 0")
        self.assertEqual(dict(ui.metrics)["尚餘預算"],"NT$ 40,000")
        self.assertEqual(m,original)
    def test_gift_and_unknown_year(self):
        ui=render(demo_model(),overrides={"贈與年度":2027})
        self.assert_sections(ui)
        gifts=ui.tables[-1]
        self.assertIn("NT$ 1,000,000",list(gifts["計畫中"]))
        self.assertIn("待確認",list(gifts["適用年度免稅額"]))
    def test_roundtripped_amounts(self):
        from wealth_os.ledger import import_model,export_model
        m=d.save(demo_model(),d.demo(TODAY),TODAY)
        ui=render(import_model(export_model(m)),"連動帳本（封測）")
        self.assert_sections(ui)
        self.assertIn("已排程｜NT$ 85,000",ui.captions)
