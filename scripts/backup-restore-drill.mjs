// A backup is only a backup once it has been restored. Dump the database, restore it into a scratch
// database, compare row counts table by table, then drop the scratch database.
// Needs pg_dump and psql on PATH and DATABASE_URL pointing at the source database.
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

// The tables to compare are read from the database, not hardcoded: a copied list names the wrong tables
// in the next project and turns a healthy restore red (that is exactly what it did in one project).
const discoverTables = (url) =>
  psql(url, "select table_name from information_schema.tables where table_schema='public' and table_type='BASE TABLE' order by table_name")
    .split('\n')
    .map((t) => t.trim())
    .filter(Boolean);
const dbUrl = process.env.DATABASE_URL;
if (!dbUrl) {
  console.error('DATABASE_URL is not set; the drill needs a database to dump');
  process.exit(1);
}
const run = (cmd, args) => execFileSync(cmd, args, { encoding: 'utf8', env: process.env }).trim();
const psql = (url, sql) => run('psql', [url, '-tAc', sql]);

const dir = mkdtempSync(join(tmpdir(), 'drill-'));
const scratch = `restore_drill_${Date.now()}`;
const base = new URL(dbUrl);
const scratchUrl = (() => {
  const u = new URL(dbUrl);
  u.pathname = '/' + scratch;
  return u.toString();
})();
const report = { ok: false, method: 'plain SQL dump, restored with psql ON_ERROR_STOP', dumpBytes: 0, tables: {}, startedAt: new Date().toISOString() };
try {
  // A plain-SQL dump, not a custom-format one: pg_restore refuses a dump whose client version is newer
  // than the server (it emits SET transaction_timeout, which a 16 server does not know), and that turned
  // a healthy restore into a red drill. Plain SQL lets us drop the session settings that are the only
  // version-specific part, so the restore tests the data, not the client/server version pair.
  const sqlDump = join(dir, 'backup.sql');
  run('pg_dump', [dbUrl, '--no-owner', '--no-privileges', '-Fp', '-f', sqlDump]);
  report.dumpBytes = Number(run('stat', ['-c', '%s', sqlDump]));
  const cleaned = join(dir, 'backup-cleaned.sql');
  const kept = readFileSync(sqlDump, 'utf8')
    .split('\n')
    .filter((line) => !/^SET (transaction_timeout|idle_in_transaction_session_timeout)/.test(line))
    .join('\n');
  writeFileSync(cleaned, kept);
  psql(dbUrl, `create database ${scratch}`);
  run('psql', [scratchUrl, '-v', 'ON_ERROR_STOP=1', '-q', '-f', cleaned]);
  const tables = discoverTables(dbUrl);
  report.tablesDiscovered = tables.length;
  for (const table of tables) {
    const src = Number(psql(dbUrl, `select count(*) from ${table}`));
    const dst = Number(psql(scratchUrl, `select count(*) from ${table}`));
    report.tables[table] = { source: src, restored: dst, match: src === dst };
  }
  report.ok = tables.length > 0 && Object.values(report.tables).every((t) => t.match);
} catch (e) {
  report.error = String((e && e.message) || e).slice(0, 500);
} finally {
  try {
    psql(dbUrl, `drop database if exists ${scratch}`);
  } catch {
    /* the scratch database may not exist if the dump failed */
  }
  report.finishedAt = new Date().toISOString();
  report.source = `${base.host}${base.pathname}`;
  console.log(JSON.stringify(report, null, 2));
  if (process.env.DRILL_OUT) writeFileSync(process.env.DRILL_OUT, JSON.stringify(report, null, 2));
  if (!report.ok) process.exit(1);
}
