# Family Wall

A wall calendar with chores and stars. It needs only Python 3, which Ubuntu and Debian include.

- Wall screen: `http://SERVER:8080`
- Admin page, for parents: `http://SERVER:8080/admin` (each parent has their own PIN). It changes its layout for a phone or a computer. The old
  `/phone` address still works.
- Kids' tablets: `http://SERVER:8080/kids` (a kid taps their name and sees only their own chores, what's up for grabs, and their stars)

## Install from GitHub (recommended)

Inside a new Debian container, as root:

    apt update && apt install -y git
    git clone https://github.com/Wyse2011/familywall.git
    cd familywall
    ./install.sh

It then checks GitHub every five minutes. A new version on `main` is tested, installed, and picked up by the
wall, admin pages and tablets by themselves. If it fails its tests or won't start, the old version and its data stay in place.

- Check now: `systemctl start familywall-update`
- See what happened: `journalctl -u familywall-update -n 30`
- Changes to `install.sh` or `update.sh` are not applied automatically: `git pull && ./install.sh`

**Private repository:** first run `ssh-keygen -t ed25519 -N "" -f /root/.ssh/id_ed25519`, add the contents of
`/root/.ssh/id_ed25519.pub` under the repository's Settings > Deploy keys (leave write access off), and clone
`git@github.com:Wyse2011/familywall.git` instead.

Anyone who can push to this repository can change what runs on your wall, so protect that GitHub account.
Never commit family data. It lives only on the server.

## Add many recipes at once

On the admin page: Settings, Bring in your data. A file like `{"familywall": 1, "recipes": [{"title": "Pancakes", "icon": "🥞", "category": "Breakfast",
"dinner": false, "ingredients": "2 cups flour\n2 eggs", "steps": "Mix.\nCook."}]}` only adds. Names already there are skipped. A line ending in a
colon, like `Sauce:`, shows as a heading. `serves`, `minutes` and `link` are optional.

## Bring in a family's own data

On the admin page: Settings, Bring in your data. It takes a JSON file with people, events, chores and up-for-grabs tasks, shows what's
in it, and replaces the sample data after saving a backup. Keep that file private: never add it to this repository.

## Install by hand

Copy the files over and run `./install.sh`. Run it again with newer files to update. Your data is kept.
A server set to UTC is changed to America/Denver; for another zone, `TIMEZONE=America/Chicago ./install.sh`.

## Outside services

- Weather: Open-Meteo, plus US alerts from the National Weather Service. They receive your town's coordinates.
- Phone alerts (off by default): ntfy.sh carries the event title and time.
- Barcodes: the number on the package is looked up at Open Food Facts the first time it's scanned.
- Frost dates: ten years of nightly lows for your town, from Open-Meteo.
- Only if you connect them: the calendars you add, the email inbox you add (read-only), and your own Home Assistant.

The email app password and the Home Assistant token are stored in the data file on the server and are never sent to
the phones or the wall. They're also in the backups, so keep those private.

## Where things are

| What | Where |
|---|---|
| App | `/opt/familywall` |
| Data | `/var/lib/familywall/familywall.db` |
| Daily backups (last 30 days) | `/var/lib/familywall/backups` |
| Logs | `journalctl -u familywall` |

The backups are on the same disk, so also copy them to another computer now and then.

## Move to another computer

1. On the old one: `sudo systemctl stop familywall`, then
   `sudo tar czf family-data.tar.gz -C /var/lib/familywall .` and copy that file across.
2. On the new one, install the app, then run `sudo systemctl stop familywall`.
3. Clear the sample data: `sudo find /var/lib/familywall -mindepth 1 -delete`
4. `sudo tar xzf family-data.tar.gz -C /var/lib/familywall`
5. `sudo chown -R familywall:familywall /var/lib/familywall` and `sudo systemctl start familywall`

## Background photos

The wall downloads 23 photos once and keeps them in `/var/lib/familywall/scenes`. They're by Glacier National Park
(National Park Service), which publishes them in the public domain. Before they arrive, or without internet, it draws its
own mountains. The font is Figtree, under the SIL Open Font License (`web/FONT-LICENSE.txt`).

## Other people's work in here

Barcodes are read with [ZXing for JavaScript](https://github.com/zxing-js/library) (`web/zxing.js`, MIT and Apache 2.0) and QR codes
are drawn with [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) (`web/qr.js`, MIT).

## Emoji on the wall screen

If task emoji show as empty boxes on a Linux wall computer: `sudo apt install fonts-noto-color-emoji`

## Forgot a PIN?

Another parent can set a new one: Family, tap the name, then Set a new PIN. If nobody can sign in, clear them all:

    sudo systemctl stop familywall
    sudo python3 -c "import sqlite3; d=sqlite3.connect('/var/lib/familywall/familywall.db'); d.execute(\"DELETE FROM settings WHERE key='pin'\"); d.execute('UPDATE people SET pin=NULL'); d.commit()"
    sudo chown -R familywall:familywall /var/lib/familywall
    sudo systemctl start familywall

Then open the admin page and create a new one right away.

## Safety

Do not forward port 8080 on your router: the connection is not encrypted. For access away from home, use Tailscale.
