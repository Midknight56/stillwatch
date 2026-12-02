// https://developers.cloudflare.com/workers/platform/limits/
// https://developers.cloudflare.com/d1/platform/pricing/
// 100,000 free Worker requests / 100 = 1,000 admitted daily.
// 1,000 x 32 indexed rows read or written = 32,000 of 5,000,000 reads or 100,000 writes.
export const RELAY_PER_DAY = 1000;
// 1,000 / 10 = 100 admitted requests per home. Shared headroom is never promised.
export const HOME_PER_DAY = RELAY_PER_DAY / 10;
// 4 phones x 1 outbound request = 4 of 50 free subrequests. Redirects stay off.
export const PHONES_PER_HOME = 4;
export const SECONDS_PER_DAY = 86400;

export async function admitRelay(db, day) {
  return db.prepare(`
    INSERT INTO relay_quota (id, day, count) VALUES (1, ?, 1)
    ON CONFLICT (id) DO UPDATE SET
      day = excluded.day,
      count = CASE WHEN relay_quota.day < excluded.day THEN 1 ELSE relay_quota.count + 1 END
    WHERE relay_quota.day < excluded.day OR (relay_quota.day = excluded.day AND relay_quota.count < ?)
    RETURNING count
  `).bind(day, RELAY_PER_DAY).first();
}

export async function admitHome(db, home, day) {
  return db.prepare(`
    UPDATE homes SET count = CASE WHEN day < ? THEN 1 ELSE count + 1 END, day = ?
    WHERE id = ? AND (day < ? OR (day = ? AND count < ?)) RETURNING count
  `).bind(day, day, home, day, day, HOME_PER_DAY).first();
}
