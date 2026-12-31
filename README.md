# Time Capsule Links

Make a capsule, share the link, and friends leave notes that nobody (including you) can read until the open date. It is the same idea as the New Year capsule sites, for any date.

## Run
```bash
pip install -r requirements.txt
python app.py          # http://localhost:5000
python -m pytest -q    # 9 tests
```
Set `CAPSULE_DB` (database path) and `CAPSULE_SALT` (any random string, used to hash visitors for rate limiting) in production.

## How it works
- Creating a capsule gives you two addresses: a **public link** to share and a **private manage page** (a long secret address). There are no accounts, so save the manage address.
- Notes are stored server-side and are **not sent to anyone** before the open time, including on the owner's page (a test checks this).
- After it opens, the page shows all notes, new notes are refused, and the owner can delete notes.

## Safety and privacy
- All text is escaped. Notes are limited to 500 characters, a capsule to 200 notes, and dates to the next 5 years.
- Rate limit: 5 notes per 10 minutes per visitor per capsule. Visitors are identified by a salted hash; the IP address is not stored (tested).
- **No profanity or abuse filter.** Moderation is after the fact: the owner can delete notes once the capsule opens. Do not run this publicly for strangers without adding a filter.

## Not built
Photos or attachments, email reminders when a capsule opens, capsule editing or deletion by the owner, and accounts. Times are stored in UTC and shown in each visitor's own time zone.

## Deploying
Any host that runs Flask works. On a free tier whose disk resets on restart (like Render free), capsules would be lost, so use a persistent disk or a hosted database before real use. The SQLite code would need to change for a hosted database.
