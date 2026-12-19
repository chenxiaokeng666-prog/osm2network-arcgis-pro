"""Field names must work in every geodatabase the toolbox writes to."""
import re

from osm2network import edges as E

# Oracle SQL reserved words: they cannot be nonquoted identifiers, so ArcGIS cannot add a
# field with one of these names to an Oracle enterprise geodatabase.
# https://docs.oracle.com/en/database/oracle/oracle-database/26/sqlrf/Oracle-SQL-Reserved-Words.html
ORACLE_RESERVED = set("""
ACCESS ADD ALL ALTER AND ANY AS ASC AUDIT BETWEEN BY CHAR CHECK CLUSTER COLUMN COLUMN_VALUE
COMMENT COMPRESS CONNECT CREATE CURRENT DATE DECIMAL DEFAULT DELETE DESC DISTINCT DROP ELSE
EXCLUSIVE EXISTS FILE FLOAT FOR FROM GRANT GROUP HAVING IDENTIFIED IMMEDIATE IN INCREMENT INDEX
INITIAL INSERT INTEGER INTERSECT INTO IS LEVEL LIKE LOCK LONG MAXEXTENTS MINUS MLSLABEL MODE
MODIFY NESTED_TABLE_ID NOAUDIT NOCOMPRESS NOT NOWAIT NULL NUMBER OF OFFLINE ON ONLINE OPTION OR
ORDER PCTFREE PRIOR PUBLIC RAW RENAME RESOURCE REVOKE ROW ROWID ROWNUM ROWS SELECT SESSION SET
SHARE SIZE SMALLINT START SUCCESSFUL SYNONYM SYSDATE TABLE THEN TO TRIGGER UID UNION UNIQUE
UPDATE USER VALIDATE VALUES VARCHAR VARCHAR2 VIEW WHENEVER WHERE WITH
""".split())

ALL_FIELDS = E.FIELDS + E.BARRIER_FIELDS + E.TURN_FIELDS


def test_no_oracle_reserved_words():
    assert [f[0] for f in ALL_FIELDS if f[0].upper() in ORACLE_RESERVED] == []


def test_names_are_portable_identifiers():
    # letters, digits and underscores, starting with a letter, at most 30 characters (Oracle)
    for name, *_ in ALL_FIELDS:
        assert re.fullmatch(r"[a-z][a-z0-9_]{0,29}", name), name


def test_barrier_access_field():
    names = [f[0] for f in E.BARRIER_FIELDS]
    assert "osm_access" in names and "access" not in names
