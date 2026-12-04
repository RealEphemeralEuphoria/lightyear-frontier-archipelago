"""SQLite journal primitives for the save-scoped experimental AP bridge.

Item effects must be idempotent: a crash between game execution and
acknowledgement can cause an action to be retried.
"""
import sqlite3

class BindingError(RuntimeError): pass
class ItemMismatch(RuntimeError): pass
class ItemSequenceGap(ItemMismatch): pass
class InconsistentItems(ItemMismatch): pass

class Journal:
    def __init__(self, path, *, seed, slot, save_id):
        if not all(isinstance(x,str) and x.strip() for x in (seed,slot,save_id)):
            raise ValueError('seed, slot, and save_id are required')
        self.db=sqlite3.connect(path)
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS binding(id INTEGER PRIMARY KEY CHECK(id=1),seed TEXT NOT NULL,slot TEXT NOT NULL,save_id TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS checks(location INTEGER PRIMARY KEY);
          CREATE TABLE IF NOT EXISTS items(idx INTEGER PRIMARY KEY CHECK(idx>=0),item INTEGER NOT NULL,location INTEGER NOT NULL,sender INTEGER NOT NULL,applied INTEGER NOT NULL DEFAULT 0 CHECK(applied IN (0,1)));
          CREATE TABLE IF NOT EXISTS grant_intents(idx INTEGER PRIMARY KEY REFERENCES items(idx));
          CREATE TABLE IF NOT EXISTS grant_receipts(idx INTEGER PRIMARY KEY REFERENCES grant_intents(idx));
        ''')
        try:
            with self.db:
                existing=self.db.execute('SELECT seed,slot,save_id FROM binding WHERE id=1').fetchone()
                if existing is None:
                    self.db.execute('INSERT INTO binding VALUES (1,?,?,?)',(seed,slot,save_id))
                elif existing!=(seed,slot,save_id):
                    raise BindingError('Journal belongs to a different seed, slot, or save')
        except Exception:
            self.db.close();raise
    def close(self): self.db.close()
    def add_check(self, location):
        with self.db: self.db.execute('INSERT OR IGNORE INTO checks VALUES (?)',(location,))
    def add_checks(self, locations):
        with self.db:self.db.executemany('INSERT OR IGNORE INTO checks VALUES (?)',((location,) for location in locations))
    def checks(self): return [row[0] for row in self.db.execute('SELECT location FROM checks ORDER BY location')]
    def receive(self, index, items):
        """Merge an AP indexed item batch; reject gaps or inconsistent replay atomically."""
        if index<0: raise ValueError('negative item index')
        with self.db:
            count=self.db.execute('SELECT COUNT(*) FROM items').fetchone()[0]
            if index>count: raise ItemSequenceGap('item sequence gap; request AP Sync')
            if index==0 and len(items)<count:
                raise InconsistentItems('server inventory is shorter than the persisted journal')
            for pos,item in enumerate(items,index):
                value=(int(item['item']),int(item['location']),int(item['player']))
                previous=self.db.execute('SELECT item,location,sender FROM items WHERE idx=?',(pos,)).fetchone()
                if previous is not None and previous!=value: raise InconsistentItems(f'inconsistent item replay at index {pos}')
                if previous is None: self.db.execute('INSERT INTO items(idx,item,location,sender) VALUES (?,?,?,?)',(pos,*value))
    def pending(self):
        return list(self.db.execute('SELECT idx,item,location,sender FROM items WHERE applied=0 ORDER BY idx'))
    def applied_items(self):
        return list(self.db.execute('SELECT idx,item FROM items WHERE applied=1 ORDER BY idx'))
    def binding(self):
        return self.db.execute('SELECT seed,slot,save_id FROM binding WHERE id=1').fetchone()
    def has_intent(self,index):
        return self.db.execute('SELECT 1 FROM grant_intents WHERE idx=?',(index,)).fetchone() is not None
    def record_intent(self,index):
        with self.db:
            if self.db.execute('SELECT 1 FROM items WHERE idx=? AND applied=0',(index,)).fetchone() is None:
                raise KeyError(index)
            self.db.execute('INSERT OR IGNORE INTO grant_intents VALUES (?)',(index,))
    def has_receipt(self,index):
        return self.db.execute('SELECT 1 FROM grant_receipts WHERE idx=?',(index,)).fetchone() is not None
    def record_receipt(self,index):
        with self.db:
            if self.db.execute('SELECT 1 FROM grant_intents WHERE idx=?',(index,)).fetchone() is None:
                raise KeyError(index)
            self.db.execute('INSERT OR IGNORE INTO grant_receipts VALUES (?)',(index,))
    def acknowledge(self,index):
        with self.db:
            cur=self.db.execute('UPDATE items SET applied=1 WHERE idx=?',(index,))
            if cur.rowcount!=1: raise KeyError(index)
