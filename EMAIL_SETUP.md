# Email setup (one time, about 5 minutes)

The tracker emails new internships once a day at around 8am New York time. Nothing is sent on days with no new roles. The person receiving the emails never needs a GitHub account.

The emails are sent from a Gmail account you control, using a Gmail "app password" (a separate password that only lets this tracker send mail).

## 1. Create a Gmail app password

1. Pick the Gmail account the emails should come from. A fresh one (for example `internship.finder.yourname@gmail.com`) keeps things tidy, but your own works too.
2. That account needs 2-Step Verification turned on: <https://myaccount.google.com/signinoptions/twosv>
3. Open <https://myaccount.google.com/apppasswords>, type a name like `Internship tracker`, and click **Create**.
4. Copy the 16-letter password Google shows you. You won't see it again.

## 2. Add four secrets to this repository

On GitHub, open this repository, then **Settings → Secrets and variables → Actions → New repository secret**. Add each of these:

| Name | Value |
|---|---|
| `EMAIL_USERNAME` | The Gmail address from step 1 |
| `EMAIL_APP_PASSWORD` | The 16-letter app password |
| `EMAIL_TO` | Who receives the emails. Separate several addresses with commas. |
| `EMAIL_GREETING_NAME` | Optional: the first name to greet ("Hi Sam!") |

Secrets are encrypted and never appear in the code or the README.

## 3. Send the first email

1. Open the **Actions** tab, then **Update ChemE internship tracker**.
2. Click **Run workflow**, tick **Send the email right away**, then **Run workflow**.

The first email is a welcome roundup of everything currently open. After that, one email a day with only new roles.

If the email lands in spam, mark it **Not spam** once and add the sender to contacts.
