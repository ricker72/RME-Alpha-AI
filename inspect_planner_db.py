import sqlite3, os

db_dir = r'C:\\Users\\samatha\\Videos\\rme_workspace\\rme_workspace\\dist_current\\RME_Alpha_AI\\_internal\\exports\\planner_knowledge'

for fname in sorted(os.listdir(db_dir)):
    if not fname.endswith('.sqlite3'):
        continue
    db_path = os.path.join(db_dir, fname)
    print("=" * 60)
    print("DATABASE:", fname)
    print("=" * 60)
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = [r[0] for r in cur.fetchall()]
    print("Tables (" + str(len(tables)) + "):", tables)

    for t in tables:
        is_relevant = 'chunk' in t.lower() or 'biome' in t.lower()
        cur.execute("PRAGMA table_info(" + t + ")")
        cols = cur.fetchall()
        cur.execute("SELECT COUNT(*) FROM " + t)
        cnt = cur.fetchone()[0]

        if is_relevant:
            print("\n  >>> RELEVANT TABLE: '" + t + "' <<<")
        print("  Table '" + t + "' (" + str(cnt) + " rows):")
        for c in cols:
            mark = " <<< RELEVANT" if is_relevant else ""
            print("    - " + c[1] + " (" + c[2] + ") " + ("NOT NULL" if c[3] else "NULL") + " default=" + str(c[4]) + " pk=" + str(c[5]) + mark)

    conn.close()
