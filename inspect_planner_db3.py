import sqlite3, json

db_path = r'C:\\Users\\samatha\\Videos\\rme_workspace\\rme_workspace\\dist_current\\RME_Alpha_AI\\_internal\\exports\\planner_knowledge\\RME_PLANNER_KNOWLEDGE.sqlite3'
conn = sqlite3.connect(db_path)
cur = conn.cursor()

print("=== Full Pantano map row ===")
cur.execute("SELECT * FROM reference_maps WHERE name = ?", ("Pantano",))
row = cur.fetchone()
cols = [d[0] for d in cur.description]
d = dict(zip(cols, row))
for k, v in d.items():
    if k == "profile_json":
        pj = json.loads(v)
        print(k + ":")
        print(json.dumps(pj, indent=2, ensure_ascii=False)[:3000])
        print("... (truncated)")
    else:
        print(k + ":", v)

print()
print("=== Floor profiles for Pantano (reference_id from above) ===")
cur.execute("SELECT * FROM reference_floor_profiles WHERE reference_id = ?", (d["id"],))
for row in cur.fetchall():
    cols2 = [c[0] for c in cur.description]
    d2 = dict(zip(cols2, row))
    pj2 = json.loads(d2["profile_json"])
    print(json.dumps(pj2, indent=2, ensure_ascii=False)[:2000])
    print("---")

conn.close()