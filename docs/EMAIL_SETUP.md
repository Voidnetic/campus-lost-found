# Sending real emails (Gmail)

With email set up, AirFind:
- emails a link when someone clicks **Forgot password?** on the login page;
- emails people their match alerts and claim updates, as well as showing them under the bell icon.

Without it, everything else still works: alerts stay on the site only, and the "Forgot password?" page tells people to visit the helpdesk. On your own computer (with `DJANGO_DEBUG=True`) emails are printed in the Command Prompt window instead of being sent, which is handy for testing.

## 1. Make a Gmail account for the site

Use a new Gmail account (for example `airfind.h11@gmail.com`) rather than a personal one: every email the site sends comes from this address.

## 2. Turn on 2-Step Verification

Google only gives app passwords to accounts with 2-Step Verification.

1. Signed in to the new account, open <https://myaccount.google.com/security>.
2. Under **How you sign in to Google**, click **2-Step Verification** and follow the steps (it asks for a phone number).

## 3. Create an app password

1. Open <https://myaccount.google.com/apppasswords> (or search "App passwords" in the search box at the top of your Google Account page).
2. Type a name such as `AirFind` and click **Create**.
3. Google shows a 16-letter password like `abcd efgh ijkl mnop`. Copy it. It's shown only once; if you lose it, delete it and create a new one.

This password only lets the site send email. It is not your Gmail password, and you can cancel it on the same page at any time.

## 4. Put it in `.env`

On PythonAnywhere: **Files** tab → `campus-lost-found` → click `.env`. Add these lines (with your address and app password; the spaces in the app password don't matter), then **Save**:

```
SITE_URL=https://YOURNAME.pythonanywhere.com
EMAIL_ADDRESS=airfind.h11@gmail.com
EMAIL_APP_PASSWORD=abcd efgh ijkl mnop
```

`SITE_URL` is the address used for links inside emails.

Then **Web** tab → **Reload**.

Never put the app password in the code or on GitHub: `.env` is not uploaded (it's in `.gitignore`).

## 5. Test it

1. Sign up on the live site with an email address you can check, or edit your profile to use one.
2. Log out, click **Forgot password?**, enter that address, and click **Send reset link**.
3. The email should arrive within a minute (check spam the first time). The link works once, for 24 hours.

If nothing arrives, open the **Web** tab → **Error log** and look for a line starting with `Could not email`. Usually the app password was copied wrong; create a new one and update `.env`.

## Notes

- The demo accounts from `seed_demo` use made-up addresses (`@campus.example.edu`), so they never get emails, and `seed_demo` itself never sends any.
- Gmail lets a normal account send roughly 500 emails a day, far more than a campus demo needs.
- PythonAnywhere free accounts can send email through Gmail. Other providers may need a paid PythonAnywhere plan.
