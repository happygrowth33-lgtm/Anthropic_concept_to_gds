import sqlite3,collections,json,sys
from pathlib import Path
base=Path(__file__).resolve().parent.parent
con=sqlite3.connect((base/'generated/trace.sqlite').as_uri()+'?mode=ro',uri=True);con.row_factory=sqlite3.Row
data=[dict(x)for x in con.execute("select * from source_item where disposition='candidate' order by rowid")]
blank=[r for r in data if not r['proposed_parent']]
if __name__=='__main__':
 for i,r in enumerate(blank):print('%03d'% (i+1),r['id'],r['section'][:17] if r['page'] else '',r['text'][:int(sys.argv[1])])
