import sqlite3, json

db_path = r'C:\\Users\\samatha\\Videos\\rme_workspace\\rme_workspace\\dist_current\\RME_Alpha_AI\\_internal\\exports\\planner_knowledge\\RME_PLANNER_KNOWLEDGE.sqlite3'
conn = sqlite3.connect(db_path)
cur = conn.cursor()

print("=== reference_maps sample ===")
cur.execute("SELECT * FROM reference_maps LIMIT 3")
rows = cur.fetchall()
cols = [d[0] for d in cur.description]
print("Columns:", cols)
for row in rows:
    d = dict(zip(cols, row))
    pj = d.get("profile_json")
    if pj:
        try:
            pj_obj = json.loads(pj)
            print("profile_json keys:", list(pj_obj.keys()) if isinstance(pj_obj, dict) else type(pj_obj))
        except:
            print("profile_json (raw):", pj[:200])
    print("  name:", d.get("name"), "width:", d.get("width"), "height:", d.get("height"), "town:", d.get("town_name"))

print()
print("=== reference_floor_profiles sample ===")
cur.execute("SELECT * FROM reference_floor_profiles LIMIT 3")
rows = cur.fetchall()
cols = [d[0] for d in cur.description]
print("Columns:", cols)
for row in rows:
    d = dict(zip(cols, row))
    pj = d.get("profile_json")
    if pj:
        try:
            pj_obj = json.loads(pj)
            print("profile_json keys:", list(pj_obj.keys()) if isinstance(pj_obj, dict) else type(pj_obj))
        except:
            print("profile_json (raw):", pj[:200])
    print("  floor:", d.get("floor"), "width:", d.get("width"), "height:", d.get("height"), "density:", d.get("item_density"), "diversity:", d.get("ground_diversity"))

print()
print("=== towns sample ===")
cur.execute("SELECT * FROM towns LIMIT 5")
rows = cur.fetchall()
cols = [d[0] for d in cur.description]
print("Columns:", cols)
for row in rows:
    print("  ", dict(zip(cols, row)))

print()
print("=== rme_schema_version ===")
cur.execute("SELECT * FROM rme_schema_version")
for row in cur.fetchall():
    print("  ", row)

print()
print("=== material_db_inventory ===")
cur.execute("SELECT * FROM material_db_inventory")
for row in cur.fetchall():
    print("  ", row)

conn.close()