"""Read-only: python interest_stats.py  -> autopost demand-test counts (clicks, unique clickers, emails, by page/day)."""
import json,sys,os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import app
print(json.dumps(app.interest_stats(),indent=1))
