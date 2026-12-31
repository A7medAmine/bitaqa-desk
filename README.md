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

1. Open **Bitaqa** on your Android phone. The first time, point it at the QR code on the Scan page. After that it
   connects by itself, even when the PC gets another address. Without the app, scan the QR code with the phone's camera
   and keep the page open.
2. Take the **front**, then the **back**. The exact French name is only on the back. Without it the
   app writes a guess from the Arabic name, in yellow: compare it with the card.
3. On the phone, press **Check and save**, or carry on here. On the PC, compare each line with the strip of the photo beside it. Yellow lines need a
   look: correct them or press Enter if they are right. Then **Save customer**.
4. Open the website form, click the extension, **Fill this page**.
5. Read the form, type the CAPTCHA, tick the terms and send it yourself.

**Locked while you are on a website?** Type the password in the extension: **Unlock** and carry on with the form, or
**Unlock and open the app**. The app's page in that browser is then open too. **Open the app**, at the top of the extension,
goes to that page at any time. The program itself must be running already: tick **Start with Windows** in Setup.exe for that.

**Birth date printed with XX (1971.XX.XX):** it is read as a presumed date and shown as `XX/XX/1971`, with
**Presumed** set to Yes. You can type it that way too. Websites that want a full date get none until you type one.

**Tabioucom:** it takes Arabic letters on the Arabic page and Latin letters on the French one, so save the
address in both (*Extra information*). A presumed birth date is entered as 01/01 of the year, as the site asks. The
kind of stamp and the payment are yours. If the browser shows a certificate warning, the site forgot to send a part
of its certificate; try again later rather than ignoring the warning.

**Driving licence (رخصة السياقة):** the plastic one. Put it in the same **Front** and **Back** boxes, the app sees which card
it is. The front is enough: it has both names, the NIN, the birth date and place. The back only confirms the number and the
dates. Its number, dates, issuer and categories are kept apart from the ID card's (*Driving licence* tab), and an ID card with
the same NIN joins the same customer, in any order. Where the two cards differ, the ID card is kept and the line turns yellow.
The blood type on the back is not read, and the old folded paper licence is not supported.

**No card yet?** Put a photo of the deposit receipt (وصل إيداع) in its own box on the Scan page or the phone. Show
the whole sheet: a value whose label is cut off stays empty. It has no NIN, so type it, or scan the card when it is
ready: the same name and birth date join the same customer.

**ECCP (Algérie Poste) KYC:** press "تحديث KYC" first, then **Fill this page**. Work, income, source of money, the
American and political questions and the consents are the customer's own declarations and are left empty.

**E-mail and password:** a new customer without an address gets both by itself, under the names. For Ahmed Benali, born in
1998: `ahmedbenali98@gmail.com` and `AhmedBEN@47` (the number is random). They follow the name when you correct it. Type
another one over it and yours is kept; the round arrow makes another one. The copy buttons are there, and on the customer's
page under *E-mail account*. **The account does not exist until you open it** at Gmail, where you also see if the address is
free. Then press **It's open now**: until then the extension warns you on every form it writes the address on, and an address
typed on a website takes its place. The password is easy to tell the customer but also easy to guess: ask them to change it. A copied password stays out of the Windows clipboard history and
leaves the clipboard after a minute.

**Files:** on the customer's page, drop scans, photos or documents (25 MB each), or press **Keep the scanned photos**.
**Save a copy** puts a normal, readable copy on the PC for a website that asks for it: delete it afterwards.

**USB instead of Wi-Fi:** run `usb-phone.bat` (Android with USB debugging) and the app connects through the cable, or drag the photos
from the phone's folder onto the Scan page.

**Not on the card (phone, email, parents' names, home address):** type it on the website after
**Fill this page**, and it is saved with that customer for next time. If it differs from what is
saved, or the app isn't sure whose form it is, the extension asks first.

**Sites checked:** Dzair Digital Services sign-up (dzds), e-casier (criminal record), CNAS El Hanaa
sign-up and non-affiliation certificate, 12S birth certificate sign-up, ANAE sign-up, DGSN lost, stolen
or damaged documents (e-declaration), Tabioucom tax stamps, ECCP KYC form. Others work when their fields have clear names;
otherwise teach the field once.

**DGSN e-declaration:** press **Fill this page** again at each step. Declaring for someone else? Choose the
declarer for the first step, then the owner of the documents for the next ones. Card number, authority and
date are filled only when the document is the identity card or the driving licence; a company and the place of loss are left to you.

**Your own e-mail address on Damancom and the police website:** these send the finished document by e-mail. Write your address in
Setup → *Your e-mail address*, and **Fill this page** puts it there instead of the customer's, so you can print the document. It is
used only on Damancom (damancom.casnos.dz) and the DGSN e-declaration, and is never saved as a customer's address. Empty the box to use the customer's own.

**Home address in two languages:** *Extra information* has one in French and one in Arabic. Each website gets the one in the
language of its box, and CNAS El Hanaa always the French one. For the commune Maghraoua (Médéa) both are written by themselves;
other communes can be added in `app/home.py`.

**Typing a date by hand:** click the site's date box and type `04031998`. No calendar needed. Works
right away on `.dz` sites, elsewhere after pressing **Fill this page** once.

**A field is missed or wrong?** Extension → *Wrong or missed field?* → choose the information →
click the field on the page. It is remembered for that page.

## What is private and how

- Customers, their files and the e-mail passwords are encrypted on disk (AES-256). The key is protected by your password.
- An e-mail password is never given to the browser extension or to a website.
- The app's password can be typed in the browser extension. It is sent to this PC only and never kept there.
- `app/netguard.py` makes the program refuse every address outside your local network.
- Card photos are kept in memory only, for 2 hours at most, then forgotten, unless you keep them with the files.
- Phone to PC over Wi-Fi is encrypted. The phone can send photos, and read and correct what was read from them until that
  customer is saved: the card, the licence and the home address. It can never list or open saved customers, and never gets
  a phone number, an e-mail address or a password.
- The QR code holds the print of this PC's certificate, so the phone app sends photos to this PC and to no other.
- The app locks after 30 minutes without use.
- Information leaves your PC only when it is typed into a website form that you chose to fill.
  Some websites receive it while the form is being filled, before you press Send.

**Backup:** Setup → Save a backup, onto a USB stick. It holds the files too, so it can be big. To restore on a new PC: install, then press
**Restore a backup** on the first screen.

## Developers

`install.bat` then `start.bat` run it from source (customers are then in `data\`).
`setup\build.bat` makes the installer; it needs Inno Setup 6. The `extension` folder works for both.

To release: change `Version` in `setup\installer.iss`, commit, then push a tag with the same number
(`git tag -a v1.2.0`, its text becomes the release notes). GitHub builds the installer and the extension zip.

`python -m pytest tests` runs the tests. `python -m app.selftest` reads a fake ID card and a fake driving licence.
Card reading is the `idocr` package from github.com/A7medAmine/bitaqa; only `parse.py` differs, it reads
presumed dates (XX) even when the dots are lost.
`templates` holds the layout of each front and a picture of it without values, used to find the card on a photo.
`app/mrz.py` reads the back, `app/licence.py` joins a driving licence to the ID card, `app/receipt.py` reads the deposit receipt, `app/latin.py` guesses a Latin spelling from an Arabic name,
`app/onphone.py` is what the phone may see and correct, `tests/test_phone_app.py` holds what the Android app (its own folder, `bitaqa-desk-app`) needs from `app/server.py`,
`app/typed.py` checks what was typed on a website before it is saved,
`extension/fill.js` finds and fills the fields.
