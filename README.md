# Bitaqa Desk

Photo of an ID card → checked customer → filled website form. Everything stays on your PC.

## Install (once)

1. Download `BitaqaDesk-Setup-….exe` from the Releases page and run it. No administrator, no Python. If Windows says "unknown publisher",
   press **More info**, then **Run anyway**: the file is not signed.
2. Choose a password. **It cannot be recovered. Write it down.** Moving from another PC or from the
   source version? Press **Restore a backup** instead.
3. Open **Setup** in Bitaqa Desk and follow the three steps for the browser extension.

If Windows asks about the firewall, allow **private networks** only. The app stays next to the clock:
right-click its icon to lock or close it. Customers are in `%LOCALAPPDATA%\Bitaqa Desk`; updating or
removing the program does not delete them.

## Every customer

1. Scan the QR code with your phone (only the first time; keep the page open or bookmark it).
2. Take the **front**, then the **back**. The exact French name is only on the back. Without it the
   app writes a guess from the Arabic name, in yellow: compare it with the card.
3. On the PC, compare each line with the strip of the photo beside it. Yellow lines need a
   look: correct them or press Enter if they are right. Then **Save customer**.
4. Open the website form, click the extension, **Fill this page**.
5. Read the form, type the CAPTCHA, tick the terms and send it yourself.

**USB instead of Wi-Fi:** run `usb-phone.bat` (Android with USB debugging), or drag the photos
from the phone's folder onto the Scan page.

**Not on the card (phone, email, parents' names, home address):** type it on the website after
**Fill this page**, and it is saved with that customer for next time. If it differs from what is
saved, or the app isn't sure whose form it is, the extension asks first.

**Sites checked:** Dzair Digital Services sign-up (dzds), e-casier (criminal record), CNAS El Hanaa
sign-up and non-affiliation certificate, 12S birth certificate sign-up, ANAE sign-up. Others work when
their fields have clear names; otherwise teach the field once.

**Typing a date by hand:** click the site's date box and type `04031998`. No calendar needed. Works
right away on `.dz` sites, elsewhere after pressing **Fill this page** once.

**A field is missed or wrong?** Extension → *Wrong or missed field?* → choose the information →
click the field on the page. It is remembered for that page.

## What is private and how

- Customers are encrypted on disk (AES-256). The key is protected by your password.
- `app/netguard.py` makes the program refuse every address outside your local network.
- Card photos are kept in memory only, for 2 hours at most, then forgotten.
- Phone to PC over Wi-Fi is encrypted. The phone page can send photos but never read customers.
- The app locks after 30 minutes without use.
- Information leaves your PC only when it is typed into a website form that you chose to fill.
  Some websites receive it while the form is being filled, before you press Send.

**Backup:** Setup → Save a backup, onto a USB stick. To restore on a new PC: install, then press
**Restore a backup** on the first screen.

## Developers

`install.bat` then `start.bat` run it from source (customers are then in `data\`).
`setup\build.bat` makes the installer; it needs Inno Setup 6. The `extension` folder works for both.

To release: change `Version` in `setup\installer.iss`, commit, then push a tag with the same number
(`git tag -a v1.2.0`, its text becomes the release notes). GitHub builds the installer and the extension zip.

`python -m pytest tests` runs the tests. `python -m app.selftest` reads a fake card.
Card reading is the `idocr` package from github.com/A7medAmine/bitaqa, unchanged.
`app/mrz.py` reads the back, `app/latin.py` guesses a Latin spelling from an Arabic name,
`app/typed.py` checks what was typed on a website before it is saved,
`extension/fill.js` finds and fills the fields.
