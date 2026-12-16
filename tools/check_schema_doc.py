#!/usr/bin/env python3
"""Check that DB_SCHEMA.md documents every table and column init_db.py creates.

Static: it reads init_db.py as TEXT (no PostgreSQL, no imports), collecting
  * every  CREATE TABLE IF NOT EXISTS <t> ( ... )  column, and
  * every  ALTER TABLE ... <t> ADD COLUMN IF NOT EXISTS <c>  column,
and compares them with DB_SCHEMA.md, where a table is a heading
  ### `table_name`
and a column is a table row that starts with
  | `column_name` |

Usage:  python3 tools/check_schema_doc.py        (exit 1 on any difference)
        python3 tools/check_schema_doc.py --list (print what init_db creates)
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INIT_DB = os.path.join(ROOT, 'init_db.py')
DOC = os.path.join(ROOT, 'DB_SCHEMA.md')

_CREATE = re.compile(r'CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+(?:\\?"?\{?\w+\}?\\?"?\.)?(\w+)\s*\(', re.I)
_ALTER = re.compile(r'ALTER\s+TABLE\s+(?:\\?"?\{?\w+\}?\\?"?\.)?(\w+)\s+ADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\s+(\w+)', re.I)
_NOT_COLUMN = ('PRIMARY', 'UNIQUE', 'FOREIGN', 'CHECK', 'CONSTRAINT', 'EXCLUDE')


def _strip_comments(text):
    return '\n'.join(line.split('--', 1)[0] for line in text.split('\n'))


def schema_from_init_db(path=INIT_DB):
    src = open(path, encoding='utf-8').read()
    tables = {}
    for m in _CREATE.finditer(src):
        name = m.group(1)
        depth, i = 1, m.end()
        body_start = i
        while i < len(src) and depth:
            # skip -- comments so parentheses / commas inside them don't count
            if src.startswith('--', i):
                i = src.find('\n', i)
                if i < 0:
                    break
                continue
            ch = src[i]
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            i += 1
        body = _strip_comments(src[body_start:i - 1])
        parts, depth, cur = [], 0, ''
        for ch in body:
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            if ch == ',' and depth == 0:
                parts.append(cur)
                cur = ''
            else:
                cur += ch
        parts.append(cur)
        cols = tables.setdefault(name, set())
        for p in parts:
            word = p.strip().split(None, 1)
            if not word:
                continue
            w = word[0].strip('"')
            if w.upper() in _NOT_COLUMN or not re.match(r'^[a-z_][a-z0-9_]*$', w):
                continue
            cols.add(w)
    for t, c in _ALTER.findall(src):
        tables.setdefault(t, set()).add(c)
    return tables


def schema_from_doc(path=DOC):
    tables, cur = {}, None
    for line in open(path, encoding='utf-8'):
        m = re.match(r'^###\s+`(\w+)`', line)
        if m:
            cur = tables.setdefault(m.group(1), set())
            continue
        if line.startswith('## '):
            cur = None
            continue
        m = re.match(r'^\|\s*`(\w+)`\s*\|', line)
        if m and cur is not None:
            cur.add(m.group(1))
    return tables


def main():
    code = schema_from_init_db()
    if '--list' in sys.argv:
        for t in sorted(code):
            print(t + ': ' + ', '.join(sorted(code[t])))
        return 0
    if not os.path.exists(DOC):
        print('DB_SCHEMA.md not found')
        return 1
    doc = schema_from_doc()
    problems = []
    for t in sorted(set(code) - set(doc)):
        problems.append(f'table not documented: {t}')
    for t in sorted(set(doc) - set(code)):
        problems.append(f'documented table no longer in init_db.py: {t}')
    for t in sorted(set(code) & set(doc)):
        for c in sorted(code[t] - doc[t]):
            problems.append(f'column not documented: {t}.{c}')
        for c in sorted(doc[t] - code[t]):
            problems.append(f'documented column no longer in init_db.py: {t}.{c}')
    for p in problems:
        print(p)
    n_cols = sum(len(v) for v in code.values())
    print(f'{len(code)} tables, {n_cols} columns in init_db.py; '
          f'{len(problems)} difference(s) with DB_SCHEMA.md')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
