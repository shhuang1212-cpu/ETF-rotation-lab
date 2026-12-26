import unittest
from copy import deepcopy
from decimal import Decimal as D
from wealth_os.ledger import demo_model,replay,export_model,import_model,add_event
from wealth_os.journal import (DEMO_CSV,parse_trade_csv,parse_trade_output,stage_rows,
    preview_batch,apply_batch,journal_summary,image_mime)

NOW="2026-12-26"
class BatchTests(unittest.TestCase):
    def setUp(self):
        self.m=demo_model()
        self.raw=DEMO_CSV.encode("utf-8-sig")
        self.rows=stage_rows(parse_trade_csv(self.raw),self.raw,"CSV","A")
    def reject(self,rows=None):
        original=deepcopy(self.m)
        self.assertTrue(preview_batch(self.m,rows or self.rows,NOW)["errors"])
        with self.assertRaises(ValueError):apply_batch(self.m,rows or self.rows,NOW)
        self.assertEqual(original,self.m)
    def test_demo(self):
        p=preview_batch(self.m,self.rows,NOW); self.assertFalse(p["errors"])
        self.assertEqual(len(self.m["events"]),3)
        n=apply_batch(self.m,self.rows,NOW);r=replay(n)
        self.assertEqual(r["nav"],D("174555")); self.assertEqual(r["cash"],D("145055"))
        self.assertEqual(r["realized"],D("19965")); self.assertEqual(r["fees"],D("45"))
        self.assertEqual(r["positions"][0]["quantity"],D("50"))
        self.assertEqual(n["schema_version"],2)
        self.assertEqual(import_model(export_model(n)),n)
        self.assertEqual(n["documents"][0]["selected"],2)
        self.assertEqual(n["events"][-1]["source_row"],2)
    def test_hash_duplicate(self):
        self.m=apply_batch(self.m,self.rows,NOW);self.reject()
    def test_cropped_duplicate(self):
        self.m=apply_batch(self.m,self.rows,NOW)
        new=stage_rows(parse_trade_csv(self.raw),b"another file","OCR","A")
        self.reject(new)
    def test_ref_duplicate_existing_even_different_qty(self):
        self.m=apply_batch(self.m,self.rows,NOW)
        new=stage_rows(parse_trade_csv(self.raw),b"different","CSV","A")
        new[0].update(quantity="1",gross_reported="",net_reported="");new[1]["include"]=False
        self.reject(new)
    def test_economic_duplicate_no_ref(self):
        self.m=apply_batch(self.m,self.rows,NOW)
        new=stage_rows(parse_trade_csv(self.raw),b"different","CSV","A")
        new[0].update(ref="",distinct=True);new[1]["include"]=False
        self.reject(new)
    def test_independent_same_economics(self):
        self.m=apply_batch(self.m,self.rows,NOW)
        new=stage_rows(parse_trade_csv(self.raw),b"different","CSV","A")
        new[0].update(ref="distinct-21");new[1]["include"]=False
        self.reject(new)
        new[0]["distinct"]=True
        self.assertFalse(preview_batch(self.m,new,NOW)["errors"])
    def test_same_batch_duplicate(self):
        other=stage_rows(parse_trade_csv(self.raw),b"another","OCR","A")
        other[0]["ref"]="other";other[1]["include"]=False
        self.reject(self.rows+other)
    def test_exclusion(self):
        self.rows[1].update(include=False,status="UNFILLED")
        n=apply_batch(self.m,self.rows,NOW)
        self.assertEqual(len(n["events"]),4);self.assertEqual(n["documents"][0]["excluded"],1)
    def test_unknown_status(self):
        self.rows[0]["status"]="";self.reject()
    def test_unfilled(self):
        self.rows[0]["status"]="UNFILLED";self.reject()
    def test_missing_fee(self):
        self.rows[0]["fee"]="";self.reject()
    def test_missing_tax(self):
        self.rows[0]["tax"]="";self.reject()
    def test_unknown_currency(self):
        self.rows[0]["currency"]="";self.reject()
    def test_bad_unit(self):
        self.rows[0]["unit"]="";self.reject()
    def test_lot(self):
        self.rows[0].update(quantity="0.1",unit="LOT")
        n=apply_batch(self.m,self.rows,NOW)
        self.assertEqual(D(n["events"][-2]["quantity"]),D(100))
    def test_fractional_share(self):
        self.rows[0].update(quantity="0.1",unit="SHARE",gross_reported="",net_reported="");self.reject()
    def test_future(self):
        self.rows[0]["date"]="2026-12-27";self.reject()
    def test_preopening(self):
        self.rows[0]["date"]="2026-12-20";self.reject()
    def test_amount_mismatch(self):
        self.rows[0]["gross_reported"]="1180";self.reject()
    def test_net_mismatch(self):
        self.rows[0]["net_reported"]="12000";self.reject()
    def test_cash_insufficient(self):
        self.rows[0].update(quantity="100000",gross_reported="",net_reported="");self.reject()
    def test_oversell(self):
        self.rows[1].update(quantity="101",gross_reported="",net_reported="");self.reject()
    def test_wrong_same_day_order(self):
        self.rows[1]["order"]=1;self.rows[0]["order"]=2;self.reject()
    def test_no_included(self):
        for row in self.rows:row["include"]=False
        self.reject()
    def test_missing_mark_not_fabricated(self):
        self.rows[0].update(symbol="0050");self.rows[1]["include"]=False
        p=preview_batch(self.m,self.rows,NOW)
        self.assertFalse(p["errors"]); self.assertIsNone(p["after"]["nav"])
        self.assertIsNone(p["after"]["twr"])
    def test_invalid_account(self):
        self.rows[0]["account"]="fake";self.reject()
    def test_source_row_duplicate(self):
        self.rows[1]["source_row"]=1
        with self.assertRaises(ValueError):preview_batch(self.m,self.rows,NOW)
    def test_behavior(self):
        r=replay(apply_batch(self.m,self.rows,NOW));s=journal_summary(r["trades"])
        self.assertEqual(s["trades"],5);self.assertEqual(s["sells"],2);self.assertEqual(s["wins"],1)
        self.assertEqual(s["realized"],D("19965"));self.assertEqual(s["missing_review"],4)
        self.assertEqual(s["emotions"]["😐 冷靜"],2)

class ParserTests(unittest.TestCase):
    def test_csv_leading_zero(self):
        raw=DEMO_CSV.replace("DEMO,100","0050,100").encode()
        self.assertEqual(parse_trade_csv(raw)[0]["symbol"],"0050")
    def test_ocr_leading_zero(self):
        rows=parse_trade_output('[{"symbol":50,"quantity":100},{"symbol":"0050","fee":null}]')
        self.assertEqual(rows[0]["symbol"],""); self.assertEqual(rows[1]["symbol"],"0050")
        self.assertEqual(rows[1]["fee"],"")
    def test_ocr_empty(self):self.assertEqual(parse_trade_output("[]"),[])
    def test_ocr_extra_ignored(self):
        r=parse_trade_output('[{"symbol":"0050","reason":"bad","account":"X"}]')[0]
        self.assertNotIn("reason",r);self.assertNotIn("account",r)
    def test_csv_wrong_header(self):
        with self.assertRaises(ValueError):parse_trade_csv(b"symbol,price\n0050,10")
    def test_csv_extra_column(self):
        with self.assertRaises(ValueError):parse_trade_csv((DEMO_CSV.strip()+",extra").encode())
    def test_invalid_image(self):
        with self.assertRaises(ValueError):image_mime(b"not an image")
    def test_ocr_nonstring_ref(self):
        self.assertEqual(parse_trade_output('[{"ref":123}]')[0]["ref"],"")
