"""Run after pip install -r requirements.txt in the updated V4.2 repo."""
from streamlit.testing.v1 import AppTest
a=AppTest.from_file('app_v43.py',default_timeout=60).run()
assert not a.exception and any('本次操作清單' in v.value for v in a.subheader)
a.checkbox(key='v43_demo_rotate').set_value(False).run()
assert not a.exception
b=AppTest.from_file('app.py',default_timeout=60)
b.session_state['nav_page_state']='ETF V4.3 執行預演'
b.run()
assert not b.exception and any('ETF V4.3 存股與輪轉執行' in v.value for v in b.header)
print('V4.3 standalone + existing app navigation PASS')
