/**
 * The SQL words the editor knows about.
 *
 * The syntax highlighter and the autocompletion share this table so a word is
 * never coloured as a keyword while being offered as a plain identifier (or the
 * other way around). Everything is uppercase; lookups uppercase their input.
 */

export type SqlDialect = 'postgres' | 'mysql' | 'sqlite';

export function wordSet(source: string): ReadonlySet<string> {
  return new Set(
    source
      .trim()
      .split(/\s+/)
      .filter((word) => word.length > 0),
  );
}

export const BASE_KEYWORDS: ReadonlySet<string> = wordSet(`
  ADD ALL ALTER AND ANY AS ASC BEGIN BETWEEN BOTH BY CASCADE CASE CHECK COLLATE COLUMN COMMENT
  COMMIT CONSTRAINT CREATE CROSS CURRENT CURRENT_DATE CURRENT_TIME CURRENT_TIMESTAMP DATABASE
  DEFAULT DELETE DESC DISTINCT DO DROP ELSE END ESCAPE EXCEPT EXISTS EXPLAIN FALSE FETCH FIRST
  FOR FOREIGN FROM FULL GRANT GROUP HAVING IF IN INDEX INNER INSERT INTERSECT INTO IS JOIN KEY
  LAST LEFT LIKE LIMIT NATURAL NOT NULL NULLS OFFSET ON ONLY OR ORDER OUTER PRIMARY REFERENCES
  REVOKE RIGHT ROLLBACK ROW ROWS SCHEMA SELECT SET SOME TABLE THEN TO TRANSACTION TRIGGER TRUE
  UNION UNIQUE UPDATE USING VALUES VIEW WHEN WHERE WITH WITHOUT
`);

export const DIALECT_KEYWORDS: Record<SqlDialect, ReadonlySet<string>> = {
  postgres: wordSet(`
    ANALYZE ARRAY ASYMMETRIC CONCURRENTLY CONFLICT COPY DEFERRABLE EXCLUDE GENERATED IDENTITY
    ILIKE INHERITS INITIALLY LATERAL MATERIALIZED OVERRIDING OWNED PARTITION PROCEDURE RECURSIVE
    REFRESH RETURNING SEQUENCE SERIAL SIMILAR SYMMETRIC TABLESPACE TEMP TEMPORARY UNLOGGED VACUUM
    ZONE
  `),
  mysql: wordSet(`
    AUTO_INCREMENT CHANGE CHARSET COLLATION DESCRIBE DUPLICATE ENGINE HIGH_PRIORITY IGNORE
    LOW_PRIORITY MODIFY OPTIMIZE RENAME REPLACE SHOW STRAIGHT_JOIN TRUNCATE UNSIGNED USE ZEROFILL
  `),
  sqlite: wordSet(`
    ABORT ATTACH AUTOINCREMENT CONFLICT DETACH FAIL GLOB INDEXED PRAGMA REINDEX REPLACE VACUUM
    WITHOUT
  `),
};

export const DIALECT_TYPES: Record<SqlDialect, ReadonlySet<string>> = {
  postgres: wordSet(`
    BIGINT BIGSERIAL BIT BOOLEAN BOX BYTEA CHARACTER CIDR CIRCLE DATE DECIMAL DOUBLE FLOAT INET
    INTEGER INTERVAL JSON JSONB LINE LSEG MACADDR MONEY NUMERIC PATH POINT POLYGON PRECISION REAL
    SERIAL SMALLINT SMALLSERIAL TEXT TIME TIMESTAMP TIMESTAMPTZ TSQUERY TSVECTOR UUID VARCHAR
    VARYING
  `),
  mysql: wordSet(`
    BIGINT BINARY BIT BLOB BOOLEAN CHAR DATE DATETIME DECIMAL DOUBLE ENUM FLOAT GEOMETRY INT
    INTEGER JSON LONGBLOB LONGTEXT MEDIUMBLOB MEDIUMINT MEDIUMTEXT NUMERIC REAL SET SMALLINT TEXT
    TIME TIMESTAMP TINYBLOB TINYINT TINYTEXT VARBINARY VARCHAR YEAR
  `),
  sqlite: wordSet('BLOB BOOLEAN DATE DATETIME INTEGER NUMERIC REAL TEXT'),
};

export const FUNCTIONS: ReadonlySet<string> = wordSet(`
  ABS AVG CAST CEIL CEILING COALESCE CONCAT CONCAT_WS COUNT DENSE_RANK EXTRACT FLOOR GREATEST
  GROUP_CONCAT IFNULL JSON_AGG JSON_BUILD_OBJECT JSONB_AGG LAG LAST_INSERT_ID LAST_VALUE LEAD
  LEAST LENGTH LOWER LTRIM MAX MD5 MIN NOW NULLIF RANK REPLACE ROUND ROW_NUMBER RTRIM SHA1 SHA2
  SQRT STRING_AGG STRFTIME SUBSTR SUBSTRING SUM TO_CHAR TO_DATE TO_TIMESTAMP TRIM TYPEOF UNHEX
  UPPER
`);

/** Words that open a statement; they lead the list in an otherwise empty editor. */
export const STATEMENT_STARTERS: ReadonlySet<string> = wordSet(`
  SELECT INSERT UPDATE DELETE CREATE ALTER DROP WITH EXPLAIN PRAGMA SHOW DESCRIBE TRUNCATE BEGIN
  COMMIT ROLLBACK VACUUM ANALYZE USE
`);

export function isKeyword(word: string, dialect: SqlDialect): boolean {
  const upper = word.toUpperCase();
  return BASE_KEYWORDS.has(upper) || DIALECT_KEYWORDS[dialect].has(upper);
}

export function isType(word: string, dialect: SqlDialect): boolean {
  return DIALECT_TYPES[dialect].has(word.toUpperCase());
}

export function isFunction(word: string): boolean {
  return FUNCTIONS.has(word.toUpperCase());
}

const keywordLists = new Map<SqlDialect, readonly string[]>();
const typeLists = new Map<SqlDialect, readonly string[]>();

/** Every keyword for `dialect`, uppercase and sorted, computed once. */
export function keywordsFor(dialect: SqlDialect): readonly string[] {
  const cached = keywordLists.get(dialect);
  if (cached !== undefined) return cached;

  const words = new Set<string>(BASE_KEYWORDS);
  for (const word of DIALECT_KEYWORDS[dialect]) words.add(word);
  const list = [...words].sort();
  keywordLists.set(dialect, list);
  return list;
}

/** Every type name for `dialect`, uppercase and sorted, computed once. */
export function typesFor(dialect: SqlDialect): readonly string[] {
  const cached = typeLists.get(dialect);
  if (cached !== undefined) return cached;

  const list = [...DIALECT_TYPES[dialect]].sort();
  typeLists.set(dialect, list);
  return list;
}
