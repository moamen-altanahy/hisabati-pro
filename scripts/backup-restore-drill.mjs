// A backup is only a backup once it has been restored. Dump the database, restore it into a scratch
// database, compare row counts table by table, then drop the scratch database.
// Needs pg_dump / pg_restore / psql on PATH and DATABASE_URL pointing at the source database.
import { execFileSync } from 'node:child_process';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const TABLES = ['users','parties','invoices','payments','expenses','journal_entries','journal_lines'];
const dbUrl = process.env.DATABASE_URL;
if (!dbUrl) {
  console.error('DATABASE_URL is not set; the drill needs a database to dump');
  process.exit(1);
}
const run = (cmd, args) => execFileSync(cmd, args, { encoding: 'utf8', env: process.env }).trim();
const psql = (url, sql) => run('psql', [url, '-tAc', sql]);

const dir = mkdtempSync(join(tmpdir(), 'drill-'));
const dump = join(dir, 'backup.dump');
const scratch = `restore_drill_${Date.now()}`;
const base = new URL(dbUrl);
const scratchUrl = (() => {
  const u = new URL(dbUrl);
  u.pathname = '/' + scratch;
  return u.toString();
})();
const report = { ok: false, dumpBytes: 0, tables: {}, startedAt: new Date().toISOString() };
try {
  run('pg_dump', [dbUrl, '-Fc', '-f', dump]);
  report.dumpBytes = Number(run('stat', ['-c', '%s', dump]));
  psql(dbUrl, `create database ${scratch}`);
  run('pg_restore', ['-d', scratchUrl, '--no-owner', dump]);
  for (const table of TABLES) {
    const src = Number(psql(dbUrl, `select count(*) from ${table}`));
    const dst = Number(psql(scratchUrl, `select count(*) from ${table}`));
    report.tables[table] = { source: src, restored: dst, match: src === dst };
  }
  report.ok = Object.values(report.tables).every((t) => t.match);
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
